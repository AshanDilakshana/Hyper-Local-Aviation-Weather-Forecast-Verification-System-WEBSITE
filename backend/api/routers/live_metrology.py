from fastapi import APIRouter, Depends, HTTPException, Query
from backend.data.database import SessionLocal
from backend.data.models import User, WeatherData
from backend.api.routers.auth_router import require_roles
from backend.live_metar_fetcher import fetch_and_store_live_metar
from backend.api.physics_utils import (
    calculate_pressure_altitude,
    calculate_isa_temperature,
    calculate_density_altitude,
    classify_vcbi_density_altitude,
    get_aviation_performance_impact,
    calculate_runway_wind_components,
    calculate_relative_humidity,
    calculate_flight_category,
)

router = APIRouter(prefix="/live-metrology", tags=["Live Meteorology Data API"])


def _format_wind_dir(wind_dir, wind_speed_kts):
    if wind_dir is None and wind_speed_kts is not None:
        if wind_speed_kts > 0:
            return "VRB"
        if wind_speed_kts == 0:
            return 0
    return wind_dir


def _serialize_weather_record(r: WeatherData) -> dict:
    return {
        "timestamp_utc": r.timestamp_utc.isoformat() if r.timestamp_utc else None,
        "year": r.year,
        "month": r.month,
        "date": r.date,
        "time_utc": str(r.time_utc).zfill(4) if r.time_utc is not None else "0000",
        "metar_speci": "METAR",
        "wind_dir": _format_wind_dir(r.wind_dir, r.wind_speed_kts),
        "wind_speed_kts": r.wind_speed_kts,
        "visibility": r.visibility,
        "weather": r.weather,
        "clouds": r.clouds,
        "dry_temp_c": r.dry_temp_c,
        "dew_point_c": r.dew_point_c,
        "rh_percent": r.rh_percent,
        "qnh_hpa": r.qnh_hpa,
    }


@router.get("/current")
def get_current_live_weather():
    """
    Returns the most recent live METAR observation from the database.
    If the database is empty, attempts an immediate live METAR sync first.
    """
    db = SessionLocal()
    try:
        latest_record = (
            db.query(WeatherData)
            .order_by(WeatherData.timestamp_utc.desc(), WeatherData.id.desc())
            .first()
        )
        if not latest_record:
            db.close()
            fetch_and_store_live_metar(hours=12)
            db = SessionLocal()
            latest_record = (
                db.query(WeatherData)
                .order_by(WeatherData.timestamp_utc.desc(), WeatherData.id.desc())
                .first()
            )

        if not latest_record:
            raise HTTPException(
                status_code=404,
                detail="No weather observation data available in the database.",
            )

        payload = _serialize_weather_record(latest_record)
        payload["source"] = "live"
        return payload
    finally:
        db.close()


@router.get("/recent")
def get_recent_live_weather(limit: int = Query(12, ge=1, le=200)):
    """
    Returns the most recent `limit` METAR records from the database (newest first).
    """
    db = SessionLocal()
    try:
        records = (
            db.query(WeatherData)
            .order_by(WeatherData.timestamp_utc.desc(), WeatherData.id.desc())
            .limit(limit)
            .all()
        )
        return [_serialize_weather_record(r) for r in records]
    finally:
        db.close()


@router.get("/aviation-metrics")
def get_live_aviation_metrics(
    runway_heading: int = Query(
        40, description="Active runway heading in degrees (40 for RWY 04, 220 for RWY 22)"
    )
):
    """
    Pure deterministic aviation physics calculations derived from the latest live METAR:
    - Runway Headwind & Crosswind components (trigonometric)
    - Pressure Altitude, ISA Temperature, Density Altitude & VCBI Performance Classification
    - Dewpoint Spread, Relative Humidity & Flight Category (VFR/MVFR/IFR)
    """
    db = SessionLocal()
    try:
        latest = (
            db.query(WeatherData)
            .order_by(WeatherData.timestamp_utc.desc(), WeatherData.id.desc())
            .first()
        )
        if not latest:
            raise HTTPException(
                status_code=404,
                detail="No METAR observation available to compute aviation metrics.",
            )

        wind_components = calculate_runway_wind_components(
            wind_speed_kts=latest.wind_speed_kts,
            wind_dir_deg=latest.wind_dir,
            runway_heading_deg=runway_heading,
        )

        qnh = latest.qnh_hpa if latest.qnh_hpa is not None else 1013.25
        temp = latest.dry_temp_c if latest.dry_temp_c is not None else 28.0
        dewp = latest.dew_point_c

        pa_ft = calculate_pressure_altitude(qnh)
        isa_temp_c = calculate_isa_temperature(pa_ft)
        da_ft = calculate_density_altitude(pa_ft, temp, isa_temp_c)
        da_class = classify_vcbi_density_altitude(da_ft)
        perf_impact = get_aviation_performance_impact(da_class)

        rh = latest.rh_percent
        if rh is None and dewp is not None:
            rh = calculate_relative_humidity(temp, dewp)

        dewpoint_spread_c = (
            round(float(temp) - float(dewp), 1)
            if temp is not None and dewp is not None
            else None
        )
        flight_category = calculate_flight_category(latest.visibility, latest.clouds)

        return {
            "station": "VCBI",
            "observation_time_utc": (
                latest.timestamp_utc.isoformat() if latest.timestamp_utc else None
            ),
            "time_utc": str(latest.time_utc).zfill(4) if latest.time_utc else "0000",
            "flight_category": flight_category,
            "runway_wind": wind_components,
            "density_altitude": {
                "pressure_altitude_ft": round(pa_ft, 1),
                "isa_temperature_c": round(isa_temp_c, 1),
                "isa_deviation_c": round(float(temp) - isa_temp_c, 1),
                "density_altitude_ft": round(da_ft, 1),
                "classification": da_class,
                "performance_impact": perf_impact,
                "temperature_c": round(float(temp), 1),
                "qnh_hpa": round(float(qnh), 1),
            },
            "thermodynamics": {
                "dry_temp_c": latest.dry_temp_c,
                "dew_point_c": latest.dew_point_c,
                "dewpoint_spread_c": dewpoint_spread_c,
                "rh_percent": rh,
                "fog_risk": (
                    "ELEVATED"
                    if dewpoint_spread_c is not None and dewpoint_spread_c <= 2.0
                    else "LOW"
                ),
            },
        }
    finally:
        db.close()


@router.post("/sync")
def force_sync_weather(
    current_user: User = Depends(require_roles("forecaster", "admin")),
):
    """
    Manually triggers an immediate fetch of live METAR observations from aviationweather.gov.
    """
    try:
        records_added = fetch_and_store_live_metar()
        return {
            "message": "Live METAR data successfully synchronized.",
            "records_added": records_added,
        }
    except Exception as e:
        raise HTTPException(
            status_code=500, detail=f"Failed to sync weather data: {str(e)}"
        )
