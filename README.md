# Department of Meteorology, Sri Lanka — Aviation Weather Automation & Forecast Verification System (VCBI)

An operational, **non-AI** full-stack automation platform built for handover to the **Department of Meteorology, Sri Lanka** at **Bandaranaike International Airport (VCBI), Katunayake**. It automates live METAR ingestion, deterministic aviation physics calculations, Duty Meteorologist forecast verification and bulk publishing, official ICAO-compliant flight briefing PDF generation, and system administration.

---

## Core Operational Modules (A–Z)

### 1. Automated Live Meteorology Engine (`backend/`)
- **Automated METAR Polling (`scheduler.py` & `live_metar_fetcher.py`)**:
  - Polls live VCBI METAR data every **32 minutes** (with automatic **5-minute retry** if a report is delayed).
  - Runs a daily **48-hour gap-fill backup** at `01:00 AM` to recover any observations missed during downtime.
  - Performs an automatic startup sync 5 seconds after server launch, plus on-demand manual sync from the dashboard.
  - Runs daily maintenance cleanups for system logs (30-day retention) and temporary weather fax images (1-day retention).
- **Deterministic Aviation Physics (`physics_utils.py`)**:
  - Runway **Headwind & Crosswind** trigonometric components for BIA **RWY 04 (040°)** and **RWY 22 (220°)**.
  - **Pressure Altitude (PA)**, **ISA Temperature**, **ISA Deviation**, **Density Altitude (DA)**, VCBI performance classification (`NORMAL` / `ELEVATED` / `HIGH`), and aviation performance impact guidance.
  - **Relative Humidity** (Magnus-Tetens formula), **Dewpoint Spread** (`T - Td`), fog risk indicator, and flight category (`VFR` / `MVFR` / `IFR`).

### 2. Meteorological Officer (Forecaster) Console
- **METAR Operations Dashboard (`/`)**: Live VCBI METAR card, flight category badge, manual METAR sync, 6h/12h historical METAR observations table, historical trend sparklines, and interactive synoptic weather map.
- **Forecast Verification & Publishing (`/forecasting`)**:
  - Live METAR observations + live deterministic Runway Wind Vector, Density Altitude modal, and Thermodynamic Spread cards.
  - **Prefill Form with Current METAR** helper + manual forecast entry & editing.
  - **CSV / Excel Bulk Forecast Upload** with interactive preview/edit modal before publishing.
  - Active Verified Forecast summary and historical Verified Forecast & METAR tables.
- **Aviation Forecast Maps Explorer (`/maps`)**: Live NOAA AWC WAFS Wind/Temperature aloft charts (`FL050`–`FL630`), High/Mid/Low-Level SIGWX charts, and GFA charts with zoom, copy link, and download controls.
- **Activity & Audit Logs (`/logs`)**: Searchable, filterable operational log trail.

### 3. Pilot / Flight Crew Portal
- **Pilot Dashboard (`/pilot`)**: Quick flight briefing workflow, latest flight plan summary, animated corridor diagram, upper-air wind map, and FlightRadar24 live tracking link.
- **Flight Planning & Official PDF Briefing Generator (`/pilot/flight-planning`)**:
  - Auto-populates scheduled flights (`UL` schedules), route regions, and estimated flight durations.
  - Compiles and previews the official multi-page **Department of Meteorology, Sri Lanka** PDF Briefing Package:
    - Official Cover Page with Sri Lanka National Emblem, Sinhala Header (`FM Ababld-Bold.TTF`), Flight Number, Route, Duty Meteorologist signature block, Verified Take-Off Data table, and Live FL185 / 500 hPa HRI Ascent data.
    - Official ICAO Legend Tables & Symbol Reference pages.
    - Extended Weather Forecast for Take-Off (Katunayake / Mattala) + 2-column Live ICAO TAF & METAR Bulletin for destination & route alternate aerodromes.
    - Live NOAA Upper Wind & Temperature charts per selected flight level & forecast lead time (`F06`–`F36`), plus High-Level SIGWX chart.
- **Weather Briefing Review (`/pilot/briefing`)**, **Forecast Maps (`/pilot/maps`)**, **My Documents (`/pilot/documents`)**, and **Recent Flight Plans (`/pilot/recent-plans`)**.

### 4. System Administrator Portal
- **Admin Dashboard (`/admin`)**: Real-time counts of users, active/inactive accounts, flight schedules, route regions, and recent system activity.
- **User Management (`/admin/users`)**: Search, edit user details/roles, activate/deactivate accounts, and reset passwords.
- **Flight Schedules (`/admin/flights`)**: Add, edit, delete, and bulk upload flight schedules via CSV/Excel.
- **Route Alternatives (`/admin/routes`)**: Manage regional alternate ICAO airport groups used in TAF bulletins.
- **System Logs (`/admin/logs`)**: Full system audit trail with level filters and search.

---

## Database Architecture (PostgreSQL + Automatic SQLite Fallback)
- If `SUPABASE_DATABASE_URL` is configured in `.env` and reachable, the backend connects to **PostgreSQL (Supabase)**.
- If running offline, or if `USE_SQLITE=true` is set in `.env`, the backend automatically falls back to a standalone local SQLite database at `backend/data/aviation_system.db` with zero configuration required.
- On a freshly initialized empty database, the backend automatically seeds default operational accounts so the system can be tested immediately:
  - **Admin**: `ADM-001` / `admin123`
  - **Forecaster**: `MET-04821` / `met12345`
  - **Pilot**: `ATPL-SL-2291` / `pilot123`
  *(Change default passwords via Admin Portal -> User Management before production deployment.)*

