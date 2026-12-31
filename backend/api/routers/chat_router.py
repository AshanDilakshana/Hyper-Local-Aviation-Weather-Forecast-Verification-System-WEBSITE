import asyncio
import time
from collections import defaultdict, deque
from datetime import datetime
from typing import Dict, List, Optional, Set

from fastapi import APIRouter, Depends, HTTPException, Query, WebSocket, WebSocketDisconnect, status
from jose import JWTError, jwt
from pydantic import BaseModel
from sqlalchemy import and_, func, or_
from sqlalchemy.orm import Session

from backend.api.routers.auth_router import ALGORITHM, SECRET_KEY, get_current_user
from backend.data.database import SessionLocal, get_db
from backend.data.models import ChatMessage, ChatThread, User

router = APIRouter(tags=["Operational Messaging & Presence"])

PRESENCE_TTL_SECONDS = 90
MAX_MESSAGE_LENGTH = 1000
RATE_LIMIT_MAX_MESSAGES = 15
RATE_LIMIT_WINDOW_SECONDS = 60

_rate_buckets: Dict[int, deque] = defaultdict(deque)


def _utc_iso(dt: Optional[datetime]) -> Optional[str]:
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"


def compute_presence(user: User, now: Optional[datetime] = None) -> tuple[bool, str]:
    """
    Returns (is_online, effective_status) where effective_status is
    'on_duty', 'away', or 'offline'.
    """
    if now is None:
        now = datetime.utcnow()
    raw_status = (user.duty_status or "offline").strip().lower()
    if (
        user.last_seen_utc is not None
        and raw_status in ("on_duty", "away")
        and (now - user.last_seen_utc).total_seconds() <= PRESENCE_TTL_SECONDS
    ):
        return True, raw_status
    return False, "offline"


def _serialize_user_presence(user: User, now: datetime) -> dict:
    is_online, eff_status = compute_presence(user, now)
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "role": user.role,
        "station": user.station,
        "organisation": user.organisation,
        "is_online": is_online,
        "duty_status": eff_status,
        "last_seen_utc": _utc_iso(user.last_seen_utc),
    }


def can_access_thread(user: User, thread: ChatThread) -> bool:
    """
    Strict server-side RBAC guard for every thread read/write/push:
      - pilot_met:
          * pilot: ONLY the pilot who initiated the thread (initiator_id == user.id)
          * forecaster: assigned officer OR any active forecaster for Duty Desk (assigned_officer_id is None)
          * admin: DENIED
      - met_admin:
          * forecaster: ONLY the forecaster who owns the thread (initiator_id == user.id)
          * admin: all active admins
          * pilot: DENIED
    """
    role = (user.role or "").strip().lower()
    if thread.thread_type == "pilot_met":
        if role == "pilot":
            return thread.initiator_id == user.id
        if role == "forecaster":
            return thread.assigned_officer_id is None or thread.assigned_officer_id == user.id
        return False

    if thread.thread_type == "met_admin":
        if role == "forecaster":
            return thread.initiator_id == user.id
        if role == "admin":
            return True
        return False

    return False


def get_authorized_recipient_ids(db: Session, thread: ChatThread) -> Set[int]:
    """Return the exact set of user IDs authorized to receive live WebSocket pushes for this thread."""
    ids: Set[int] = {thread.initiator_id}
    if thread.thread_type == "pilot_met":
        if thread.assigned_officer_id is not None:
            ids.add(thread.assigned_officer_id)
        else:
            forecasters = (
                db.query(User.id)
                .filter(User.role == "forecaster", User.is_active == True)
                .all()
            )
            ids.update(row[0] for row in forecasters)
    elif thread.thread_type == "met_admin":
        admins = (
            db.query(User.id)
            .filter(User.role == "admin", User.is_active == True)
            .all()
        )
        ids.update(row[0] for row in admins)
    return ids


