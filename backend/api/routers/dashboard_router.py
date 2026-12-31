from fastapi import APIRouter, HTTPException, Depends
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import User, WeatherData, VerifiedForecast
from backend.api.routers.auth_router import require_roles
from backend.live_metar_fetcher import fetch_and_store_live_metar

router = APIRouter(prefix="/api", tags=["Dashboard API"])


@router.get("/recent-observations")
def get_recent_observations(limit: int = 10, db: Session = Depends(get_db)):
    """Fetch the most recent METAR observation records from the weather_data table."""
    try:
        records = (
            db.query(WeatherData)
            .order_by(WeatherData.timestamp_utc.desc())
            .limit(limit)
            .all()
        )
        records.reverse()

        results = []
        for r in records:
            results.append(
                {
                    "report_time": (
                        r.timestamp_utc.isoformat() if r.timestamp_utc else ""
                    ),
                    "temperature": r.dry_temp_c if r.dry_temp_c is not None else 0,
                    "dew_point": r.dew_point_c if r.dew_point_c is not None else 0,
                    "pressure": r.qnh_hpa if r.qnh_hpa is not None else 0,
                    "humidity": r.rh_percent if r.rh_percent is not None else 0,
                    "wind_speed": (
                        r.wind_speed_kts if r.wind_speed_kts is not None else 0
                    ),
                    "wind_direction": r.wind_dir if r.wind_dir is not None else 0,
                    "visibility": r.visibility if r.visibility is not None else 0,
                    "clouds": r.clouds if r.clouds else "NSC",
                    "raw_ob": r.weather if r.weather else "METAR VCBI",
                }
            )
        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/latest-forecast")
def get_latest_forecast(db: Session = Depends(get_db)):
    """Fetch the latest live METAR observation and the latest Duty Meteorologist verified forecast."""
    try:
        latest_ob = (
            db.query(WeatherData).order_by(WeatherData.timestamp_utc.desc()).first()
        )
        latest_verified = (
            db.query(VerifiedForecast).order_by(VerifiedForecast.created_at.desc()).first()
        )

        response = {}

        if latest_ob:
            response["observation"] = {
                "report_time": (
                    latest_ob.timestamp_utc.isoformat()
                    if latest_ob.timestamp_utc
                    else ""
                ),
                "temperature": (
                    latest_ob.dry_temp_c if latest_ob.dry_temp_c is not None else 0
                ),
                "dew_point": (
                    latest_ob.dew_point_c if latest_ob.dew_point_c is not None else 0
                ),
                "pressure": latest_ob.qnh_hpa if latest_ob.qnh_hpa is not None else 0,
                "humidity": (
                    latest_ob.rh_percent if latest_ob.rh_percent is not None else 0
                ),
                "wind_speed": (
                    latest_ob.wind_speed_kts
                    if latest_ob.wind_speed_kts is not None
                    else 0
                ),
                "wind_direction": (
                    latest_ob.wind_dir if latest_ob.wind_dir is not None else 0
                ),
                "visibility": (
                    latest_ob.visibility if latest_ob.visibility is not None else 0
                ),
                "clouds": latest_ob.clouds or "NSC",
            }

        if latest_verified:
            response["verified_forecast"] = {
                "id": latest_verified.id,
                "target_time": (
                    latest_verified.target_time.isoformat()
                    if latest_verified.target_time
                    else ""
                ),
                "created_at": (
                    latest_verified.created_at.isoformat()
                    if latest_verified.created_at
                    else ""
                ),
                "temperature": latest_verified.dry_temp_c,
                "dew_point": latest_verified.dew_point_c,
                "pressure": latest_verified.qnh_hpa,
                "humidity": latest_verified.rh_percent,
                "wind_speed": latest_verified.wind_speed_kts,
                "wind_direction": latest_verified.wind_dir,
                "visibility": latest_verified.visibility,
                "clouds": latest_verified.clouds or "",
                "remarks": latest_verified.remarks or "",
            }

        return response
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/verification-history")
def get_verification_history(db: Session = Depends(get_db)):
    """
    Compares Duty Meteorologist VerifiedForecast records against actual arriving
    METAR WeatherData observations for automated post-event forecast verification.
    """
    try:
        results = []
        verified_records = (
            db.query(VerifiedForecast)
            .order_by(VerifiedForecast.target_time.desc())
            .limit(20)
            .all()
        )

        for vf in verified_records:
            if not vf.target_time:
                continue

            actual = (
                db.query(WeatherData)
                .filter(
                    WeatherData.year == vf.target_time.year,
                    WeatherData.month == vf.target_time.month,
                    WeatherData.date == vf.target_time.day,
                    WeatherData.time_utc == vf.target_time.strftime("%H%M"),
                )
                .first()
            )

            if actual and actual.dry_temp_c is not None and actual.qnh_hpa is not None:
                t_err = (
                    abs((vf.dry_temp_c or 0) - actual.dry_temp_c)
                    if vf.dry_temp_c is not None
                    else None
                )
                p_err = (
                    abs((vf.qnh_hpa or 0) - actual.qnh_hpa)
                    if vf.qnh_hpa is not None
                    else None
                )
                w_err = (
                    abs((vf.wind_speed_kts or 0) - actual.wind_speed_kts)
                    if vf.wind_speed_kts is not None and actual.wind_speed_kts is not None
                    else None
                )

                results.append(
                    {
                        "forecast_id": vf.id,
                        "forecast_report_time": vf.target_time.isoformat(),
                        "forecast_temperature": vf.dry_temp_c,
                        "actual_temperature": actual.dry_temp_c,
                        "temp_error": round(t_err, 2) if t_err is not None else None,
                        "temp_status": (
                            "MATCH" if t_err is not None and t_err <= 1.0 else "VARIANCE"
                        ),
                        "forecast_pressure": vf.qnh_hpa,
                        "actual_pressure": actual.qnh_hpa,
                        "pressure_error": round(p_err, 2) if p_err is not None else None,
                        "pressure_status": (
                            "MATCH" if p_err is not None and p_err <= 2.0 else "VARIANCE"
                        ),
                        "forecast_wind_speed": vf.wind_speed_kts,
                        "actual_wind_speed": actual.wind_speed_kts,
                        "wind_error": round(w_err, 2) if w_err is not None else None,
                    }
                )

        return results
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.post("/sync-now")
def sync_now(current_user: User = Depends(require_roles("forecaster", "admin"))):
    """Trigger an immediate live METAR synchronization."""
    try:
        added = fetch_and_store_live_metar()
        return {
            "message": "Live METAR synchronization completed.",
            "records_added": added,
            "status": "ok",
        }
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
