import os
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker, declarative_base
from dotenv import load_dotenv

# Project root directory
BASE_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
load_dotenv(os.path.join(BASE_DIR, ".env"))

# Local SQLite database path (standalone fallback for Meteorology Department handover)
SQLITE_DB_PATH = os.path.join(BASE_DIR, "backend", "data", "aviation_system.db")
os.makedirs(os.path.dirname(SQLITE_DB_PATH), exist_ok=True)
SQLITE_DATABASE_URL = f"sqlite:///{SQLITE_DB_PATH}"

SUPABASE_DATABASE_URL = os.getenv("SUPABASE_DATABASE_URL", "").strip()
USE_SQLITE = os.getenv("USE_SQLITE", "false").strip().lower() in ("1", "true", "yes")

DATABASE_BACKEND = "sqlite"
engine = None


def _create_sqlite_engine():
    return create_engine(
        SQLITE_DATABASE_URL,
        connect_args={"check_same_thread": False},
    )


if SUPABASE_DATABASE_URL and not USE_SQLITE:
    try:
        pg_engine = create_engine(
            SUPABASE_DATABASE_URL,
            pool_size=5,
            max_overflow=5,
            pool_timeout=10,
            pool_recycle=1800,
            pool_pre_ping=True,
            connect_args={"connect_timeout": 5},
        )
        # Verify live connectivity; fall back to local SQLite if offline
        with pg_engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        engine = pg_engine
        DATABASE_BACKEND = "postgresql"
        print("[OK] Database connected: PostgreSQL (Supabase)")
    except Exception as exc:
        print(
            f"[WARN] PostgreSQL unavailable ({exc}). Falling back to local SQLite: {SQLITE_DB_PATH}"
        )
        engine = _create_sqlite_engine()
        DATABASE_BACKEND = "sqlite"
else:
    engine = _create_sqlite_engine()
    DATABASE_BACKEND = "sqlite"
    print(f"[OK] Database connected: Local SQLite ({SQLITE_DB_PATH})")

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