---

## Cloud Deployment & Installable Desktop App (PWA)

This system is designed for **Cloud + Supabase** deployment so both **Department of Meteorology Officers** and **Pilots (from their own laptops, iPads, or phones)** share a single live central backend and database.

### 1. Cloud Deployment (Single-Server Docker / Render / Railway / VPS)
FastAPI automatically serves both the **REST API** and the compiled **React Web + PWA Desktop App** (`frontend/dist`) on one HTTPS origin — zero CORS headaches and zero separate frontend hosting required.
- **Render Blueprint:** Connect this GitHub repository to Render using [`render.yaml`](render.yaml) and add your `SUPABASE_DATABASE_URL`, `SUPABASE_URL`, and `SUPABASE_KEY`.
- **Docker / VPS / Lanka Government Cloud (LGC):**
  ```bash
  docker build -t met-aviation-system .
  docker run -d -p 8000:8000 --env-file .env --name met-aviation met-aviation-system
  ```
- **Persistent Briefing PDFs (Supabase Storage):**
  1. In Supabase Dashboard → **Storage**, create a public bucket named `briefing-documents` (or match `SUPABASE_STORAGE_BUCKET` in `.env`).
  2. Confirmed official Pilot Briefing PDFs are automatically uploaded to Supabase Storage and merged in `My Documents`, so PDFs survive cloud container restarts.

### 2. Installing as a Desktop Application (Department PCs & Pilot Devices)
Once deployed on HTTPS (or running locally via `start-production.bat`):
- **Windows Department PCs (Chrome / Microsoft Edge):**
  1. Open the system URL in Chrome or Edge.
  2. Click the **"Install App"** button in the top bar (or the install icon in the browser address bar).
  3. A native Desktop shortcut & Start Menu app (`MET Aviation`) is created and opens in its own standalone window — auto-updating whenever the cloud server updates.
- **Pilots (Own Windows/Mac Laptop or iPad EFB):**
  - Access directly in the browser from anywhere, or tap **Share → Add to Home Screen** on iPad/iOS for a standalone EFB app icon.

---

## Quick Start (Local Windows Production & Development)

### Prerequisites
- **Python 3.10+**
- **Node.js 18+** (only required for building the frontend)

### Single-Server Production Mode (Recommended Local/Office Test)
Double-click **`start-production.bat`** to run FastAPI serving both the API and the built Web/Desktop PWA on a single port:
- **Web & Desktop PWA Console**: `http://localhost:8000`
- **Interactive API Swagger Docs**: `http://localhost:8000/docs`

### Development Mode (Hot-Reload)
Double-click **`start-all.bat`** (or run `start-backend.bat` and `start-frontend.bat` separately):
- **Backend API & Swagger Docs**: `http://localhost:8000/docs`
- **Vite Dev Console**: `http://localhost:5173`

### Manual Startup
```powershell
# 1. Configure environment (copy .env.example to .env if needed)
copy .env.example .env

# 2. Backend Setup & Run
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python -m uvicorn backend.api.main:app --host 0.0.0.0 --port 8000 --reload

# 3. Frontend Setup & Run (in a second terminal)
cd frontend
npm install
npm run dev
```

### Production Build (Frontend)
```powershell
cd frontend
npm run build
```

---

## Project Structure
```text
├── backend/
│   ├── api/
│   │   ├── main.py                  # FastAPI entrypoint (non-AI)
│   │   ├── physics_utils.py         # Deterministic aviation physics formulas
│   │   ├── schemas.py               # Pydantic request/response schemas
│   │   └── routers/
│   │       ├── auth_router.py       # JWT Authentication & role access
│   │       ├── live_metrology.py    # Live METAR & aviation physics endpoints
│   │       ├── forecast_router.py   # Forecaster verification & CSV/Excel bulk upload
│   │       ├── pilot_router.py      # Flight planning & official PDF briefing generator
│   │       ├── admin_router.py      # Users, flight schedules, route alternatives, stats
│   │       ├── dashboard_router.py  # Observations & forecast verification history
│   │       └── logs_router.py       # Role-filtered operational logs
│   ├── assets/
│   │   ├── fonts/                   # Sinhala PDF fonts (FM Ababld-Bold, NotoSansSinhala)
│   │   └── images/                  # Official emblem, aircraft, legend & closing pages
│   ├── data/
│   │   ├── database.py              # PostgreSQL + automatic SQLite fallback
│   │   └── models.py                # SQLAlchemy ORM models
│   ├── live_metar_fetcher.py        # Live NOAA METAR ingestion & gap detection
│   └── scheduler.py                 # Automated polling & maintenance scheduler
├── frontend/
│   ├── public/                      # Station & aviation UI imagery
│   └── src/
│       ├── config/api.ts            # Configurable backend API URL
│       ├── contexts/                # Auth & Day/Night Theme contexts
│       ├── components/              # Auth, Dashboard, Forecast, Layout, Pilot & UI components
│       └── pages/                   # Forecaster, Pilot & Admin pages
├── requirements.txt                 # Clean non-AI Python dependencies
├── .env.example                     # Environment configuration template
├── start-backend.bat                # Windows backend launcher
├── start-frontend.bat               # Windows frontend launcher
└── start-all.bat                    # Windows one-click full-stack launcher
```
