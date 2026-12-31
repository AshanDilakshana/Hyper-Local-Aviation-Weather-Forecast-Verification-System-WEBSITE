import os
import sys
from contextlib import asynccontextmanager
from fastapi import FastAPI, Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware

if sys.platform == "win32":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass

# Ensure project root is on sys.path
PROJECT_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "../../"))
if PROJECT_ROOT not in sys.path:
    sys.path.insert(0, PROJECT_ROOT)

from backend.data.database import engine, Base, SessionLocal, DATABASE_BACKEND
from sqlalchemy import text
from backend.data import models  # noqa: F401 - register ORM models
from backend.data.models import User, RouteAlternatives, FlightTimeAndFlights
from backend.api.routers import (
    live_metrology,
    forecast_router,
    logs_router,
    pilot_router,
    auth_router,
    admin_router,
    dashboard_router,
    chat_router,
)
from backend.api.routers.auth_router import get_password_hash
from backend.scheduler import start_scheduler


def ensure_presence_columns():
    """
    Safely adds presence tracking columns (last_seen_utc, duty_status) to existing
    users tables in PostgreSQL (Supabase) or local SQLite without touching existing data.
    """
    try:
        with engine.begin() as conn:
            if DATABASE_BACKEND == "postgresql":
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN IF NOT EXISTS last_seen_utc TIMESTAMP")
                )
                conn.execute(
                    text(
                        "ALTER TABLE users ADD COLUMN IF NOT EXISTS duty_status VARCHAR DEFAULT 'offline'"
                    )
                )
                conn.execute(
                    text(
                        "ALTER TABLE users ADD COLUMN IF NOT EXISTS approval_status VARCHAR DEFAULT 'approved'"
                    )
                )
                conn.execute(
                    text("ALTER TABLE users ADD COLUMN IF NOT EXISTS phone VARCHAR")
                )
            else:
                cols = {
                    row[1]
                    for row in conn.execute(text("PRAGMA table_info(users)")).fetchall()
                }
                if "last_seen_utc" not in cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN last_seen_utc DATETIME"))
                if "duty_status" not in cols:
                    conn.execute(
                        text("ALTER TABLE users ADD COLUMN duty_status VARCHAR DEFAULT 'offline'")
                    )
                if "approval_status" not in cols:
                    conn.execute(
                        text(
                            "ALTER TABLE users ADD COLUMN approval_status VARCHAR DEFAULT 'approved'"
                        )
                    )
                if "phone" not in cols:
                    conn.execute(text("ALTER TABLE users ADD COLUMN phone VARCHAR"))
    except Exception as exc:
        print(f"[WARN] Presence column migration skipped or failed: {exc}")


# Create all database tables if they do not exist, then ensure additive columns exist
Base.metadata.create_all(bind=engine)
ensure_presence_columns()


def seed_initial_operational_data():
    """
    Seeds default operational accounts, route alternatives, and sample flights ONLY
    when running on a freshly initialized database (e.g., standalone local SQLite handover).
    Does nothing if users/routes/flights already exist in Supabase or SQLite.
    """
    db = SessionLocal()
    try:
        if db.query(User).count() == 0:
            default_users = [
                User(
                    username="ADM-001",
                    hashed_password=get_password_hash("admin123"),
                    role="admin",
                    name="System Administrator",
                    email="admin@meteo.gov.lk",
                    organisation="Department of Meteorology, Sri Lanka",
                    station="VCBI · Bandaranaike Intl.",
                    is_active=True,
                ),
                User(
                    username="MET-04821",
                    hashed_password=get_password_hash("met12345"),
                    role="forecaster",
                    name="Duty Meteorologist",
                    email="duty.met@meteo.gov.lk",
                    organisation="Department of Meteorology, Sri Lanka",
                    station="VCBI · Bandaranaike Intl.",
                    is_active=True,
                ),
                User(
                    username="ATPL-SL-2291",
                    hashed_password=get_password_hash("pilot123"),
                    role="pilot",
                    name="Capt. N. Fernando",
                    email="crew@srilankan.com",
                    organisation="SriLankan Airlines",
                    station="VCBI · Bandaranaike Intl.",
                    is_active=True,
                ),
            ]
            db.add_all(default_users)
            db.commit()
            print("[OK] Seeded default operational accounts (ADM-001, MET-04821, ATPL-SL-2291).")

        if db.query(RouteAlternatives).count() == 0:
            default_routes = [
                RouteAlternatives(
                    region_name="South East Asia",
                    airports="WSSS, WMKK, VTBS, VDPP, VHHH",
                ),
                RouteAlternatives(
                    region_name="Middle East & Europe",
                    airports="OMDB, OMAA, OTHH, VABB, EGLL",
                ),
                RouteAlternatives(
                    region_name="South Asia & Indian Ocean",
                    airports="VCBI, VCRI, VRMM, VOMM, VOBL, VOCB",
                ),
            ]
            db.add_all(default_routes)
            db.commit()

        if db.query(FlightTimeAndFlights).count() == 0:
            default_flights = [
                FlightTimeAndFlights(
                    flight="UL306",
                    departure_time_local="07:40",
                    destination="WSSS",
                    time_period_mins=235,
                ),
                FlightTimeAndFlights(
                    flight="UL225",
                    departure_time_local="18:30",
                    destination="OMDB",
                    time_period_mins=270,
                ),
                FlightTimeAndFlights(
                    flight="UL101",
                    departure_time_local="07:20",
                    destination="VRMM",
                    time_period_mins=85,
                ),
                FlightTimeAndFlights(
                    flight="UL503",
                    departure_time_local="13:05",
                    destination="EGLL",
                    time_period_mins=665,
                ),
                FlightTimeAndFlights(
                    flight="UL604",
                    departure_time_local="00:25",
                    destination="YMML",
                    time_period_mins=580,
                ),
            ]
            db.add_all(default_flights)
            db.commit()
    except Exception as exc:
        db.rollback()
        print(f"[WARN] Bootstrap seeding skipped or failed: {exc}")
    finally:
        db.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    seed_initial_operational_data()
    scheduler = None
    if os.getenv("DISABLE_SCHEDULER", "false").lower() not in ("1", "true", "yes"):
        print("Starting operational automation scheduler...")
        scheduler = start_scheduler()
    yield
    if scheduler is not None:
        try:
            scheduler.shutdown(wait=False)
        except Exception:
            pass


