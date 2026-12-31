import io
import os
from datetime import datetime
from typing import Optional
import pandas as pd
import requests
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import (
    ChatMessage,
    ChatThread,
    FlightTimeAndFlights,
    PilotFlightPlan,
    RouteAlternatives,
    SystemLogs,
    User,
)
from backend.api.routers.auth_router import get_password_hash, require_roles
from backend.api.routers.chat_router import compute_presence, _utc_iso

router = APIRouter(
    prefix="/admin",
    tags=["Admin"],
    dependencies=[Depends(require_roles("admin"))],
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB limit for CSV/Excel bulk uploads


def _forbid_admin_target(user: User):
    if (user.role or "").strip().lower() == "admin":
        raise HTTPException(
            status_code=403,
            detail="Administrator accounts cannot be modified through this endpoint.",
        )


class UserStatusUpdate(BaseModel):
    is_active: bool


class UserApprovalUpdate(BaseModel):
    action: str  # 'approve' or 'reject'


class UserDetailUpdate(BaseModel):
    username: Optional[str] = None
    name: Optional[str] = None
    email: Optional[str] = None
    role: Optional[str] = None
    organisation: Optional[str] = None
    station: Optional[str] = None


class UserPasswordReset(BaseModel):
    new_password: str


class FlightScheduleCreate(BaseModel):
    flight: str
    departure_time_local: str
    destination: str
    time_period_mins: int


class FlightScheduleUpdate(BaseModel):
    flight: Optional[str] = None
    departure_time_local: Optional[str] = None
    destination: Optional[str] = None
    time_period_mins: Optional[int] = None


class RouteAltCreate(BaseModel):
    region_name: str
    airports: str  # Comma-separated ICAO codes


class RouteAltUpdate(BaseModel):
    region_name: Optional[str] = None
    airports: Optional[str] = None


# ── User Management ────────────────────────────────────────────────


@router.get("/users")
def get_users(db: Session = Depends(get_db)):
    now = datetime.utcnow()
    users = db.query(User).order_by(User.id.asc()).all()
    result = []
    for u in users:
        is_online, eff_status = compute_presence(u, now)
        result.append(
            {
                "id": u.id,
                "username": u.username,
                "name": u.name,
                "email": u.email,
                "role": u.role,
                "organisation": u.organisation,
                "station": u.station,
                "is_active": u.is_active,
                "approval_status": (u.approval_status or "approved"),
                "is_online": is_online,
                "duty_status": eff_status,
                "last_seen_utc": _utc_iso(u.last_seen_utc),
            }
        )
    return result


@router.put("/users/{id}/status")
def update_user_status(
    id: int, status: UserStatusUpdate, db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    _forbid_admin_target(user)
    user.is_active = status.is_active
    if status.is_active and (user.approval_status or "approved") != "approved":
        user.approval_status = "approved"
    db.commit()

    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Users",
            message=f"User {user.username} {'activated' if status.is_active else 'deactivated'}.",
        )
    )
    db.commit()
    return {
        "message": "Status updated successfully",
        "is_active": user.is_active,
        "approval_status": user.approval_status or "approved",
    }


