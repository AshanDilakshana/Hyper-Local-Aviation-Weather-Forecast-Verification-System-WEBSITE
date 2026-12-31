import os
import re
import json
import uuid
import time
from datetime import datetime, timedelta
from typing import List, Optional
import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import (
    SystemLogs,
    VerifiedForecast,
    RouteAlternatives,
    FlightTimeAndFlights,
    PilotFlightPlan,
    User,
)
from backend.api.routers.auth_router import get_current_user

from reportlab.lib.pagesizes import A4
from reportlab.lib import colors
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
    PageBreak,
    Image as RLImage,
)
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfbase import pdfmetrics
from reportlab.lib.fonts import addMapping

BACKEND_DIR = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
FONT_DIR = os.path.join(BACKEND_DIR, "assets", "fonts")
IMAGES_DIR = os.path.join(BACKEND_DIR, "assets", "images")
FM_FONT_PATH = os.path.join(FONT_DIR, "FM Ababld-Bold.TTF")
NOTO_FONT_PATH = os.path.join(FONT_DIR, "NotoSansSinhala-Regular.ttf")

TAF_API_URL = os.getenv(
    "TAF_API_URL", "https://aviationweather.gov/api/data/taf"
).strip()
WEATHER_FAX_BASE_URL = os.getenv(
    "WEATHER_FAX_BASE_URL", "https://aviationweather.gov/data/products/fax"
).strip().rstrip("/")
OPEN_METEO_API_URL = os.getenv(
    "OPEN_METEO_API_URL", "https://api.open-meteo.com/v1/forecast"
).strip()

# Optional Supabase Storage integration for persistent cloud PDF briefings
SUPABASE_URL = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
SUPABASE_KEY = os.getenv("SUPABASE_KEY", "").strip()
SUPABASE_STORAGE_BUCKET = os.getenv("SUPABASE_STORAGE_BUCKET", "").strip()


def _upload_pdf_to_supabase_storage(filepath: str, filename: str) -> Optional[str]:
    """
    Uploads a confirmed official briefing PDF to Supabase Storage when
    SUPABASE_URL, SUPABASE_KEY, and SUPABASE_STORAGE_BUCKET are configured.
    Returns the public download URL on success, or None to fall back to local /documents/.
    """
    if not (SUPABASE_URL and SUPABASE_KEY and SUPABASE_STORAGE_BUCKET):
        return None
    upload_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_STORAGE_BUCKET}/{filename}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/pdf",
        "x-upsert": "true",
    }
    try:
        with open(filepath, "rb") as pdf_file:
            resp = requests.post(upload_url, headers=headers, data=pdf_file, timeout=15)
        if resp.status_code in (200, 201):
            return f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_STORAGE_BUCKET}/{filename}"
        print(f"[WARN] Supabase Storage upload returned {resp.status_code}: {resp.text[:200]}")
    except Exception as exc:
        print(f"[WARN] Supabase Storage upload failed (using local file fallback): {exc}")
    return None


def _list_pilot_pdfs_from_supabase_storage(prefix: str) -> List[dict]:
    """
    Lists confirmed briefing PDFs for a pilot from Supabase Storage if configured.
    """
    if not (SUPABASE_URL and SUPABASE_KEY and SUPABASE_STORAGE_BUCKET):
        return []
    list_url = f"{SUPABASE_URL}/storage/v1/object/list/{SUPABASE_STORAGE_BUCKET}"
    headers = {
        "apikey": SUPABASE_KEY,
        "Authorization": f"Bearer {SUPABASE_KEY}",
        "Content-Type": "application/json",
    }
    try:
        resp = requests.post(
            list_url,
            headers=headers,
            json={"prefix": "", "limit": 100, "search": prefix},
            timeout=10,
        )
        if resp.status_code == 200 and isinstance(resp.json(), list):
            items = []
            for obj in resp.json():
                name = obj.get("name", "")
                if name.startswith(prefix) and name.endswith(".pdf"):
                    items.append(
                        {
                            "name": name,
                            "created_at": obj.get("created_at"),
                            "url": f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_STORAGE_BUCKET}/{name}",
                        }
                    )
            return items
    except Exception as exc:
        print(f"[WARN] Supabase Storage list failed: {exc}")
    return []

try:
    if os.path.exists(FM_FONT_PATH):
        pdfmetrics.registerFont(TTFont("FMSinhala", FM_FONT_PATH))
        addMapping("FMSinhala", 0, 0, "FMSinhala")
        pdfmetrics.registerFont(TTFont("fmsinhala", FM_FONT_PATH))
        addMapping("fmsinhala", 0, 0, "fmsinhala")

    if os.path.exists(NOTO_FONT_PATH):
        pdfmetrics.registerFont(TTFont("NotoSinhala", NOTO_FONT_PATH))
        addMapping("NotoSinhala", 0, 0, "NotoSinhala")
except Exception as e:
    print(f"Warning loading Sinhala PDF fonts: {e}")


def draw_page_border(canvas, doc):
    canvas.saveState()
    canvas.setStrokeColor(colors.black)
    canvas.setLineWidth(2)
    canvas.rect(20, 20, doc.pagesize[0] - 40, doc.pagesize[1] - 40)
    canvas.restoreState()


router = APIRouter(
    prefix="/pilot",
    tags=["Pilot Flight Planning & Briefing"],
    dependencies=[Depends(get_current_user)],
)

_PREVIEW_FILENAME_RE = re.compile(
    r"^preview_[A-Za-z0-9_-]+_[A-Z0-9]+_[A-Z0-9]+_[0-9a-f-]+\.pdf$"
)

DATA_DIR = os.path.join(BACKEND_DIR, "data")
DOCS_DIR = os.path.join(DATA_DIR, "documents")
TEMP_MAP_DIR = os.path.join(DATA_DIR, "temp_maps")