class ConnectionManager:
    """Manages authenticated per-user WebSockets for targeted (non-broadcast) pushes."""

    def __init__(self) -> None:
        self._sockets: Dict[int, Set[WebSocket]] = defaultdict(set)
        self._roles: Dict[int, str] = {}

    async def connect(self, user_id: int, role: str, websocket: WebSocket) -> None:
        await websocket.accept()
        self._sockets[user_id].add(websocket)
        self._roles[user_id] = role

    def disconnect(self, user_id: int, websocket: WebSocket) -> None:
        if user_id in self._sockets:
            self._sockets[user_id].discard(websocket)
            if not self._sockets[user_id]:
                self._sockets.pop(user_id, None)
                self._roles.pop(user_id, None)

    async def send_to_users(self, user_ids: Set[int], payload: dict) -> None:
        dead: List[tuple[int, WebSocket]] = []
        for uid in list(user_ids):
            for ws in list(self._sockets.get(uid, ())):
                try:
                    await ws.send_json(payload)
                except Exception:
                    dead.append((uid, ws))
        for uid, ws in dead:
            self.disconnect(uid, ws)

    async def broadcast_presence_ping(self) -> None:
        """Signals connected clients to refresh their role-scoped presence view."""
        all_uids = set(self._sockets.keys())
        if all_uids:
            await self.send_to_users(all_uids, {"type": "presence_update"})


ws_manager = ConnectionManager()


def _decode_ws_user(token: str, db: Session) -> Optional[User]:
    if not token:
        return None
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: Optional[str] = payload.get("sub")
        if not username:
            return None
    except JWTError:
        return None
    user = (
        db.query(User)
        .filter(func.lower(User.username) == username.strip().lower())
        .first()
    )
    if not user or not user.is_active:
        return None
    return user


def _check_rate_limit(user_id: int) -> None:
    now_ts = time.monotonic()
    bucket = _rate_buckets[user_id]
    while bucket and (now_ts - bucket[0]) > RATE_LIMIT_WINDOW_SECONDS:
        bucket.popleft()
    if len(bucket) >= RATE_LIMIT_MAX_MESSAGES:
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail="Rate limit exceeded. Please wait a moment before sending more messages.",
        )
    bucket.append(now_ts)


def _serialize_message(msg: ChatMessage, sender: Optional[User]) -> dict:
    return {
        "id": msg.id,
        "thread_id": msg.thread_id,
        "sender_id": msg.sender_id,
        "sender_name": sender.name if sender else "Unknown",
        "sender_username": sender.username if sender else "",
        "sender_role": sender.role if sender else "",
        "body": msg.body,
        "is_read": bool(msg.is_read),
        "created_at_utc": _utc_iso(msg.created_at_utc),
    }


