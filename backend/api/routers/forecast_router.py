import io
import re
from datetime import datetime
import pandas as pd
from fastapi import APIRouter, Depends, HTTPException, File, UploadFile
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import SystemLogs, User, VerifiedForecast
from backend.api.routers.auth_router import get_current_user, require_roles
from backend.api.schemas import VerifiedForecastRequest, VerifiedForecastBulkRequest
from backend.api.physics_utils import (
    calculate_relative_humidity,
    calculate_runway_wind_components,
)

MAX_UPLOAD_BYTES = 5 * 1024 * 1024  # 5 MB limit for CSV/Excel uploads

router = APIRouter(
    prefix="/forecasts",
    tags=["Verified Forecasts"],
)


def _parse_iso_naive(val: str | None) -> datetime:
    if not val:
        return datetime.utcnow()
    return datetime.fromisoformat(val.replace("Z", "+00:00")).replace(tzinfo=None)


def _compute_wind_components_if_missing(req: VerifiedForecastRequest):
    hw = req.headwind_kts
    cw = req.crosswind_kts
    if (hw is None or cw is None) and req.wind_speed_kts is not None:
        comp = calculate_runway_wind_components(
            wind_speed_kts=req.wind_speed_kts,
            wind_dir_deg=req.wind_dir,
            runway_heading_deg=40,
        )
        if hw is None:
            hw = comp["headwind_kts"]
        if cw is None:
            cw = comp["crosswind_kts"]
    return hw, cw


@router.post("/verify")
def create_verified_forecast(
    req: VerifiedForecastRequest,
    current_user: User = Depends(require_roles("forecaster", "admin")),
    db: Session = Depends(get_db),
):
    target_dt = _parse_iso_naive(req.target_time)
    created_dt = _parse_iso_naive(req.created_at) if req.created_at else datetime.utcnow()

    rh = req.rh_percent
    if rh is None and req.dry_temp_c is not None and req.dew_point_c is not None:
        rh = calculate_relative_humidity(req.dry_temp_c, req.dew_point_c)

    hw, cw = _compute_wind_components_if_missing(req)

    vf = VerifiedForecast(
        target_time=target_dt,
        created_at=created_dt,
        dry_temp_c=req.dry_temp_c,
        dew_point_c=req.dew_point_c,
        wind_speed_kts=req.wind_speed_kts,
        wind_dir=req.wind_dir if req.wind_dir is not None else 0.0,
        rh_percent=rh,
        clouds=req.clouds,
        visibility=req.visibility,
        qnh_hpa=req.qnh_hpa,
        headwind_kts=hw,
        crosswind_kts=cw,
        remarks=req.remarks,
    )
    db.add(vf)
    db.commit()
    db.refresh(vf)

    db.add(
        SystemLogs(
            level="SUCCESS",
            component="Forecast_Verification",
            message=f"Duty Meteorologist verified and published forecast VF-{vf.id}.",
            details=f"Target: {target_dt.strftime('%d%H%MZ')}, Wind: {vf.wind_speed_kts}kt / {vf.wind_dir}°, QNH: {vf.qnh_hpa} hPa",
        )
    )
    db.commit()

    return {"message": "Verified forecast saved", "id": vf.id}


