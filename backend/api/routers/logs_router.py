from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import SystemLogs, User
from backend.api.routers.auth_router import get_current_user, require_roles

router = APIRouter(
    prefix="/logs",
    tags=["System & Activity Logs API"],
)


class LogCreate(BaseModel):
    level: str = "INFO"  # INFO, SUCCESS, WARNING, ERROR
    component: str
    message: str
    details: Optional[str] = None


# Clean operational seed logs if database is freshly initialized
SEED_LOGS = [
    {
        "level": "SUCCESS",
        "component": "Live_METAR_Fetcher",
        "message": "Synchronized latest METAR data from BIA/Katunayake (VCBI) weather station.",
        "details": "Automated 32-minute station polling active",
    },
    {
        "level": "SUCCESS",
        "component": "Forecast_Verification",
        "message": "Duty Meteorologist verified and published take-off forecast guidance.",
        "details": "Station: VCBI, Active Runway: RWY 04/22",
    },
    {
        "level": "INFO",
        "component": "Pilot_Briefing",
        "message": "Flight crew accessed ICAO pre-flight meteorological briefing console.",
        "details": "Origin: VCBI (Bandaranaike International Airport)",
    },
    {
        "level": "INFO",
        "component": "System",
        "message": "Department of Meteorology Aviation Weather Automation System online.",
        "details": "Automated METAR & Briefing PDF Pipeline Active",
    },
]


def ensure_seed_logs(db: Session):
    try:
        total = db.query(SystemLogs).count()
        if total == 0:
            for seed in SEED_LOGS:
                db.add(
                    SystemLogs(
                        timestamp_utc=datetime.utcnow(),
                        level=seed["level"],
                        component=seed["component"],
                        message=seed["message"],
                        details=seed["details"],
                    )
                )
            db.commit()
    except Exception as e:
        db.rollback()
        print("Error seeding logs:", e)


@router.get("")
@router.get("/")
def get_system_logs(
    role: Optional[str] = Query(
        None, description="Deprecated query hint; role is enforced from JWT"
    ),
    level: Optional[str] = Query(None, description="Filter by log level"),
    limit: int = Query(50, ge=1, le=500, description="Max logs to return"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ensure_seed_logs(db)

    query = db.query(SystemLogs)

    # Always enforce role scoping from verified JWT (never trust client query param)
    if (current_user.role or "").strip().lower() == "pilot":
        query = query.filter(
            (SystemLogs.component.ilike("Pilot_%"))
            | (SystemLogs.component.ilike("Flight_%"))
            | (SystemLogs.component.ilike("Briefing%"))
            | (SystemLogs.component.ilike("Forecast_Verification%"))
        )

    if level and level.upper() != "ALL":
        query = query.filter(SystemLogs.level.ilike(level))

    records = query.order_by(SystemLogs.timestamp_utc.desc()).limit(limit).all()

    return [
        {
            "id": r.id,
            "timestamp_utc": (
                r.timestamp_utc.isoformat()
                if r.timestamp_utc
                else datetime.utcnow().isoformat()
            ),
            "level": (r.level or "INFO").upper(),
            "component": r.component,
            "message": r.message,
            "details": r.details,
        }
        for r in records
    ]


@router.post("")
@router.post("/")
def create_log(
    log_data: LogCreate,
    current_user: User = Depends(require_roles("forecaster", "admin")),
    db: Session = Depends(get_db),
):
    try:
        new_log = SystemLogs(
            timestamp_utc=datetime.utcnow(),
            level=(log_data.level or "INFO").upper()[:16],
            component=(log_data.component or "System")[:80],
            message=(log_data.message or "")[:500],
            details=log_data.details[:2000] if log_data.details else None,
        )
        db.add(new_log)
        db.commit()
        db.refresh(new_log)
        return {"message": "Log entry created", "id": new_log.id}
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Failed to record log: {str(e)}")