def _serialize_thread(
    db: Session, thread: ChatThread, current_user: User, users_by_id: Dict[int, User], now: datetime
) -> dict:
    role = (current_user.role or "").strip().lower()
    initiator = users_by_id.get(thread.initiator_id)
    assigned = users_by_id.get(thread.assigned_officer_id) if thread.assigned_officer_id else None

    last_msg = (
        db.query(ChatMessage)
        .filter(ChatMessage.thread_id == thread.id)
        .order_by(ChatMessage.id.desc())
        .first()
    )
    unread_count = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.thread_id == thread.id,
            ChatMessage.sender_id != current_user.id,
            ChatMessage.is_read == False,
        )
        .count()
    )

    if thread.thread_type == "pilot_met":
        if role == "pilot":
            if assigned:
                is_on, eff_st = compute_presence(assigned, now)
                counterpart_name = assigned.name
                counterpart_username = assigned.username
                counterpart_role = "forecaster"
                counterpart_online = is_on
                counterpart_status = eff_st
            else:
                counterpart_name = "VCBI Met Duty Desk"
                counterpart_username = "DUTY-DESK"
                counterpart_role = "forecaster"
                # Desk is online if any forecaster is currently on_duty/away
                any_on = any(
                    compute_presence(u, now)[0]
                    for u in users_by_id.values()
                    if u.role == "forecaster" and u.is_active
                )
                counterpart_online = any_on
                counterpart_status = "on_duty" if any_on else "offline"
        else:
            is_on, eff_st = compute_presence(initiator, now) if initiator else (False, "offline")
            counterpart_name = initiator.name if initiator else "Pilot"
            counterpart_username = initiator.username if initiator else ""
            counterpart_role = "pilot"
            counterpart_online = is_on
            counterpart_status = eff_st
    else:  # met_admin
        if role == "forecaster":
            any_admin_on = any(
                compute_presence(u, now)[0]
                for u in users_by_id.values()
                if u.role == "admin" and u.is_active
            )
            counterpart_name = "System Administration"
            counterpart_username = "ADMIN-DESK"
            counterpart_role = "admin"
            counterpart_online = any_admin_on
            counterpart_status = "on_duty" if any_admin_on else "offline"
        else:
            is_on, eff_st = compute_presence(initiator, now) if initiator else (False, "offline")
            counterpart_name = initiator.name if initiator else "Met Officer"
            counterpart_username = initiator.username if initiator else ""
            counterpart_role = "forecaster"
            counterpart_online = is_on
            counterpart_status = eff_st

    return {
        "id": thread.id,
        "thread_type": thread.thread_type,
        "initiator_id": thread.initiator_id,
        "assigned_officer_id": thread.assigned_officer_id,
        "is_duty_desk": thread.thread_type == "pilot_met" and thread.assigned_officer_id is None,
        "flight_no": thread.flight_no,
        "status": thread.status,
        "counterpart_name": counterpart_name,
        "counterpart_username": counterpart_username,
        "counterpart_role": counterpart_role,
        "counterpart_online": counterpart_online,
        "counterpart_status": counterpart_status,
        "unread_count": unread_count,
        "last_message": last_msg.body if last_msg else "",
        "last_message_at_utc": _utc_iso(last_msg.created_at_utc if last_msg else thread.updated_at_utc),
        "updated_at_utc": _utc_iso(thread.updated_at_utc),
    }


# ── Schemas ────────────────────────────────────────────────────────


class HeartbeatRequest(BaseModel):
    duty_status: Optional[str] = None


class StatusUpdateRequest(BaseModel):
    duty_status: str  # 'on_duty', 'away', 'offline'


class ThreadCreateRequest(BaseModel):
    thread_type: Optional[str] = None  # 'pilot_met' or 'met_admin'
    target_user_id: Optional[int] = None
    flight_no: Optional[str] = None


class MessageCreateRequest(BaseModel):
    body: str


# ── Presence Endpoints ─────────────────────────────────────────────