app = FastAPI(
    title="Department of Meteorology, Sri Lanka — Aviation Weather Automation API",
    description=(
        "Operational aviation weather observation, deterministic physics calculation, "
        "forecaster verification, flight planning, and ICAO PDF briefing automation API "
        "for Bandaranaike International Airport (VCBI)."
    ),
    version="2.0.0",
    lifespan=lifespan,
)

# Mount static directory for generated official briefing PDFs
DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "data")
DOCS_DIR = os.path.join(DATA_DIR, "documents")
os.makedirs(DOCS_DIR, exist_ok=True)
app.mount("/documents", StaticFiles(directory=DOCS_DIR), name="documents")

# Built React PWA frontend directory (served automatically in production single-server mode)
FRONTEND_DIST_DIR = os.path.join(PROJECT_ROOT, "frontend", "dist")
FRONTEND_INDEX_HTML = os.path.join(FRONTEND_DIST_DIR, "index.html")

_cors_raw = os.getenv(
    "CORS_ORIGINS",
    "http://localhost:5173,http://127.0.0.1:5173,http://localhost:8000,http://127.0.0.1:8000",
).strip()
_cors_origins = [o.strip() for o in _cors_raw.split(",") if o.strip()]
_cors_wildcard = "*" in _cors_origins

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"] if _cors_wildcard else _cors_origins,
    allow_credentials=not _cors_wildcard,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def spa_navigation_middleware(request: Request, call_next):
    """
    When frontend/dist is built, serve the React PWA (index.html) for browser HTML page
    navigations (including refreshes on /admin/users, /pilot/flight-planning, etc.), while
    allowing API JSON calls (axios / curl), Swagger UI (/docs), PDFs (/documents), and static
    files (/assets, /icons, /manifest.webmanifest, /sw.js) to pass directly to FastAPI.
    """
    if request.method == "GET" and os.path.isfile(FRONTEND_INDEX_HTML):
        path = request.url.path
        accept = request.headers.get("accept", "")

        # 1. Serve direct static files inside frontend/dist (e.g., /manifest.webmanifest, /sw.js, /bia_logo.jpg, /icons/icon-192.png)
        if path != "/" and not path.startswith(("/documents/", "/docs", "/redoc", "/openapi.json", "/health")):
            rel_path = path.lstrip("/")
            candidate = os.path.normpath(os.path.join(FRONTEND_DIST_DIR, rel_path))
            if candidate.startswith(os.path.normpath(FRONTEND_DIST_DIR)) and os.path.isfile(candidate):
                return FileResponse(candidate)

        # 2. Browser page navigation / refresh requesting HTML -> return React SPA index.html
        reserved_html_paths = ("/docs", "/redoc", "/openapi.json", "/documents/", "/health")
        if "text/html" in accept and not path.startswith(reserved_html_paths):
            return FileResponse(FRONTEND_INDEX_HTML)

    return await call_next(request)


# Operational Routers (100% Non-AI)
app.include_router(live_metrology.router)
app.include_router(forecast_router.router)
app.include_router(logs_router.router)
app.include_router(pilot_router.router)
app.include_router(auth_router.router)
app.include_router(admin_router.router)
app.include_router(dashboard_router.router)
app.include_router(chat_router.router)

# Mount Vite assets folder if present
FRONTEND_ASSETS_DIR = os.path.join(FRONTEND_DIST_DIR, "assets")
if os.path.isdir(FRONTEND_ASSETS_DIR):
    app.mount("/assets", StaticFiles(directory=FRONTEND_ASSETS_DIR), name="frontend-assets")


def _api_status_payload():
    return {
        "system": "Department of Meteorology, Sri Lanka — Aviation Weather Automation System",
        "station": "VCBI (Bandaranaike International Airport, Katunayake)",
        "mode": "Operational Automation (Non-AI)",
        "database": DATABASE_BACKEND,
        "frontend_bundled": os.path.isfile(FRONTEND_INDEX_HTML),
        "docs": "/docs",
        "modules": [
            "Automated Live METAR Ingestion & Gap Recovery",
            "Deterministic Aviation Physics (Runway HW/CW, Density Altitude, RH)",
            "Duty Meteorologist Forecast Verification & CSV/Excel Bulk Publishing",
            "Pilot Flight Planning & Official ICAO PDF Briefing Generation",
            "Role-Based Access Control (Forecaster, Pilot, Admin)",
            "System Administration & Operational Audit Logs",
        ],
    }


@app.get("/")
def read_root():
    return _api_status_payload()


@app.get("/api/status")
def api_status():
    return _api_status_payload()


@app.get("/health")
def health_check():
    return {
        "status": "healthy",
        "database": DATABASE_BACKEND,
        "frontend_bundled": os.path.isfile(FRONTEND_INDEX_HTML),
    }


if __name__ == "__main__":
    import uvicorn

    port = int(os.getenv("PORT", "8000"))
    uvicorn.run(app, host="0.0.0.0", port=port)
