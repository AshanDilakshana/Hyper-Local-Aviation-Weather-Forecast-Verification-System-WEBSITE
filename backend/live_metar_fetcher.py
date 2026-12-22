import os
import sys
import math
import re
from datetime import datetime, timezone
import requests
from dotenv import load_dotenv

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if BASE_DIR not in sys.path:
    sys.path.append(BASE_DIR)

load_dotenv(os.path.join(BASE_DIR, ".env"))

from backend.data.database import SessionLocal, engine, Base
from backend.data.models import WeatherData, SystemLogs
from backend.api.physics_utils import calculate_relative_humidity

DEFAULT_METAR_URL = "https://aviationweather.gov/api/data/metar?ids=VCBI&format=json"
API_URL = os.getenv("METAR_API_URL", DEFAULT_METAR_URL).strip() or DEFAULT_METAR_URL


def log_event(db_session, level, component, message, details=None):
    try:
        log = SystemLogs(
            level=level, component=component, message=message, details=details
        )
        db_session.add(log)
        db_session.commit()
    except Exception as e:
        print(f"Failed to write log to DB: {e}")
        db_session.rollback()
    print(f"[{level}] {component}: {message}")


def extract_visibility_from_raw(raw_ob: str, visib_field=None) -> float:
    """
    Extracts visibility in meters from raw METAR (e.g., 9999) or falls back to API visib field.
    """
    if raw_ob:
        if "CAVOK" in raw_ob:
            return 9999.0
        match = re.search(r"KT\s+(?:\d{3}V\d{3}\s+)?(\d{4})\b", raw_ob)
        if match:
            return float(match.group(1))
    if visib_field is not None:
        if str(visib_field).strip() == "6+":
            return 9999.0
        try:
            return round(float(visib_field) * 1609.34, 0)
        except (ValueError, TypeError):
            pass
    return 9999.0


def extract_weather_and_clouds(raw_ob: str):
    """
    Extracts clouds (e.g., FEW018, SCT035) and weather phenomena (e.g., RA, HZ, TS).
    """
    parts = (raw_ob or "").split(" ")
    clouds = []
    weather = []

    cloud_prefixes = ("FEW", "SCT", "BKN", "OVC", "NSC", "CAVOK", "SKC")
    weather_codes = ("RA", "HZ", "BR", "FG", "TS", "DZ", "VCTS", "SHRA")

    for part in parts:
        if part.startswith(cloud_prefixes):
            clouds.append(part)
        elif any(w in part for w in weather_codes) and not part.startswith(
            cloud_prefixes
        ):
            if (
                part not in ("NOSIG", "METAR", "SPECI", "VCBI")
                and not re.match(r"\d{6}Z", part)
                and not part.endswith("KT")
                and "/" not in part
            ):
                weather.append(part)

    return (
        " ".join(clouds) if clouds else "NSC",
        " ".join(weather) if weather else None,
    )


def parse_metar_time(report_time_val, obs_time_val=None) -> datetime:
    if report_time_val:
        time_str = str(report_time_val).strip()
        for fmt in (
            "%Y-%m-%dT%H:%M:%S.%fZ",
            "%Y-%m-%dT%H:%M:%SZ",
            "%Y-%m-%d %H:%M:%S",
        ):
            try:
                return datetime.strptime(time_str, fmt)
            except ValueError:
                pass
        try:
            from dateutil import parser

            return parser.parse(time_str).replace(tzinfo=None)
        except Exception:
            pass
    if obs_time_val is not None:
        try:
            return datetime.fromtimestamp(int(obs_time_val), tz=timezone.utc).replace(
                tzinfo=None
            )
        except Exception:
            pass
    return datetime.utcnow()