@router.put("/users/{id}/approval")
def update_user_approval(
    id: int, payload: UserApprovalUpdate, db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    _forbid_admin_target(user)

    action = (payload.action or "").strip().lower()
    if action not in ("approve", "reject"):
        raise HTTPException(status_code=400, detail="Action must be 'approve' or 'reject'.")

    if action == "approve":
        user.approval_status = "approved"
        user.is_active = True
        log_level = "SUCCESS"
        log_msg = f"User {user.username} ({user.name}) approved and activated by admin."
    else:
        user.approval_status = "rejected"
        user.is_active = False
        log_level = "WARNING"
        log_msg = f"User {user.username} ({user.name}) access request rejected by admin."

    db.commit()
    db.add(
        SystemLogs(
            level=log_level,
            component="Admin_Users",
            message=log_msg,
        )
    )
    db.commit()
    return {
        "message": log_msg,
        "is_active": user.is_active,
        "approval_status": user.approval_status,
    }


@router.put("/users/{id}")
def update_user_details(
    id: int, data: UserDetailUpdate, db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    _forbid_admin_target(user)

    old_username = user.username
    username_changed = False
    if data.username is not None:
        new_username = data.username.strip()
        if not new_username:
            raise HTTPException(status_code=400, detail="User ID / username cannot be empty.")
        if new_username != old_username:
            existing = (
                db.query(User)
                .filter(func.lower(User.username) == new_username.lower(), User.id != user.id)
                .first()
            )
            if existing:
                raise HTTPException(
                    status_code=400,
                    detail=f"User ID '{new_username}' is already assigned to another account.",
                )
            user.username = new_username
            username_changed = True
            # Keep historical flight plans linked to the updated Officer / Licence ID
            db.query(PilotFlightPlan).filter(
                PilotFlightPlan.pilot_reference == old_username
            ).update({PilotFlightPlan.pilot_reference: new_username})

            # Rename any local briefing PDFs so the user keeps access to their documents
            try:
                from backend.api.routers.pilot_router import DOCS_DIR

                safe_old = "".join(c for c in old_username if c.isalnum() or c in ("-", "_"))
                safe_new = "".join(c for c in new_username if c.isalnum() or c in ("-", "_"))
                if safe_old and safe_new and safe_old != safe_new and os.path.exists(DOCS_DIR):
                    old_prefix = f"briefing_{safe_old}_"
                    new_prefix = f"briefing_{safe_new}_"
                    for fname in os.listdir(DOCS_DIR):
                        if fname.startswith(old_prefix) and fname.endswith(".pdf"):
                            os.rename(
                                os.path.join(DOCS_DIR, fname),
                                os.path.join(DOCS_DIR, fname.replace(old_prefix, new_prefix, 1)),
                            )
            except Exception as rename_err:
                print(f"[WARN] Could not rename local PDFs on ID change: {rename_err}")

    if data.name is not None:
        user.name = data.name
    if data.email is not None:
        user.email = data.email
    if data.role is not None:
        user.role = data.role
    if data.organisation is not None:
        user.organisation = data.organisation
    if data.station is not None:
        user.station = data.station

    db.commit()
    log_msg = (
        f"User ID changed from {old_username} to {user.username} and details updated by admin."
        if username_changed
        else f"User {user.username} details updated by admin."
    )
    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Users",
            message=log_msg,
        )
    )
    db.commit()
    db.refresh(user)
    return {
        "id": user.id,
        "username": user.username,
        "name": user.name,
        "email": user.email,
        "role": user.role,
        "organisation": user.organisation,
        "station": user.station,
        "is_active": user.is_active,
    }


@router.put("/users/{id}/password")
def reset_user_password(
    id: int, data: UserPasswordReset, db: Session = Depends(get_db)
):
    user = db.query(User).filter(User.id == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    _forbid_admin_target(user)

    if len(data.new_password) < 6:
        raise HTTPException(
            status_code=400, detail="Password must be at least 6 characters."
        )

    user.hashed_password = get_password_hash(data.new_password)
    db.commit()

    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Users",
            message=f"Password reset for user {user.username} by admin.",
        )
    )
    db.commit()
    return {"message": f"Password for {user.username} has been reset successfully."}