@router.post("/chat/heartbeat")
async def heartbeat(
    payload: Optional[HeartbeatRequest] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.utcnow()
    prev_online, prev_status = compute_presence(current_user, now)

    current_user.last_seen_utc = now
    if payload and payload.duty_status in ("on_duty", "away"):
        current_user.duty_status = payload.duty_status
    elif (current_user.duty_status or "offline") == "offline":
        current_user.duty_status = "on_duty"

    db.commit()
    new_online, new_status = compute_presence(current_user, now)
    if prev_online != new_online or prev_status != new_status:
        await ws_manager.broadcast_presence_ping()

    return {
        "is_online": new_online,
        "duty_status": new_status,
        "last_seen_utc": _utc_iso(current_user.last_seen_utc),
    }


@router.post("/chat/status")
async def update_duty_status(
    payload: StatusUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    requested = payload.duty_status.strip().lower()
    if requested not in ("on_duty", "away", "offline"):
        raise HTTPException(
            status_code=400, detail="duty_status must be 'on_duty', 'away', or 'offline'."
        )
    current_user.duty_status = requested
    current_user.last_seen_utc = datetime.utcnow() if requested != "offline" else None
    db.commit()
    await ws_manager.broadcast_presence_ping()
    return {
        "is_online": requested in ("on_duty", "away"),
        "duty_status": requested,
    }


@router.post("/chat/offline")
async def mark_offline(
    token: Optional[str] = Query(default=None),
    db: Session = Depends(get_db),
):
    """
    Marks the authenticated user offline. Accepts ?token= so navigator.sendBeacon()
    works reliably on tab close / logout.
    """
    if not token:
        return {"ok": True}
    user = _decode_ws_user(token, db)
    if user:
        user.duty_status = "offline"
        user.last_seen_utc = None
        db.commit()
        await ws_manager.broadcast_presence_ping()
    return {"ok": True}


@router.get("/chat/presence")
def get_presence(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.utcnow()
    role = (current_user.role or "").strip().lower()
    active_users = db.query(User).filter(User.is_active == True).order_by(User.name.asc()).all()

    officers = [_serialize_user_presence(u, now) for u in active_users if u.role == "forecaster"]
    online_officers = [o for o in officers if o["is_online"]]

    admins: List[dict] = []
    online_admins: List[dict] = []
    if role in ("forecaster", "admin"):
        admins = [_serialize_user_presence(u, now) for u in active_users if u.role == "admin"]
        online_admins = [a for a in admins if a["is_online"]]

    _, my_status = compute_presence(current_user, now)
    return {
        "my_duty_status": my_status,
        "online_officers": online_officers,
        "all_officers": officers,
        "online_admins": online_admins,
        "all_admins": admins,
    }


# ── Messaging Endpoints ────────────────────────────────────────────


@router.get("/chat/threads")
def list_threads(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.utcnow()
    role = (current_user.role or "").strip().lower()

    if role == "pilot":
        threads = (
            db.query(ChatThread)
            .filter(
                ChatThread.thread_type == "pilot_met",
                ChatThread.initiator_id == current_user.id,
            )
            .order_by(ChatThread.updated_at_utc.desc())
            .all()
        )
    elif role == "forecaster":
        threads = (
            db.query(ChatThread)
            .filter(
                or_(
                    and_(
                        ChatThread.thread_type == "pilot_met",
                        or_(
                            ChatThread.assigned_officer_id == None,
                            ChatThread.assigned_officer_id == current_user.id,
                        ),
                    ),
                    and_(
                        ChatThread.thread_type == "met_admin",
                        ChatThread.initiator_id == current_user.id,
                    ),
                )
            )
            .order_by(ChatThread.updated_at_utc.desc())
            .all()
        )
    elif role == "admin":
        threads = (
            db.query(ChatThread)
            .filter(ChatThread.thread_type == "met_admin")
            .order_by(ChatThread.updated_at_utc.desc())
            .all()
        )
    else:
        threads = []

    all_users = db.query(User).all()
    users_by_id = {u.id: u for u in all_users}
    return [_serialize_thread(db, t, current_user, users_by_id, now) for t in threads]


@router.post("/chat/threads")
def open_or_create_thread(
    payload: ThreadCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    now = datetime.utcnow()
    role = (current_user.role or "").strip().lower()
    clean_flight = payload.flight_no.strip().upper()[:24] if payload.flight_no else None

    if role == "pilot":
        req_type = (payload.thread_type or "pilot_met").strip().lower()
        if req_type != "pilot_met":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Pilots can only message Met Officers or the VCBI Met Duty Desk.",
            )
        assigned_id: Optional[int] = None
        if payload.target_user_id is not None:
            target = (
                db.query(User)
                .filter(
                    User.id == payload.target_user_id,
                    User.role == "forecaster",
                    User.is_active == True,
                )
                .first()
            )
            if not target:
                raise HTTPException(status_code=404, detail="Selected Met Officer not found.")
            assigned_id = target.id

        thread = (
            db.query(ChatThread)
            .filter(
                ChatThread.thread_type == "pilot_met",
                ChatThread.initiator_id == current_user.id,
                ChatThread.assigned_officer_id == assigned_id,
                ChatThread.status == "open",
            )
            .first()
        )
        if not thread:
            thread = ChatThread(
                thread_type="pilot_met",
                initiator_id=current_user.id,
                assigned_officer_id=assigned_id,
                flight_no=clean_flight,
                status="open",
                created_at_utc=now,
                updated_at_utc=now,
            )
            db.add(thread)
            db.commit()
            db.refresh(thread)
        elif clean_flight and thread.flight_no != clean_flight:
            thread.flight_no = clean_flight
            thread.updated_at_utc = now
            db.commit()

    elif role == "forecaster":
        req_type = (payload.thread_type or "met_admin").strip().lower()
        if req_type == "met_admin":
            thread = (
                db.query(ChatThread)
                .filter(
                    ChatThread.thread_type == "met_admin",
                    ChatThread.initiator_id == current_user.id,
                    ChatThread.status == "open",
                )
                .first()
            )
            if not thread:
                thread = ChatThread(
                    thread_type="met_admin",
                    initiator_id=current_user.id,
                    assigned_officer_id=None,
                    flight_no=clean_flight,
                    status="open",
                    created_at_utc=now,
                    updated_at_utc=now,
                )
                db.add(thread)
                db.commit()
                db.refresh(thread)
        elif req_type == "pilot_met":
            if payload.target_user_id is None:
                raise HTTPException(status_code=400, detail="target_user_id (pilot) is required.")
            target = (
                db.query(User)
                .filter(
                    User.id == payload.target_user_id,
                    User.role == "pilot",
                    User.is_active == True,
                )
                .first()
            )
            if not target:
                raise HTTPException(status_code=404, detail="Selected Pilot not found.")
            thread = (
                db.query(ChatThread)
                .filter(
                    ChatThread.thread_type == "pilot_met",
                    ChatThread.initiator_id == target.id,
                    ChatThread.assigned_officer_id == current_user.id,
                    ChatThread.status == "open",
                )
                .first()
            )
            if not thread:
                thread = ChatThread(
                    thread_type="pilot_met",
                    initiator_id=target.id,
                    assigned_officer_id=current_user.id,
                    flight_no=clean_flight,
                    status="open",
                    created_at_utc=now,
                    updated_at_utc=now,
                )
                db.add(thread)
                db.commit()
                db.refresh(thread)
        else:
            raise HTTPException(status_code=400, detail="Invalid thread_type.")

    elif role == "admin":
        req_type = (payload.thread_type or "met_admin").strip().lower()
        if req_type != "met_admin":
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Admins can only message Met Officers via the met_admin channel.",
            )
        if payload.target_user_id is None:
            raise HTTPException(status_code=400, detail="target_user_id (Met Officer) is required.")
        target = (
            db.query(User)
            .filter(
                User.id == payload.target_user_id,
                User.role == "forecaster",
                User.is_active == True,
            )
            .first()
        )
        if not target:
            raise HTTPException(status_code=404, detail="Selected Met Officer not found.")

        thread = (
            db.query(ChatThread)
            .filter(
                ChatThread.thread_type == "met_admin",
                ChatThread.initiator_id == target.id,
                ChatThread.status == "open",
            )
            .first()
        )
        if not thread:
            thread = ChatThread(
                thread_type="met_admin",
                initiator_id=target.id,
                assigned_officer_id=current_user.id,
                status="open",
                created_at_utc=now,
                updated_at_utc=now,
            )
            db.add(thread)
            db.commit()
            db.refresh(thread)
    else:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Unauthorized role.")

    all_users = db.query(User).all()
    users_by_id = {u.id: u for u in all_users}
    return _serialize_thread(db, thread, current_user, users_by_id, now)


@router.get("/chat/threads/{thread_id}/messages")
def get_thread_messages(
    thread_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = db.query(ChatThread).filter(ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not can_access_thread(current_user, thread):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this conversation.",
        )

    messages = (
        db.query(ChatMessage)
        .filter(ChatMessage.thread_id == thread.id)
        .order_by(ChatMessage.id.asc())
        .limit(200)
        .all()
    )
    sender_ids = {m.sender_id for m in messages}
    senders = (
        {u.id: u for u in db.query(User).filter(User.id.in_(sender_ids)).all()}
        if sender_ids
        else {}
    )
    return [_serialize_message(m, senders.get(m.sender_id)) for m in messages]


@router.post("/chat/threads/{thread_id}/messages")
async def send_thread_message(
    thread_id: int,
    payload: MessageCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = db.query(ChatThread).filter(ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not can_access_thread(current_user, thread):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to post to this conversation.",
        )

    body = (payload.body or "").strip()
    if not body:
        raise HTTPException(status_code=400, detail="Message cannot be empty.")
    if len(body) > MAX_MESSAGE_LENGTH:
        raise HTTPException(
            status_code=400,
            detail=f"Message exceeds maximum length of {MAX_MESSAGE_LENGTH} characters.",
        )

    _check_rate_limit(current_user.id)

    now = datetime.utcnow()
    msg = ChatMessage(
        thread_id=thread.id,
        sender_id=current_user.id,
        body=body,
        is_read=False,
        created_at_utc=now,
    )
    thread.updated_at_utc = now
    current_user.last_seen_utc = now
    if (current_user.duty_status or "offline") == "offline":
        current_user.duty_status = "on_duty"

    db.add(msg)
    db.commit()
    db.refresh(msg)

    serialized = _serialize_message(msg, current_user)
    recipients = get_authorized_recipient_ids(db, thread)
    await ws_manager.send_to_users(
        recipients,
        {
            "type": "new_message",
            "thread_id": thread.id,
            "thread_type": thread.thread_type,
            "message": serialized,
        },
    )
    return serialized


@router.post("/chat/threads/{thread_id}/read")
async def mark_thread_read(
    thread_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    thread = db.query(ChatThread).filter(ChatThread.id == thread_id).first()
    if not thread:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if not can_access_thread(current_user, thread):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="You are not authorized to access this conversation.",
        )

    updated = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.thread_id == thread.id,
            ChatMessage.sender_id != current_user.id,
            ChatMessage.is_read == False,
        )
        .update({ChatMessage.is_read: True})
    )
    db.commit()

    if updated > 0:
        recipients = get_authorized_recipient_ids(db, thread)
        await ws_manager.send_to_users(
            recipients,
            {
                "type": "messages_read",
                "thread_id": thread.id,
                "reader_id": current_user.id,
            },
        )
    return {"marked_read": updated}


# ── Authenticated WebSocket Endpoint ───────────────────────────────


@router.websocket("/ws/chat")
async def chat_websocket(websocket: WebSocket, token: str = Query(default="")):
    db = SessionLocal()
    try:
        user = _decode_ws_user(token, db)
        if not user:
            await websocket.close(code=4401)
            return

        user_id = user.id
        user_role = (user.role or "").strip().lower()
        user.last_seen_utc = datetime.utcnow()
        if (user.duty_status or "offline") == "offline":
            user.duty_status = "on_duty"
        db.commit()
    finally:
        db.close()

    await ws_manager.connect(user_id, user_role, websocket)
    await ws_manager.broadcast_presence_ping()

    try:
        while True:
            data = await websocket.receive_json()
            if isinstance(data, dict) and data.get("type") == "ping":
                ping_db = SessionLocal()
                try:
                    u = ping_db.query(User).filter(User.id == user_id).first()
                    if u and u.is_active:
                        u.last_seen_utc = datetime.utcnow()
                        if (u.duty_status or "offline") == "offline":
                            u.duty_status = "on_duty"
                        ping_db.commit()
                finally:
                    ping_db.close()
                await websocket.send_json({"type": "pong"})
    except WebSocketDisconnect:
        pass
    except Exception:
        pass
    finally:
        ws_manager.disconnect(user_id, websocket)