def safe_float(val):
    if val is None:
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def fetch_and_store_live_metar(hours=None) -> int:
    """
    Fetches live METAR observations from AviationWeather API for VCBI.
    Automatically detects time gap since last database record (up to 48 hours)
    to recover observations after offline periods.
    """
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()

    if hours is None:
        try:
            last_rec = (
                db.query(WeatherData).order_by(WeatherData.timestamp_utc.desc()).first()
            )
            if last_rec and last_rec.timestamp_utc:
                gap_hours = (
                    datetime.utcnow() - last_rec.timestamp_utc
                ).total_seconds() / 3600.0
                hours = max(2, min(48, math.ceil(gap_hours + 2)))
            else:
                hours = 24
        except Exception:
            hours = 24

    print(f"[{datetime.now()}] Fetching METAR data for VCBI (Last {hours} hours)...")
    separator = "&" if "?" in API_URL else "?"
    url = f"{API_URL}{separator}hours={hours}"
    try:
        response = requests.get(url, timeout=15)
        response.raise_for_status()

        if not response.text or not response.text.strip():
            log_event(
                db,
                "WARNING",
                f"Live_METAR_Fetcher_{hours}H",
                "Empty response from AviationWeather API.",
            )
            return 0

        try:
            data = response.json()
        except Exception as json_err:
            log_event(
                db,
                "WARNING",
                f"Live_METAR_Fetcher_{hours}H",
                f"Non-JSON response from API: {json_err}",
            )
            return 0

        if not isinstance(data, list) or len(data) == 0:
            log_event(
                db,
                "WARNING",
                f"Live_METAR_Fetcher_{hours}H",
                "No data returned from API.",
            )
            return 0

        records_added = 0
        for ob in reversed(data):  # Oldest to newest
            raw_ob = ob.get("rawOb", "")
            report_time_val = ob.get("reportTime")
            obs_time_val = ob.get("obsTime")
            if not report_time_val and obs_time_val is None:
                continue

            dt = parse_metar_time(report_time_val, obs_time_val)
            year = dt.year
            month = dt.month
            date = dt.day
            time_utc = dt.strftime("%H%M")

            existing = (
                db.query(WeatherData)
                .filter_by(year=year, month=month, date=date, time_utc=time_utc)
                .first()
            )
            if existing:
                continue

            wind_dir = safe_float(ob.get("wdir"))
            wind_speed_kts = safe_float(ob.get("wspd"))
            dry_temp_c = safe_float(ob.get("temp"))
            dew_point_c = safe_float(ob.get("dewp"))
            qnh_hpa = safe_float(ob.get("altim"))

            rh_percent = calculate_relative_humidity(dry_temp_c, dew_point_c)
            visibility = extract_visibility_from_raw(raw_ob, ob.get("visib"))
            clouds, weather = extract_weather_and_clouds(raw_ob)

            new_record = WeatherData(
                timestamp_utc=dt,
                year=year,
                month=month,
                date=date,
                time_utc=time_utc,
                wind_dir=wind_dir,
                wind_speed_kts=wind_speed_kts,
                visibility=visibility,
                weather=weather,
                clouds=clouds,
                dry_temp_c=dry_temp_c,
                dew_point_c=dew_point_c,
                rh_percent=rh_percent,
                qnh_hpa=qnh_hpa,
            )
            db.add(new_record)
            records_added += 1

        db.commit()
        if records_added > 0:
            log_event(
                db,
                "SUCCESS",
                f"Live_METAR_Fetcher_{hours}H",
                f"Added {records_added} new live METAR record(s).",
            )
        else:
            log_event(
                db,
                "INFO",
                f"Live_METAR_Fetcher_{hours}H",
                "No new METAR records. All fetched data already exists in DB.",
            )

        return records_added
    except Exception as e:
        log_event(
            db,
            "ERROR",
            f"Live_METAR_Fetcher_{hours}H",
            f"Error fetching live METAR: {str(e)}",
        )
        return 0
    finally:
        db.close()


if __name__ == "__main__":
    fetch_and_store_live_metar(hours=2)