@router.delete("/users/{id}")
def delete_user_permanently(id: int, db: Session = Depends(get_db)):
    """
    Permanently deletes a non-admin user and cascades deletion across all
    associated database records (chat messages, chat threads, flight plans)
    and generated briefing PDFs (local disk + Supabase Storage).
    """
    user = db.query(User).filter(User.id == id).first()
    if not user:
        raise HTTPException(status_code=404, detail="User not found")
    _forbid_admin_target(user)

    username = user.username
    name = user.name
    role = user.role
    safe_ref = "".join(c for c in (username or "") if c.isalnum() or c in ("-", "_"))

    # 1. Cascade delete chat messages & threads (FK-safe order)
    owned_thread_ids = [
        row[0]
        for row in db.query(ChatThread.id)
        .filter(ChatThread.initiator_id == user.id)
        .all()
    ]
    deleted_messages = 0
    if owned_thread_ids:
        deleted_messages += (
            db.query(ChatMessage)
            .filter(ChatMessage.thread_id.in_(owned_thread_ids))
            .delete(synchronize_session=False)
        )
    deleted_messages += (
        db.query(ChatMessage)
        .filter(ChatMessage.sender_id == user.id)
        .delete(synchronize_session=False)
    )
    # Reassign any threads assigned to a deleted Met Officer back to Duty Desk
    db.query(ChatThread).filter(ChatThread.assigned_officer_id == user.id).update(
        {ChatThread.assigned_officer_id: None}, synchronize_session=False
    )
    deleted_threads = (
        db.query(ChatThread)
        .filter(ChatThread.initiator_id == user.id)
        .delete(synchronize_session=False)
    )

    # 2. Delete all pilot flight plans belonging to this user
    deleted_plans = (
        db.query(PilotFlightPlan)
        .filter(func.lower(PilotFlightPlan.pilot_reference) == (username or "").lower())
        .delete(synchronize_session=False)
    )

    # 3. Delete the user record itself
    db.delete(user)
    db.commit()

    # 4. Delete local briefing & preview PDFs
    deleted_local_pdfs = 0
    deleted_cloud_pdfs = 0
    try:
        from backend.api.routers.pilot_router import (
            DOCS_DIR,
            SUPABASE_KEY,
            SUPABASE_STORAGE_BUCKET,
            SUPABASE_URL,
            _list_pilot_pdfs_from_supabase_storage,
        )

        if safe_ref and os.path.exists(DOCS_DIR):
            for fname in os.listdir(DOCS_DIR):
                if (
                    fname.startswith(f"briefing_{safe_ref}_")
                    or fname.startswith(f"preview_{safe_ref}_")
                ) and fname.endswith(".pdf"):
                    try:
                        os.remove(os.path.join(DOCS_DIR, fname))
                        deleted_local_pdfs += 1
                    except Exception:
                        pass

        # 5. Best-effort delete cloud PDFs from Supabase Storage if configured
        if safe_ref and SUPABASE_URL and SUPABASE_KEY and SUPABASE_STORAGE_BUCKET:
            cloud_items = _list_pilot_pdfs_from_supabase_storage(f"briefing_{safe_ref}_")
            cloud_names = [item["name"] for item in cloud_items if item.get("name")]
            if cloud_names:
                del_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_STORAGE_BUCKET}"
                headers = {
                    "apikey": SUPABASE_KEY,
                    "Authorization": f"Bearer {SUPABASE_KEY}",
                    "Content-Type": "application/json",
                }
                resp = requests.delete(
                    del_url, headers=headers, json={"prefixes": cloud_names}, timeout=10
                )
                if resp.status_code in (200, 204):
                    deleted_cloud_pdfs = len(cloud_names)
    except Exception as cleanup_err:
        print(f"[WARN] File cleanup warning after deleting user {username}: {cleanup_err}")

    db.add(
        SystemLogs(
            level="WARNING",
            component="Admin_Users",
            message=f"User {username} ({name}, {role}) and all associated data permanently deleted by admin.",
            details=(
                f"Removed: {deleted_plans} flight plans, {deleted_threads} chat threads, "
                f"{deleted_messages} messages, {deleted_local_pdfs} local PDFs, "
                f"{deleted_cloud_pdfs} cloud PDFs."
            ),
        )
    )
    db.commit()

    return {
        "message": f"User {username} and all associated data deleted permanently.",
        "deleted": {
            "flight_plans": deleted_plans,
            "chat_threads": deleted_threads,
            "chat_messages": deleted_messages,
            "local_pdfs": deleted_local_pdfs,
            "cloud_pdfs": deleted_cloud_pdfs,
        },
    }


# ── Flight Schedules ───────────────────────────────────────────────


@router.get("/flights")
def get_flights(db: Session = Depends(get_db)):
    return (
        db.query(FlightTimeAndFlights)
        .order_by(FlightTimeAndFlights.id.asc())
        .all()
    )


@router.post("/flights")
def add_flight(flight: FlightScheduleCreate, db: Session = Depends(get_db)):
    new_flight = FlightTimeAndFlights(
        flight=flight.flight,
        departure_time_local=flight.departure_time_local,
        destination=flight.destination.upper(),
        time_period_mins=flight.time_period_mins,
    )
    db.add(new_flight)
    db.commit()
    db.refresh(new_flight)
    return new_flight


@router.put("/flights/{id}")
def update_flight(
    id: int, flight: FlightScheduleUpdate, db: Session = Depends(get_db)
):
    db_flight = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.id == id)
        .first()
    )
    if not db_flight:
        raise HTTPException(status_code=404, detail="Flight not found")

    if flight.flight is not None:
        db_flight.flight = flight.flight
    if flight.departure_time_local is not None:
        db_flight.departure_time_local = flight.departure_time_local
    if flight.destination is not None:
        db_flight.destination = flight.destination.upper()
    if flight.time_period_mins is not None:
        db_flight.time_period_mins = flight.time_period_mins

    db.commit()
    db.refresh(db_flight)
    return db_flight


@router.delete("/flights/{id}")
def delete_flight(id: int, db: Session = Depends(get_db)):
    db_flight = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.id == id)
        .first()
    )
    if not db_flight:
        raise HTTPException(status_code=404, detail="Flight not found")
    db.delete(db_flight)
    db.commit()
    return {"message": "Flight deleted successfully"}