@router.put("/verify/{id}")
def update_verified_forecast(
    id: int,
    req: VerifiedForecastRequest,
    current_user: User = Depends(require_roles("forecaster", "admin")),
    db: Session = Depends(get_db),
):
    vf = db.query(VerifiedForecast).filter(VerifiedForecast.id == id).first()
    if not vf:
        raise HTTPException(status_code=404, detail="Verified forecast not found")

    target_dt = _parse_iso_naive(req.target_time)
    created_dt = _parse_iso_naive(req.created_at) if req.created_at else vf.created_at

    rh = req.rh_percent
    if rh is None and req.dry_temp_c is not None and req.dew_point_c is not None:
        rh = calculate_relative_humidity(req.dry_temp_c, req.dew_point_c)

    hw, cw = _compute_wind_components_if_missing(req)

    vf.target_time = target_dt
    vf.created_at = created_dt
    vf.dry_temp_c = req.dry_temp_c
    vf.dew_point_c = req.dew_point_c
    vf.wind_speed_kts = req.wind_speed_kts
    vf.wind_dir = req.wind_dir if req.wind_dir is not None else 0.0
    vf.rh_percent = rh
    vf.clouds = req.clouds
    vf.visibility = req.visibility
    vf.qnh_hpa = req.qnh_hpa
    vf.headwind_kts = hw
    vf.crosswind_kts = cw
    if req.remarks is not None:
        vf.remarks = req.remarks

    db.add(
        SystemLogs(
            level="INFO",
            component="Forecast_Verification",
            message=f"Duty Meteorologist updated verified forecast VF-{vf.id}.",
            details=f"Target: {target_dt.strftime('%d%H%MZ')}",
        )
    )
    db.commit()
    return {"message": "Verified forecast updated", "id": vf.id}


@router.get("/verified/latest")
def get_latest_verified_forecast(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    record = db.query(VerifiedForecast).order_by(VerifiedForecast.id.desc()).first()
    if not record:
        raise HTTPException(status_code=404, detail="No verified forecasts found")
    return record


@router.get("/recent-verified")
def get_recent_verified_forecasts(
    limit: int = 12,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(VerifiedForecast)
        .order_by(VerifiedForecast.id.desc())
        .limit(limit)
        .all()
    )


@router.post("/upload-csv")
async def upload_csv_forecasts(
    file: UploadFile = File(...),
    current_user: User = Depends(require_roles("forecaster", "admin")),
):
    if not file.filename or not file.filename.lower().endswith((".csv", ".xlsx", ".xls")):
        raise HTTPException(
            status_code=400, detail="Only CSV or Excel files are allowed."
        )

    contents = await file.read()
    if len(contents) > MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Uploaded file exceeds the 5 MB maximum size limit.",
        )
    try:
        if file.filename.lower().endswith(".csv"):
            df = pd.read_csv(io.BytesIO(contents))
        else:
            df = pd.read_excel(io.BytesIO(contents))
    except Exception as e:
        raise HTTPException(status_code=400, detail=f"Error reading file: {e}")

    parsed_records = []
    now = datetime.utcnow()
    base_date = now.date()

    for _, row in df.iterrows():
        def get_val(keys):
            for k in keys:
                if k in df.columns:
                    val = row[k]
                    return val if pd.notna(val) else None
            return None

        utc_val = get_val(["UTC", "Time (UTC)", "Time", "time"])
        if utc_val is None:
            continue

        wind_str = str(get_val(["Wind (deg/kt)", "Wind", "wind"]) or "")
        temp_val = get_val(["Air Temp (deg C)", "Temp", "temp", "Dry Temp"])
        dew_val = get_val(["Dew Point (deg C)", "Dew Point", "Dew", "dewp"])
        qnh_val = get_val(["QNH (hPa)", "QNH", "qnh"])
        vis_val = get_val(["Visibility", "Visibility (m)", "vis"])
        clouds_val = get_val(["Clouds", "Cloud", "clouds"])
        remarks_val = get_val(["Remarks", "remarks"])
        date_val = get_val(["Date", "date"])

        wind_dir = 0.0
        wind_speed = 0.0
        if (
            wind_str
            and str(wind_str).strip()
            and str(wind_str).strip().lower() != "nan"
        ):
            clean_wind = str(wind_str).strip()
            if "/" in clean_wind:
                parts = clean_wind.split("/")
                if len(parts) == 2:
                    try:
                        wind_dir = float(parts[0].strip())
                        wind_speed = float(parts[1].strip())
                    except ValueError:
                        pass
            else:
                clean_wind = clean_wind.split(".")[0].strip().zfill(5)
                match = re.search(r"^(\d{3})(\d{2,3})$", clean_wind)
                if match:
                    wind_dir = float(match.group(1))
                    wind_speed = float(match.group(2))

        try:
            if date_val:
                utc_clean = str(int(float(utc_val))).zfill(4) if str(utc_val).replace(".", "", 1).isdigit() else str(utc_val).strip().zfill(4)
                dt_str = f"{date_val} {utc_clean}"
                target_time = pd.to_datetime(
                    dt_str, format="%Y-%m-%d %H%M", errors="coerce"
                )
                if pd.isna(target_time):
                    target_time = pd.to_datetime(dt_str, errors="coerce")
                if pd.isna(target_time):
                    target_time = now
            else:
                time_str = str(int(float(utc_val))).zfill(4)
                target_time = datetime.strptime(
                    f"{base_date} {time_str}", "%Y-%m-%d %H%M"
                )
        except Exception:
            target_time = now

        parsed_records.append(
            {
                "target_time": (
                    target_time.isoformat()
                    if hasattr(target_time, "isoformat")
                    else str(target_time)
                ),
                "dry_temp_c": float(temp_val) if temp_val is not None else None,
                "dew_point_c": float(dew_val) if dew_val is not None else None,
                "qnh_hpa": float(qnh_val) if qnh_val is not None else None,
                "visibility": float(vis_val) if vis_val is not None else None,
                "clouds": str(clouds_val) if clouds_val is not None else None,
                "wind_dir": wind_dir,
                "wind_speed_kts": wind_speed,
                "remarks": str(remarks_val) if remarks_val is not None else None,
            }
        )

    return {"records": parsed_records}