os.makedirs(DOCS_DIR, exist_ok=True)
os.makedirs(TEMP_MAP_DIR, exist_ok=True)


class FlightPlanRequest(BaseModel):
    departure: str
    destination: str
    departure_time: str
    area: str
    flight_levels: List[str]
    maps: List[str]
    pilot_reference: Optional[str] = "guest"
    flight_no: Optional[str] = ""
    preview_only: bool = False
    preview_url: Optional[str] = None


def get_noaa_model_base_time(ref_time: Optional[datetime] = None) -> datetime:
    """
    Returns the estimated synoptic base run time (00, 06, 12, or 18 UTC) of the latest
    NOAA weather fax product cycle.
    """
    if ref_time is None:
        ref_time = datetime.utcnow()
    effective = ref_time - timedelta(hours=3, minutes=45)
    base_hour = (effective.hour // 6) * 6
    return effective.replace(hour=base_hour, minute=0, second=0, microsecond=0)


def get_forecast_lead_times(
    dep_dt: datetime, duration_mins: int, base_dt: Optional[datetime] = None
) -> List[str]:
    """
    Calculates forecast lead times (F06..F36) corresponding to departure and arrival stages.
    """
    if base_dt is None:
        base_dt = get_noaa_model_base_time()

    dep_lead = (dep_dt - base_dt).total_seconds() / 3600.0
    arr_lead = dep_lead + (duration_mins / 60.0)

    if dep_lead < 0 or dep_lead > 48:
        dep_lead = float((dep_dt.hour - base_dt.hour) % 24)
        if dep_lead < 3:
            dep_lead += 24.0
        arr_lead = dep_lead + (duration_mins / 60.0)

    def find_closest_fh(lead_hours: float) -> int:
        return int(max(6, min(36, round(lead_hours / 6.0) * 6)))

    dep_fh = find_closest_fh(dep_lead)
    arr_fh = find_closest_fh(arr_lead)

    fhs = [dep_fh]
    if arr_fh != dep_fh and (duration_mins / 60.0) >= 5.0:
        fhs.append(arr_fh)

    return [f"{fh:02d}" for fh in fhs]


def get_live_map(
    map_type: str, flight_level: str, area: str, forecast_hour: str
) -> Optional[str]:
    area_code = area.split()[-1].lower() if "Area" in area else "d"
    fl_code = flight_level.replace("FL", "") if "FL" in flight_level else "340"
    if "SIGWX" in map_type.upper():
        url = f"{WEATHER_FAX_BASE_URL}/F24_sigwx_hi_{area_code}.gif"
    else:
        url = f"{WEATHER_FAX_BASE_URL}/F{forecast_hour}_wind_{fl_code}_{area_code}.gif"

    filename = f"{uuid.uuid4()}.gif"
    filepath = os.path.join(TEMP_MAP_DIR, filename)

    try:
        time.sleep(0.3)
        response = requests.get(url, timeout=10)
        if response.status_code == 200:
            with open(filepath, "wb") as f:
                f.write(response.content)
            return filepath
        return None
    except Exception:
        return None


def fetch_tafs(airports: List[str]) -> str:
    if not airports:
        return "No alternative airports found."
    base = TAF_API_URL.split("?")[0]
    url = f"{base}?ids={','.join(airports)}&format=raw"
    try:
        res = requests.get(url, timeout=10)
        if res.status_code == 200 and res.text.strip():
            return res.text
        return "TAF data not available from NOAA."
    except Exception:
        return "Failed to fetch TAF data."


def fetch_hire_ascent() -> tuple:
    wind_str = "VRB05"
    temp_str = "-05"
    try:
        base = OPEN_METEO_API_URL.split("?")[0]
        url = (
            f"{base}?latitude=7.1803&longitude=79.8833"
            "&current=temperature_500hPa,wind_speed_500hPa,wind_direction_500hPa&wind_speed_unit=kn"
        )
        res = requests.get(url, timeout=5)
        if res.status_code == 200:
            data = res.json().get("current", {})
            wd = data.get("wind_direction_500hPa")
            ws = data.get("wind_speed_500hPa")
            temp = data.get("temperature_500hPa")

            if wd is not None and ws is not None:
                wind_str = f"{int(wd):03d}{int(ws):02d}"
            if temp is not None:
                temp_int = int(temp)
                temp_str = (
                    f"-{abs(temp_int):02d}" if temp_int < 0 else f"+{abs(temp_int):02d}"
                )
    except Exception as e:
        print("Error fetching HRI ASCENT:", e)
    return wind_str, temp_str


def generate_briefing_pdf(
    filepath: str,
    req: FlightPlanRequest,
    duration_mins: int,
    arrival_time: datetime,
    forecasts: List[VerifiedForecast],
    taf_text: str,
):
    doc = SimpleDocTemplate(
        filepath,
        pagesize=A4,
        rightMargin=30,
        leftMargin=30,
        topMargin=30,
        bottomMargin=18,
    )
    styles = getSampleStyleSheet()
    title_style = styles["Heading1"]
    title_style.alignment = 1

    elements = []
    temp_maps_to_delete = []

    # --- PAGE 1: COVER PAGE ---
    elements.append(
        Paragraph(
            "<b>Serial No: - FF / 2023 / 11 / 02</b>",
            ParagraphStyle(name="Right", alignment=2, fontName="Helvetica-Bold"),
        )
    )
    elements.append(Spacer(1, 15))

    emblem_img_path = os.path.join(IMAGES_DIR, "emblem.png")
    if os.path.exists(emblem_img_path):
        try:
            img = RLImage(emblem_img_path, width=1.5 * inch, height=1.5 * inch)
            elements.append(img)
            elements.append(Spacer(1, 5))
        except Exception:
            pass

    if os.path.exists(FM_FONT_PATH):
        sinhala_style = ParagraphStyle(
            name="Sinhala", fontName="FMSinhala", fontSize=24, alignment=1
        )
    else:
        sinhala_style = ParagraphStyle(name="SinhalaFallback", fontSize=24, alignment=1)

    raw_sinhala_text = "› ,xld ld<.=K úoHd fomd¾;fïka;=j"
    escaped_sinhala_text = (
        raw_sinhala_text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    elements.append(Paragraph(escaped_sinhala_text, sinhala_style))
    elements.append(Spacer(1, 15))
    elements.append(
        Paragraph(
            "DEPARTMENT OF METEOROLOGY, SRI LANKA",
            ParagraphStyle(
                name="EnTitle", fontName="Helvetica-Bold", fontSize=16, alignment=1
            ),
        )
    )
    elements.append(Spacer(1, 12))
    elements.append(
        Paragraph(
            "<b>METEOROLOGICAL CONDITIONS<br/>EN ROUTE<br/>and at<br/>AERODROMES</b>",
            ParagraphStyle(name="CenterNormal", alignment=1, fontSize=12, leading=14),
        )
    )
    elements.append(Spacer(1, 10))

    airplane_img_path = os.path.join(IMAGES_DIR, "airplane.png")
    if os.path.exists(airplane_img_path):
        try:
            img = RLImage(
                airplane_img_path, width=4 * inch, height=3 * inch, kind="proportional"
            )
            elements.append(img)
            elements.append(Spacer(1, 10))
        except Exception:
            pass

    flight_no = (
        req.flight_no
        if req.flight_no
        else (req.area.split("-")[0].strip() if "-" in req.area else "___")
    )
    flight_info = (
        f"<b>Flight No. : &nbsp;&nbsp;&nbsp; <u><i>{flight_no}</i></u> "
        f"&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; "
        f"Route: {req.departure.upper()} - <u><i>{req.destination.upper()}</i></u></b>"
    )
    elements.append(
        Paragraph(
            flight_info,
            ParagraphStyle(
                name="CenterLarge", alignment=1, fontSize=14, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 15))

    elements.append(
        Paragraph(
            "<b>Issued by main Meteorological Office at Bandaranaike International Airport, Katunayake.</b>",
            ParagraphStyle(
                name="CenterSmall", alignment=1, fontSize=9, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 5))
    issue_time = datetime.utcnow().strftime("%d %B %Y")

    elements.append(
        Paragraph(
            f"<b>Date: &nbsp;&nbsp; {issue_time}</b>",
            ParagraphStyle(
                name="DateLeft",
                alignment=0,
                fontSize=10,
                fontName="Helvetica-Bold",
                leftIndent=40,
            ),
        )
    )
    elements.append(Spacer(1, 20))

    elements.append(
        Paragraph(
            "<b>CGP</b>",
            ParagraphStyle(
                name="CenterBold14", alignment=1, fontSize=14, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 5))
    elements.append(
        Paragraph(
            "................................................................",
            ParagraphStyle(name="CenterDots", alignment=1, fontSize=10),
        )
    )
    elements.append(
        Paragraph(
            "<b>(Duty Meteorologist)</b>",
            ParagraphStyle(
                name="CenterDuty", alignment=1, fontSize=10, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 20))

    elements.append(
        Paragraph(
            "<b>TAKE OFF DATA AT</b>",
            ParagraphStyle(
                name="CenterTakeoff", alignment=1, fontSize=10, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 5))

    takeoff_fc = forecasts[0] if forecasts else None
    t_utc = (
        takeoff_fc.target_time.strftime("%H%M")
        if takeoff_fc and takeoff_fc.target_time
        else "-"
    )
    t_wind = "VRB05"
    if (
        takeoff_fc
        and takeoff_fc.wind_dir is not None
        and takeoff_fc.wind_speed_kts is not None
    ):
        t_wind = f"{int(takeoff_fc.wind_dir):03d}{int(takeoff_fc.wind_speed_kts):02d}"

    t_temp = (
        f"{int(takeoff_fc.dry_temp_c)}"
        if takeoff_fc and takeoff_fc.dry_temp_c is not None
        else "26"
    )
    t_qnh = (
        f"{int(takeoff_fc.qnh_hpa)}"
        if takeoff_fc and takeoff_fc.qnh_hpa is not None
        else "1009"
    )

    c_bold_9 = ParagraphStyle(name="c9", alignment=1, fontSize=9, fontName="Helvetica-Bold")
    c_plain = ParagraphStyle(name="cp", alignment=1)

    table_data = [
        [
            Paragraph("<b>TIME<br/>(UTC)</b>", c_bold_9),
            Paragraph("<b>SURFACE WIND<br/>(KTS)</b>", c_bold_9),
            Paragraph("<b>SURFACE TEMPERATURE<br/>(°C)</b>", c_bold_9),
            Paragraph("<b>QNH<br/>(hPa)</b>", c_bold_9),
        ],
        [
            Paragraph(f"<font name='Courier-Bold' size=10>{t_utc}</font>", c_plain),
            Paragraph(f"<font name='Courier-Bold' size=10>{t_wind}</font>", c_plain),
            Paragraph(f"<font name='Courier-Bold' size=10>{t_temp}</font>", c_plain),
            Paragraph(f"<font name='Courier-Bold' size=10>{t_qnh}</font>", c_plain),
        ],
        ["", "", "", ""],
    ]
    t = Table(table_data, colWidths=[1 * inch, 2.2 * inch, 2.5 * inch, 1 * inch])
    t.setStyle(
        TableStyle(
            [
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 1, colors.black),
                ("BOX", (0, 0), (-1, -1), 1, colors.black),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(t)
    elements.append(Spacer(1, 20))

    ha_wind, ha_temp = fetch_hire_ascent()
    elements.append(
        Paragraph(
            "<b>&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; HRI &nbsp; ASCENT &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; (FL 185)</b>",
            ParagraphStyle(
                name="LeftBold150",
                alignment=0,
                fontSize=10,
                fontName="Helvetica-Bold",
                leftIndent=150,
            ),
        )
    )
    elements.append(Spacer(1, 10))
    elements.append(
        Paragraph(
            f"<b>{ha_wind} &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; {ha_temp}</b>",
            ParagraphStyle(
                name="LeftBold100",
                alignment=0,
                fontSize=11,
                fontName="Helvetica-Bold",
                leftIndent=100,
            ),
        )
    )
    elements.append(
        Paragraph(
            "<b>WIND .............................. KT &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; TEMP .............................. °C</b>",
            ParagraphStyle(
                name="LeftBold50",
                alignment=0,
                fontSize=10,
                fontName="Helvetica-Bold",
                leftIndent=50,
            ),
        )
    )
    elements.append(PageBreak())

    # --- STATIC LEGEND TABLES (PAGES 2 & 3) ---
    for legend_name in ("legend_table1.png", "legend_table2.png"):
        legend_path = os.path.join(IMAGES_DIR, legend_name)
        if os.path.exists(legend_path):
            try:
                elements.append(
                    RLImage(
                        legend_path,
                        width=7.4 * inch,
                        height=10.5 * inch,
                        kind="proportional",
                    )
                )
                elements.append(PageBreak())
            except Exception as e:
                print(f"Error loading {legend_name}: {e}")

    # --- EXTENDED FORECAST & TAF ---
    airport_name_full = "Bandaranaike International Airport - Katunayake"
    office_name = "METEOROLOGICAL OFFICE - KATUNAYAKE"
    contact_tp = "+94 11 2252721"
    contact_fax = "+94 11 2252319"
    contact_email = "met.katunayake@gmail.com"

    if req.departure.upper() in ("MRIA", "VCRI"):
        airport_name_full = "Mahinda Rajapaksa International Airport - Mattala"
        office_name = "METEOROLOGICAL OFFICE - MATTALA"
        contact_tp = "+94 47 2031488/2031489"
        contact_fax = "+94 47 2031485"
        contact_email = "met.mattala@gmail.com"

    emblem_flowable = ""
    if os.path.exists(emblem_img_path):
        try:
            emblem_flowable = RLImage(
                emblem_img_path, width=0.8 * inch, height=0.8 * inch
            )
        except Exception:
            pass

    header_text = f"<b>DEPARTMENT OF METEOROLOGY – SRI LANKA</b><br/>{office_name}"
    contact_text = (
        f"<b>Tp:</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; {contact_tp}<br/>"
        f"<b>Fax:</b> &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; {contact_fax}<br/>"
        f"<b>E-mail:</b> &nbsp;&nbsp; {contact_email}"
    )

    header_table = Table(
        [
            [
                emblem_flowable,
                Paragraph(header_text, ParagraphStyle(name="H", fontSize=10, leading=14)),
                Paragraph(contact_text, ParagraphStyle(name="C", fontSize=8, leading=12)),
            ]
        ],
        colWidths=[1 * inch, 4 * inch, 2.5 * inch],
    )
    header_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LINEBELOW", (0, 0), (-1, -1), 1, colors.black),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(header_table)
    elements.append(Spacer(1, 10))

    flight_reg_text = (
        f"<b>FLIGHT REGISTRATION NO &nbsp;&nbsp;&nbsp; : &nbsp;&nbsp; {flight_no}</b><br/>"
        f"<b>DESTINATION &nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp;&nbsp; : &nbsp;&nbsp; {req.destination.upper()}</b>"
    )
    elements.append(
        Paragraph(
            flight_reg_text,
            ParagraphStyle(
                name="Mono10", fontName="Courier-Bold", fontSize=10, leading=14
            ),
        )
    )
    elements.append(Spacer(1, 15))

    elements.append(
        Paragraph(
            "<u><b>EXTENDED WEATHER FORECAST FOR TAKE-OFF</b></u>",
            ParagraphStyle(
                name="CH", alignment=1, fontSize=11, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(
        Paragraph(
            airport_name_full, ParagraphStyle(name="CN", alignment=1, fontSize=10)
        )
    )
    issue_time_str = datetime.utcnow().strftime("%H%M UTC %d %B %Y")
    elements.append(
        Paragraph(
            f"<b>Issued Time</b> - {issue_time_str}",
            ParagraphStyle(name="CN2", alignment=1, fontSize=10),
        )
    )
    elements.append(Spacer(1, 10))

    c9 = ParagraphStyle(name="cell9", alignment=1, fontSize=9)
    c10_mono = ParagraphStyle(name="cell10m", alignment=1, fontSize=10, fontName="Courier")
    c10_bold = ParagraphStyle(
        name="cell10b", alignment=1, fontSize=10, fontName="Helvetica-Bold"
    )

    ext_table_data = [
        [
            Paragraph("<b>Time<br/>(hour)</b>", c9),
            "",
            Paragraph("<b>Wind<br/>(deg/kt)</b>", c9),
            Paragraph("<b>Air Temp<br/>(deg C)</b>", c9),
            Paragraph("<b>QNH<br/>(hPa)</b>", c9),
            Paragraph("<b>Remarks</b>", c9),
        ],
        [
            Paragraph("SLST", c9),
            Paragraph("UTC", c9),
            "",
            "",
            "",
            "",
        ],
    ]

    for fc in forecasts:
        utc_time = fc.target_time.strftime("%H%M") if fc.target_time else "-"
        slst_time = (
            (fc.target_time + timedelta(hours=5, minutes=30)).strftime("%H%M")
            if fc.target_time
            else "-"
        )
        wind_str = "VRB05"
        if fc.wind_speed_kts is not None and fc.wind_dir is not None:
            wind_str = f"{int(fc.wind_dir):03d}{int(fc.wind_speed_kts):02d}"

        temp_str = f"{int(fc.dry_temp_c)}" if fc.dry_temp_c is not None else "-"
        qnh_str = f"{int(fc.qnh_hpa)}" if fc.qnh_hpa is not None else "-"
        remarks = fc.remarks if fc.remarks else (fc.clouds if fc.clouds else "-")

        ext_table_data.append(
            [
                Paragraph(slst_time, c10_mono),
                Paragraph(utc_time, c10_mono),
                Paragraph(f"<b>{wind_str}</b>", c10_bold),
                Paragraph(f"<b>{temp_str}</b>", c10_bold),
                Paragraph(f"<b>{qnh_str}</b>", c10_bold),
                Paragraph(f"<b>{remarks}</b>", c10_bold),
            ]
        )

    t3 = Table(
        ext_table_data,
        colWidths=[1 * inch, 1 * inch, 1.8 * inch, 1.2 * inch, 1 * inch, 1.5 * inch],
    )
    t3.setStyle(
        TableStyle(
            [
                ("SPAN", (0, 0), (1, 0)),
                ("SPAN", (2, 0), (2, 1)),
                ("SPAN", (3, 0), (3, 1)),
                ("SPAN", (4, 0), (4, 1)),
                ("SPAN", (5, 0), (5, 1)),
                ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("INNERGRID", (0, 0), (-1, -1), 1, colors.black),
                ("BOX", (0, 0), (-1, -1), 1, colors.black),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(t3)
    elements.append(Spacer(1, 10))
    elements.append(
        Paragraph(
            "<b>Note:</b> This forecast may be amended at any time. For clarification of meteorological issues, please contact Duty Meteorologist.",
            ParagraphStyle(name="SmallMono", fontSize=8, fontName="Courier"),
        )
    )
    elements.append(Spacer(1, 15))

    elements.append(
        Paragraph(
            "<u><b>TAF &amp; METAR BULLETIN</b></u>",
            ParagraphStyle(
                name="CH_TAF", alignment=1, fontSize=11, fontName="Helvetica-Bold"
            ),
        )
    )
    elements.append(Spacer(1, 5))

    taf_blocks = [b.strip() for b in re.split(r"(?=TAF )", taf_text) if b.strip()]
    half = (len(taf_blocks) + 1) // 2
    left_blocks = taf_blocks[:half]
    right_blocks = taf_blocks[half:]

    taf_style = ParagraphStyle(name="Taf", fontName="Courier", fontSize=8, leading=10)
    taf_rows = []
    for i in range(half):
        left_p = (
            Paragraph(left_blocks[i].replace("\n", "<br/>"), taf_style)
            if i < len(left_blocks)
            else Paragraph("", taf_style)
        )
        right_p = (
            Paragraph(right_blocks[i].replace("\n", "<br/>"), taf_style)
            if i < len(right_blocks)
            else Paragraph("", taf_style)
        )
        taf_rows.append([left_p, right_p])

    if not taf_rows:
        taf_rows.append([Paragraph("No TAF Data", taf_style), Paragraph("", taf_style)])

    taf_table = Table(taf_rows, colWidths=[3.75 * inch, 3.75 * inch])
    taf_table.setStyle(
        TableStyle(
            [
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("BOX", (0, 0), (0, -1), 1, colors.black),
                ("BOX", (1, 0), (1, -1), 1, colors.black),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 5),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ]
        )
    )
    elements.append(taf_table)
    elements.append(PageBreak())

    # --- MAPS SECTION ---
    dep_dt_val = datetime.fromisoformat(req.departure_time).replace(tzinfo=None)
    dep_time_str = dep_dt_val.strftime("%d-%b-%Y %H:%M Z")
    arr_time_str = arrival_time.strftime("%d-%b-%Y %H:%M Z")
    flight_schedule_str = f"Flight Schedule: {dep_time_str} TO {arr_time_str}"

    base_dt = get_noaa_model_base_time()
    forecast_hours = get_forecast_lead_times(dep_dt_val, duration_mins, base_dt)

    has_wind_temp = any("WIND" in m.upper() for m in req.maps)
    has_sigwx = any("SIGWX" in m.upper() for m in req.maps)

    if has_wind_temp:
        for fl in req.flight_levels:
            for fh in forecast_hours:
                chart_valid_dt = base_dt + timedelta(hours=int(fh))
                valid_win_start = chart_valid_dt - timedelta(hours=3)
                valid_win_end = chart_valid_dt + timedelta(hours=3)
                chart_valid_str = (
                    f"VALID: {chart_valid_dt.strftime('%d-%b %H:%M Z')} "
                    f"(Window: {valid_win_start.strftime('%H:%MZ')} - {valid_win_end.strftime('%H:%MZ')})"
                )

                stage_suffix = f" (T+{fh}H Forecast)"
                if len(forecast_hours) > 1:
                    if fh == forecast_hours[0]:
                        stage_suffix += " [Departure / En-route Stage]"
                    elif fh == forecast_hours[-1]:
                        stage_suffix += " [Descent / Arrival Stage]"
                    else:
                        stage_suffix += " [Mid En-route Stage]"

                elements.append(
                    Paragraph(
                        f"Flight Level: {fl} — Upper Wind &amp; Temperature{stage_suffix}",
                        styles["Heading3"],
                    )
                )
                elements.append(Spacer(1, 10))

                map_filepath = get_live_map("WIND", fl, req.area, fh)
                header_caption = f"Upper Wind &amp; Temp Chart{stage_suffix} - {fl} | {chart_valid_str} | {flight_schedule_str}"

                if map_filepath and os.path.exists(map_filepath):
                    temp_maps_to_delete.append(map_filepath)
                    try:
                        img = RLImage(
                            map_filepath,
                            width=7.2 * inch,
                            height=7 * inch,
                            kind="proportional",
                        )
                        box_data = [
                            [
                                Paragraph(
                                    f"<b>{header_caption}</b>",
                                    ParagraphStyle(
                                        name="MH", alignment=1, fontSize=8, leading=10
                                    ),
                                )
                            ],
                            [img],
                        ]
                    except Exception:
                        box_data = [
                            [
                                f"Upper Wind & Temp Chart{stage_suffix} - {fl}\n\n{chart_valid_str}\n\n[ ERROR LOADING MAP IMAGE ]"
                            ]
                        ]
                else:
                    box_data = [
                        [
                            f"Upper Wind & Temp Chart{stage_suffix} - {fl}\n\n{chart_valid_str}\n\n[ MAP FETCH TIMEOUT / NOT AVAILABLE ]"
                        ]
                    ]

                box_table = Table(box_data, colWidths=[7.2 * inch])
                box_table.setStyle(
                    TableStyle(
                        [
                            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                            ("BACKGROUND", (0, 0), (-1, -1), colors.whitesmoke),
                            ("GRID", (0, 0), (-1, -1), 1, colors.grey),
                        ]
                    )
                )
                elements.append(box_table)
                elements.append(PageBreak())

    if has_sigwx:
        sigwx_valid_dt = base_dt + timedelta(hours=24)
        sigwx_valid_str = (
            f"T+24H Forecast Valid: {sigwx_valid_dt.strftime('%d-%b-%Y %H:%M Z')}"
        )
        area_name = req.area.upper() if req.area else "AREA D"

        elements.append(
            Paragraph(
                f"Significant Weather (High-Level SIGWX: FL250 – FL630) — {area_name}",
                styles["Heading3"],
            )
        )
        elements.append(Spacer(1, 10))

        map_filepath = get_live_map("SIGWX", "340", req.area, "24")
        sigwx_caption = f"ICAO {area_name} SIGWX Chart (High-Level: FL250–FL630) | {sigwx_valid_str} | {flight_schedule_str}"

        if map_filepath and os.path.exists(map_filepath):
            temp_maps_to_delete.append(map_filepath)
            try:
                img = RLImage(
                    map_filepath,
                    width=7.2 * inch,
                    height=7 * inch,
                    kind="proportional",
                )
                box_data = [
                    [
                        Paragraph(
                            f"<b>{sigwx_caption}</b>",
                            ParagraphStyle(
                                name="SH", alignment=1, fontSize=8, leading=10
                            ),
                        )
                    ],
                    [img],
                ]
            except Exception:
                box_data = [
                    [
                        f"ICAO {area_name} SIGWX Chart\n\n{sigwx_valid_str}\n\n[ ERROR LOADING MAP IMAGE ]"
                    ]
                ]
        else:
            box_data = [
                [
                    f"ICAO {area_name} SIGWX Chart\n\n{sigwx_valid_str}\n\n[ MAP FETCH TIMEOUT / NOT AVAILABLE ]"
                ]
            ]

        box_table = Table(box_data, colWidths=[7.2 * inch])
        box_table.setStyle(
            TableStyle(
                [
                    ("ALIGN", (0, 0), (-1, -1), "CENTER"),
                    ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                    ("BACKGROUND", (0, 0), (-1, -1), colors.whitesmoke),
                    ("GRID", (0, 0), (-1, -1), 1, colors.grey),
                ]
            )
        )
        elements.append(box_table)
        elements.append(PageBreak())

    # --- CLOSING PAGES ---
    before_last_path = os.path.join(IMAGES_DIR, "befor last page.png")
    if os.path.exists(before_last_path):
        try:
            elements.append(
                RLImage(
                    before_last_path,
                    width=7.4 * inch,
                    height=10.5 * inch,
                    kind="proportional",
                )
            )
            elements.append(PageBreak())
        except Exception as e:
            print(f"Error loading before last page: {e}")

    last_page_path = os.path.join(IMAGES_DIR, "lastpage.png")
    if os.path.exists(last_page_path):
        try:
            elements.append(
                RLImage(
                    last_page_path,
                    width=7.4 * inch,
                    height=10.5 * inch,
                    kind="proportional",
                )
            )
        except Exception as e:
            print(f"Error loading last page: {e}")

    doc.build(elements, onFirstPage=draw_page_border)

    for tm in temp_maps_to_delete:
        try:
            if os.path.exists(tm):
                os.remove(tm)
        except Exception:
            pass


@router.post("/flight-plan")
def create_flight_plan(
    req: FlightPlanRequest,
    request: Request,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    try:
        dep_dt = datetime.fromisoformat(req.departure_time).replace(tzinfo=None)
        end_dt = dep_dt + timedelta(hours=3)

        forecasts = (
            db.query(VerifiedForecast)
            .filter(
                VerifiedForecast.target_time >= dep_dt - timedelta(minutes=30),
                VerifiedForecast.target_time <= end_dt,
            )
            .order_by(VerifiedForecast.target_time.asc())
            .limit(3)
            .all()
        )

        if not forecasts:
            fallback = (
                db.query(VerifiedForecast)
                .filter(
                    VerifiedForecast.target_time >= dep_dt - timedelta(hours=6),
                    VerifiedForecast.target_time <= dep_dt + timedelta(hours=6),
                )
                .order_by(VerifiedForecast.target_time.asc())
                .limit(3)
                .all()
            )

            if fallback:
                forecasts = fallback
            else:
                latest_forecast = (
                    db.query(VerifiedForecast)
                    .order_by(VerifiedForecast.target_time.desc())
                    .first()
                )
                if latest_forecast:
                    latest_str = latest_forecast.target_time.strftime("%Y-%m-%d %H:%M Z")
                    raise HTTPException(
                        status_code=400,
                        detail=(
                            f"No valid meteorological forecast available for the requested departure time ({dep_dt.strftime('%Y-%m-%d %H:%M Z')}). "
                            f"The latest verified forecast in the system is for {latest_str}, which is outside the acceptable validity window (±6 hours)."
                        ),
                    )
                raise HTTPException(
                    status_code=400,
                    detail="No verified meteorological forecast data available in the system. A Duty Meteorologist must publish a verified forecast first.",
                )

        dest_upper = req.destination.upper()
        flight_record = (
            db.query(FlightTimeAndFlights)
            .filter(FlightTimeAndFlights.destination == dest_upper)
            .first()
        )
        duration_mins = (
            flight_record.time_period_mins
            if flight_record and flight_record.time_period_mins
            else 240
        )
        arrival_dt = dep_dt + timedelta(minutes=duration_mins)

        matching_route = (
            db.query(RouteAlternatives)
            .filter(RouteAlternatives.airports.ilike(f"%{dest_upper}%"))
            .first()
        )
        if matching_route and matching_route.airports:
            airports_list = [
                code.strip().upper()
                for code in re.split(r"[\s,]+", matching_route.airports)
                if code.strip()
            ]
        else:
            airports_list = [req.departure.upper(), dest_upper]

        taf_text = fetch_tafs(airports_list)

        doc_id = str(uuid.uuid4())
        # Always bind briefing documents to the authenticated user (prevents IDOR spoofing)
        pilot_ref = current_user.username
        safe_pilot_ref = "".join(
            [c for c in pilot_ref if c.isalnum() or c in ("-", "_")]
        )

        if not req.preview_only and req.preview_url:
            preview_filename = os.path.basename(
                req.preview_url.replace("\\", "/").split("?")[0]
            )
            if not _PREVIEW_FILENAME_RE.match(
                preview_filename
            ) or not preview_filename.startswith(f"preview_{safe_pilot_ref}_"):
                raise HTTPException(
                    status_code=400, detail="Invalid or unauthorized preview document reference."
                )
            docs_real = os.path.realpath(DOCS_DIR)
            old_filepath = os.path.realpath(os.path.join(DOCS_DIR, preview_filename))
            if not old_filepath.startswith(docs_real + os.sep):
                raise HTTPException(status_code=400, detail="Invalid preview document path.")
            if os.path.exists(old_filepath):
                filename = preview_filename.replace("preview_", "briefing_", 1)
                filepath = os.path.realpath(os.path.join(DOCS_DIR, filename))
                if not filepath.startswith(docs_real + os.sep):
                    raise HTTPException(status_code=400, detail="Invalid output document path.")
                os.replace(old_filepath, filepath)
            else:
                raise HTTPException(
                    status_code=404, detail="Preview document not found or expired."
                )
        else:
            if not req.preview_only and os.path.exists(DOCS_DIR):
                for f in os.listdir(DOCS_DIR):
                    if f.startswith(f"preview_{safe_pilot_ref}_") and f.endswith(".pdf"):
                        try:
                            os.remove(os.path.join(DOCS_DIR, f))
                        except Exception:
                            pass

            prefix = "preview" if req.preview_only else "briefing"
            filename = f"{prefix}_{safe_pilot_ref}_{req.departure.upper()}_{req.destination.upper()}_{doc_id}.pdf"
            filepath = os.path.join(DOCS_DIR, filename)
            generate_briefing_pdf(
                filepath, req, duration_mins, arrival_dt, forecasts, taf_text
            )

        db.add(
            SystemLogs(
                level="SUCCESS",
                component=f"Pilot_{req.departure.upper()}_{req.destination.upper()}",
                message=(
                    "Flight Briefing Preview Generated"
                    if req.preview_only
                    else "Official Flight Briefing Document Generated"
                ),
                details=json.dumps(
                    {
                        "departure": req.departure.upper(),
                        "destination": req.destination.upper(),
                        "flight_no": req.flight_no,
                        "document_url": f"/documents/{filename}",
                    }
                ),
            )
        )
        db.commit()

        if not req.preview_only:
            try:
                new_plan = PilotFlightPlan(
                    pilot_reference=pilot_ref,
                    flight_no=req.flight_no,
                    departure=req.departure.upper(),
                    destination=req.destination.upper(),
                    departure_time=dep_dt,
                    duration_mins=duration_mins,
                )
                db.add(new_plan)
                db.commit()
            except Exception as e:
                print(f"Error saving to PilotFlightPlan history: {e}")
                db.rollback()

        base_url = str(request.base_url).rstrip("/")
        document_url = f"{base_url}/documents/{filename}"

        # Upload confirmed official briefing PDF to Supabase Storage if configured
        if not req.preview_only:
            cloud_url = _upload_pdf_to_supabase_storage(filepath, filename)
            if cloud_url:
                document_url = cloud_url

        return {
            "message": "Flight plan successfully generated",
            "document_url": document_url,
        }
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/last-flight-plan")
def get_last_flight_plan(
    pilot_reference: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    plan = (
        db.query(PilotFlightPlan)
        .filter(PilotFlightPlan.pilot_reference == current_user.username)
        .order_by(PilotFlightPlan.created_at.desc())
        .first()
    )
    return plan if plan else {}


@router.get("/flight-plans")
def get_flight_plans(
    pilot_reference: Optional[str] = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return (
        db.query(PilotFlightPlan)
        .filter(PilotFlightPlan.pilot_reference == current_user.username)
        .order_by(PilotFlightPlan.created_at.desc())
        .limit(50)
        .all()
    )


def _slst_hm_to_utc_hm(hm: str) -> str:
    """Convert Sri Lanka Standard Time (UTC+05:30) HH:MM to UTC HH:MM."""
    if not hm or ":" not in hm:
        return hm
    try:
        parts = hm.strip().split(":")
        total_mins = (int(parts[0]) * 60 + int(parts[1]) - 330) % 1440
        return f"{total_mins // 60:02d}:{total_mins % 60:02d}"
    except Exception:
        return hm


def _utc_hm_to_slst_hm(hm: str) -> str:
    """Convert UTC HH:MM to Sri Lanka Standard Time (UTC+05:30) HH:MM."""
    if not hm or ":" not in hm:
        return hm
    try:
        parts = hm.strip().split(":")
        total_mins = (int(parts[0]) * 60 + int(parts[1]) + 330) % 1440
        return f"{total_mins // 60:02d}:{total_mins % 60:02d}"
    except Exception:
        return hm


@router.get("/next-flight")
def get_next_flight(db: Session = Depends(get_db)):
    now_utc = datetime.utcnow()
    current_utc_hm = now_utc.strftime("%H:%M")

    flights = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.departure_time_local != None)
        .all()
    )

    valid_with_utc = []
    for f in flights:
        if f.departure_time_local and ":" in f.departure_time_local:
            utc_hm = _slst_hm_to_utc_hm(f.departure_time_local)
            valid_with_utc.append((utc_hm, f))

    if not valid_with_utc:
        return {}

    upcoming = [(u, f) for (u, f) in valid_with_utc if u >= current_utc_hm]
    if upcoming:
        upcoming.sort(key=lambda x: x[0])
        next_utc_hm, next_flight = upcoming[0]
        dep_date_utc = now_utc.strftime("%Y-%m-%d")
    else:
        valid_with_utc.sort(key=lambda x: x[0])
        next_utc_hm, next_flight = valid_with_utc[0]
        dep_date_utc = (now_utc + timedelta(days=1)).strftime("%Y-%m-%d")

    return {
        "flight_no": next_flight.flight,
        "destination": next_flight.destination,
        "departure_date_utc": dep_date_utc,
        "departure_time_utc": next_utc_hm,
        "departure_time_local": next_flight.departure_time_local,
        "duration_mins": next_flight.time_period_mins,
    }


@router.get("/flight-info")
def get_flight_info_by_dest(destination: str, db: Session = Depends(get_db)):
    if not destination or len(destination) < 3:
        return {}

    dest_upper = destination.upper()
    flight = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.destination == dest_upper)
        .first()
    )
    if flight:
        return {
            "flight_no": flight.flight,
            "departure_time_utc": _slst_hm_to_utc_hm(flight.departure_time_local or ""),
            "departure_time_local": flight.departure_time_local,
            "duration_mins": flight.time_period_mins,
        }
    return {}


@router.get("/flight-info-by-time")
def get_flight_info_by_time(
    time_utc: Optional[str] = None,
    time_local: Optional[str] = None,
    db: Session = Depends(get_db),
):
    lookup_local = _utc_hm_to_slst_hm(time_utc) if time_utc else time_local
    if not lookup_local:
        return {}

    flight = (
        db.query(FlightTimeAndFlights)
        .filter(FlightTimeAndFlights.departure_time_local == lookup_local)
        .first()
    )
    if flight:
        return {
            "flight_no": flight.flight,
            "destination": flight.destination,
            "departure_time_utc": _slst_hm_to_utc_hm(flight.departure_time_local or ""),
            "departure_time_local": flight.departure_time_local,
            "duration_mins": flight.time_period_mins,
        }
    return {}


@router.get("/my-documents")
def get_my_documents(
    request: Request,
    pilot_reference: Optional[str] = None,
    current_user: User = Depends(get_current_user),
):
    effective_ref = current_user.username
    safe_pilot_ref = "".join(
        [c for c in effective_ref if c.isalnum() or c in ("-", "_")]
    )
    prefix = f"briefing_{safe_pilot_ref}_"
    base_url = str(request.base_url).rstrip("/")

    docs_by_ref = {}
    if os.path.exists(DOCS_DIR):
        for f in os.listdir(DOCS_DIR):
            if f.startswith(prefix) and f.endswith(".pdf"):
                filepath = os.path.join(DOCS_DIR, f)
                created_time = datetime.utcfromtimestamp(os.path.getctime(filepath))
                parts = f.replace(".pdf", "").split("_")

                departure = parts[2] if len(parts) >= 5 else "Unknown"
                destination = parts[3] if len(parts) >= 5 else "Unknown"

                is_expired = datetime.utcnow() > (created_time + timedelta(hours=12))
                status_val = "Expired" if is_expired else "Valid"
                ref = f.replace(".pdf", "")

                docs_by_ref[ref] = {
                    "reference": ref,
                    "route": f"{departure} → {destination}",
                    "forecastDate": created_time.strftime("%d %b %Y %H:%M UTC"),
                    "status": status_val,
                    "url": f"{base_url}/documents/{f}",
                    "_sort_ts": created_time.timestamp(),
                }

    # Merge cloud-persisted PDFs from Supabase Storage (if configured)
    for item in _list_pilot_pdfs_from_supabase_storage(prefix):
        f = item["name"]
        ref = f.replace(".pdf", "")
        parts = ref.split("_")
        departure = parts[2] if len(parts) >= 5 else "Unknown"
        destination = parts[3] if len(parts) >= 5 else "Unknown"
        try:
            created_time = datetime.fromisoformat(
                str(item.get("created_at") or "").replace("Z", "+00:00")
            ).replace(tzinfo=None)
        except Exception:
            created_time = datetime.utcnow()

        is_expired = datetime.utcnow() > (created_time + timedelta(hours=12))
        docs_by_ref[ref] = {
            "reference": ref,
            "route": f"{departure} → {destination}",
            "forecastDate": created_time.strftime("%d %b %Y %H:%M"),
            "status": "Expired" if is_expired else "Valid",
            "url": item["url"],
            "_sort_ts": created_time.timestamp(),
        }

    docs = sorted(docs_by_ref.values(), key=lambda x: x["_sort_ts"], reverse=True)
    for d in docs:
        d.pop("_sort_ts", None)
    return docs