@router.post("/flights/bulk-upload")
async def bulk_upload_flights(
    file: UploadFile = File(...), db: Session = Depends(get_db)
):
    if not file.filename or not file.filename.lower().endswith(
        (".csv", ".xlsx", ".xls")
    ):
        raise HTTPException(
            status_code=400,
            detail="Invalid file format. Please upload a CSV or Excel file.",
        )

    try:
        contents = await file.read()
        if len(contents) > MAX_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Uploaded file exceeds the 5 MB maximum size limit.",
            )
        if file.filename.lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(contents))
        else:
            df = pd.read_excel(io.BytesIO(contents))

        df.columns = [
            c.strip().lower().replace(" ", "").replace("_", "") for c in df.columns
        ]

        required_cols = ["flight", "departuretime", "destination", "durationmins"]
        for col in required_cols:
            if col not in df.columns:
                raise HTTPException(
                    status_code=400,
                    detail=(
                        f"Missing required column in file: '{col}'. "
                        "Ensure your file has columns for Flight, Departure Time, Destination, and Duration Mins."
                    ),
                )

        df = df.dropna(how="all")

        new_flights = []
        for _, row in df.iterrows():
            f_val = str(row.get("flight", "")).strip()
            if f_val.lower() == "nan":
                f_val = None

            dep_val = str(row.get("departuretime", "")).strip()
            if dep_val.lower() == "nan":
                dep_val = None

            dest_val = str(row.get("destination", "")).strip().upper()
            if dest_val == "NAN":
                dest_val = None

            new_flights.append(
                FlightTimeAndFlights(
                    flight=f_val,
                    departure_time_local=dep_val,
                    destination=dest_val,
                    time_period_mins=(
                        int(row["durationmins"])
                        if pd.notna(row.get("durationmins"))
                        else 0
                    ),
                )
            )

        db.bulk_save_objects(new_flights)
        db.commit()

        db.add(
            SystemLogs(
                level="SUCCESS",
                component="Admin_BulkUpload",
                message=f"Successfully imported {len(new_flights)} flights via bulk upload.",
            )
        )
        db.commit()

        return {"message": f"Successfully imported {len(new_flights)} flights."}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Error processing file: {str(e)}"
        )


# ── Route Alternatives ─────────────────────────────────────────────


@router.get("/routes")
def get_routes(db: Session = Depends(get_db)):
    return (
        db.query(RouteAlternatives)
        .order_by(RouteAlternatives.id.asc())
        .all()
    )


@router.post("/routes")
def add_route(route: RouteAltCreate, db: Session = Depends(get_db)):
    existing = (
        db.query(RouteAlternatives)
        .filter(RouteAlternatives.region_name == route.region_name)
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail=f"Region '{route.region_name}' already exists.",
        )
    new_route = RouteAlternatives(
        region_name=route.region_name, airports=route.airports
    )
    db.add(new_route)
    db.commit()
    db.refresh(new_route)

    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Routes",
            message=f"Route region '{route.region_name}' created.",
        )
    )
    db.commit()
    return new_route


@router.put("/routes/{id}")
def update_route(
    id: int, route: RouteAltUpdate, db: Session = Depends(get_db)
):
    db_route = (
        db.query(RouteAlternatives).filter(RouteAlternatives.id == id).first()
    )
    if not db_route:
        raise HTTPException(status_code=404, detail="Route not found")
    if route.region_name is not None:
        db_route.region_name = route.region_name
    if route.airports is not None:
        db_route.airports = route.airports
    db.commit()
    db.refresh(db_route)

    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Routes",
            message=f"Route region '{db_route.region_name}' updated.",
        )
    )
    db.commit()
    return db_route


@router.delete("/routes/{id}")
def delete_route(id: int, db: Session = Depends(get_db)):
    db_route = (
        db.query(RouteAlternatives).filter(RouteAlternatives.id == id).first()
    )
    if not db_route:
        raise HTTPException(status_code=404, detail="Route not found")
    name = db_route.region_name
    db.delete(db_route)
    db.commit()

    db.add(
        SystemLogs(
            level="INFO",
            component="Admin_Routes",
            message=f"Route region '{name}' deleted.",
        )
    )
    db.commit()
    return {"message": f"Route '{name}' deleted successfully."}


# ── System Logs & Dashboard Stats ──────────────────────────────────


@router.get("/logs")
def get_system_logs(db: Session = Depends(get_db)):
    return (
        db.query(SystemLogs)
        .order_by(SystemLogs.timestamp_utc.desc())
        .limit(500)
        .all()
    )


@router.get("/stats")
def get_dashboard_stats(db: Session = Depends(get_db)):
    total_users = db.query(User).count()
    active_users = db.query(User).filter(User.is_active == True).count()
    pending_users = db.query(User).filter(User.approval_status == "pending").count()
    total_flights = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.flight != None)
        .count()
    )
    total_routes = db.query(RouteAlternatives).count()
    recent_logs = (
        db.query(SystemLogs)
        .order_by(SystemLogs.timestamp_utc.desc())
        .limit(5)
        .all()
    )

    return {
        "total_users": total_users,
        "active_users": active_users,
        "pending_users": pending_users,
        "inactive_users": total_users - active_users,
        "total_flights": total_flights,
        "total_routes": total_routes,
        "recent_logs": recent_logs,
    }
