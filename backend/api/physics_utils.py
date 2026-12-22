import math
from typing import Optional


def calculate_pressure_altitude(qnh_hpa: float, field_elevation_ft: float = 28.0) -> float:
    """
    Calculates Pressure Altitude (PA) in feet.
    Standard barometric formula referenced to 1013.25 hPa plus field elevation (VCBI = 28 ft).
    """
    if qnh_hpa is None or qnh_hpa <= 0:
        return field_elevation_ft
    return field_elevation_ft + 145366.45 * (1.0 - math.pow(qnh_hpa / 1013.25, 0.190284))


def calculate_isa_temperature(pa_ft: float) -> float:
    """
    Calculates International Standard Atmosphere (ISA) Temperature in Celsius at a given Pressure Altitude.
    Formula: T_ISA = 15.0 - 1.98 * (PA / 1000)
    """
    return 15.0 - 1.98 * (pa_ft / 1000.0)


def calculate_density_altitude(
    pa_ft: float, actual_temp_c: float, isa_temp_c: float
) -> float:
    """
    Calculates Density Altitude (DA) in feet.
    Formula: DA = PA + 120 * (T_actual - T_ISA)
    """
    return pa_ft + 120.0 * (actual_temp_c - isa_temp_c)


def classify_vcbi_density_altitude(
    da_ft: float, p75: float = 1868.2, p90: float = 2041.1
) -> str:
    """
    Classifies VCBI Density Altitude into NORMAL, ELEVATED, or HIGH based on historical percentiles.
    """
    if da_ft <= p75:
        return "NORMAL"
    if da_ft <= p90:
        return "ELEVATED"
    return "HIGH"


def get_aviation_performance_impact(classification: str) -> str:
    """
    Returns an operational summary of potential aircraft takeoff and climb performance impact.
    """
    if classification == "NORMAL":
        return "Standard performance expected. No significant density altitude limitations."
    if classification == "ELEVATED":
        return "Slightly reduced climb performance and longer take-off rolls expected."
    if classification == "HIGH":
        return (
            "Unusually high density altitude relative to historical VCBI conditions. "
            "Aircraft take-off and climb performance may be notably affected."
        )
    return "Unknown"


def calculate_runway_wind_components(
    wind_speed_kts: Optional[float],
    wind_dir_deg: Optional[float],
    runway_heading_deg: int = 40,
) -> dict:
    """
    Deterministic trigonometric calculation of Runway Headwind and Crosswind components.
    BIA Katunayake (VCBI) operates Runway 04 (040 deg) and Runway 22 (220 deg).
    """
    rwy_label = "RWY 04" if runway_heading_deg == 40 else (
        "RWY 22" if runway_heading_deg == 220 else f"RWY {runway_heading_deg // 10:02d}"
    )

    if wind_speed_kts is None:
        return {
            "runway": rwy_label,
            "runway_heading_deg": runway_heading_deg,
            "wind_speed_kts": 0.0,
            "wind_dir_deg": wind_dir_deg,
            "headwind_kts": 0.0,
            "crosswind_kts": 0.0,
            "status": "NO_DATA",
            "message": "No wind speed observation available.",
        }

    if wind_dir_deg is None or wind_speed_kts == 0:
        return {
            "runway": rwy_label,
            "runway_heading_deg": runway_heading_deg,
            "wind_speed_kts": round(float(wind_speed_kts), 1),
            "wind_dir_deg": "VRB" if wind_speed_kts > 0 else 0,
            "headwind_kts": 0.0,
            "crosswind_kts": round(float(wind_speed_kts), 1) if wind_speed_kts > 0 else 0.0,
            "status": "CALM" if wind_speed_kts == 0 else "VARIABLE",
            "message": "Calm winds." if wind_speed_kts == 0 else "Variable wind direction.",
        }

    angle_rad = math.radians(float(wind_dir_deg) - float(runway_heading_deg))
    headwind = float(wind_speed_kts) * math.cos(angle_rad)
    crosswind = abs(float(wind_speed_kts) * math.sin(angle_rad))

    if crosswind >= 20.0 or headwind <= -10.0:
        status = "WARNING"
        message = "Strong crosswind or tailwind component exceeds standard caution limits."
    elif crosswind >= 15.0 or headwind <= -5.0:
        status = "CAUTION"
        message = "Moderate crosswind or tailwind component present on active runway."
    else:
        status = "NORMAL"
        message = "Runway wind vector within normal operational limits."

    return {
        "runway": rwy_label,
        "runway_heading_deg": runway_heading_deg,
        "wind_speed_kts": round(float(wind_speed_kts), 1),
        "wind_dir_deg": round(float(wind_dir_deg), 1),
        "headwind_kts": round(headwind, 1),
        "crosswind_kts": round(crosswind, 1),
        "status": status,
        "message": message,
    }


def calculate_relative_humidity(
    temp_c: Optional[float], dewp_c: Optional[float]
) -> Optional[float]:
    """
    Calculates Relative Humidity (%) using the Magnus-Tetens formula.
    """
    if temp_c is None or dewp_c is None:
        return None
    try:
        beta = (17.625 * float(dewp_c)) / (243.04 + float(dewp_c))
        alpha = (17.625 * float(temp_c)) / (243.04 + float(temp_c))
        rh = 100.0 * math.exp(beta - alpha)
        return round(min(100.0, max(0.0, rh)), 2)
    except Exception:
        return None


def calculate_flight_category(
    visibility_m: Optional[float], clouds: Optional[str] = None
) -> str:
    """
    Determines ICAO/FAA-aligned flight category (VFR, MVFR, IFR) from visibility and cloud ceiling.
    """
    vis = float(visibility_m) if visibility_m is not None else 9999.0
    ceiling_ft = 10000

    if clouds:
        for token in str(clouds).split():
            if token.startswith(("BKN", "OVC")) and len(token) >= 6 and token[3:6].isdigit():
                layer_ft = int(token[3:6]) * 100
                ceiling_ft = min(ceiling_ft, layer_ft)

    if vis < 5000 or ceiling_ft < 1000:
        return "IFR"
    if vis < 8000 or ceiling_ft < 3000:
        return "MVFR"
    return "VFR"