@router.post("/bulk-verify")
def bulk_verify_forecasts(
    req: VerifiedForecastBulkRequest,
    current_user: User = Depends(require_roles("forecaster", "admin")),
    db: Session = Depends(get_db),
):
    for forecast in req.forecasts:
        target_dt = _parse_iso_naive(forecast.target_time)
        existing = (
            db.query(VerifiedForecast)
            .filter(VerifiedForecast.target_time == target_dt)
            .first()
        )

        rh = forecast.rh_percent
        if rh is None and forecast.dry_temp_c is not None and forecast.dew_point_c is not None:
            rh = calculate_relative_humidity(forecast.dry_temp_c, forecast.dew_point_c)

        hw, cw = _compute_wind_components_if_missing(forecast)

        if existing:
            if forecast.dew_point_c is not None:
                existing.dew_point_c = forecast.dew_point_c
            if forecast.dry_temp_c is not None:
                existing.dry_temp_c = forecast.dry_temp_c
            if forecast.wind_speed_kts is not None:
                existing.wind_speed_kts = forecast.wind_speed_kts
            if forecast.wind_dir is not None:
                existing.wind_dir = forecast.wind_dir
            if rh is not None:
                existing.rh_percent = rh
            if forecast.clouds is not None:
                existing.clouds = forecast.clouds
            if forecast.visibility is not None:
                existing.visibility = forecast.visibility
            if forecast.qnh_hpa is not None:
                existing.qnh_hpa = forecast.qnh_hpa
            if hw is not None:
                existing.headwind_kts = hw
            if cw is not None:
                existing.crosswind_kts = cw
            if forecast.remarks is not None:
                existing.remarks = forecast.remarks
        else:
            db.add(
                VerifiedForecast(
                    target_time=target_dt,
                    dry_temp_c=forecast.dry_temp_c,
                    dew_point_c=forecast.dew_point_c,
                    wind_speed_kts=forecast.wind_speed_kts,
                    wind_dir=forecast.wind_dir,
                    rh_percent=rh,
                    clouds=forecast.clouds,
                    visibility=forecast.visibility,
                    qnh_hpa=forecast.qnh_hpa,
                    headwind_kts=hw,
                    crosswind_kts=cw,
                    remarks=forecast.remarks,
                )
            )

    db.add(
        SystemLogs(
            level="SUCCESS",
            component="Forecast_Verification",
            message=f"Bulk verified and published {len(req.forecasts)} forecast record(s) from CSV/Excel.",
        )
    )
    db.commit()
    return {
        "message": f"Successfully processed {len(req.forecasts)} verified forecasts."
    }
