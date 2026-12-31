import os
import sys
import time
import shutil
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler

sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../")))
from backend.live_metar_fetcher import fetch_and_store_live_metar
from backend.data.database import SessionLocal, DATABASE_BACKEND, SQLITE_DB_PATH
from backend.data.models import SystemLogs


def smart_live_metar_fetch(sched):
    """
    Fetches live METAR data. If no new data is found, schedules a 5-minute retry.
    """
    try:
        records_added = fetch_and_store_live_metar(hours=2)

        if records_added == 0:
            print(
                f"[{datetime.now()}] No new METAR data found. Rescheduling fetch in 5 minutes..."
            )
            run_date = datetime.now() + timedelta(minutes=5)
            sched.add_job(
                smart_live_metar_fetch,
                "date",
                run_date=run_date,
                args=[sched],
                id="live_metar_retry_job",
                name="Live METAR Retry Fetcher (5m)",
                replace_existing=True,
            )
        else:
            print(
                f"[{datetime.now()}] Successfully fetched {records_added} new METAR record(s)."
            )
    except Exception as e:
        print(f"[{datetime.now()}] Error fetching live METAR: {e}")


def clean_old_system_logs():
    """
    Deletes SystemLogs older than 30 days.
    """
    db = SessionLocal()
    try:
        cutoff_date = datetime.utcnow() - timedelta(days=30)
        deleted_count = (
            db.query(SystemLogs).filter(SystemLogs.timestamp_utc < cutoff_date).delete()
        )
        db.commit()
        print(
            f"[{datetime.now()}] [OK] Deleted {deleted_count} system logs older than 30 days."
        )
    except Exception as e:
        print(f"[{datetime.now()}] [ERROR] Failed to clean old system logs: {e}")
        db.rollback()
    finally:
        db.close()


def clean_old_temp_maps():
    """
    Deletes temporary map images older than 1 day to save disk space.
    """
    try:
        from backend.api.routers.pilot_router import TEMP_MAP_DIR

        if not os.path.exists(TEMP_MAP_DIR):
            return

        cutoff_time = time.time() - (24 * 60 * 60)
        deleted_count = 0

        for filename in os.listdir(TEMP_MAP_DIR):
            if filename.startswith("."):
                continue
            file_path = os.path.join(TEMP_MAP_DIR, filename)
            if os.path.isfile(file_path) and os.path.getmtime(file_path) < cutoff_time:
                os.remove(file_path)
                deleted_count += 1

        print(
            f"[{datetime.now()}] [OK] Deleted {deleted_count} temp maps older than 1 day."
        )
    except Exception as e:
        print(f"[{datetime.now()}] [ERROR] Failed to clean old temp maps: {e}")


def backup_sqlite_database():
    """
    Creates a daily dated backup of the local SQLite database (when running in SQLite mode)
    and keeps the most recent 14 days of backups in backend/data/backups/.
    """
    if DATABASE_BACKEND != "sqlite" or not os.path.exists(SQLITE_DB_PATH):
        return
    try:
        backup_dir = os.path.join(os.path.dirname(SQLITE_DB_PATH), "backups")
        os.makedirs(backup_dir, exist_ok=True)
        stamp = datetime.utcnow().strftime("%Y-%m-%d")
        dest = os.path.join(backup_dir, f"aviation_system_{stamp}.db")
        shutil.copy2(SQLITE_DB_PATH, dest)

        cutoff = time.time() - (14 * 24 * 60 * 60)
        for fname in os.listdir(backup_dir):
            fpath = os.path.join(backup_dir, fname)
            if os.path.isfile(fpath) and os.path.getmtime(fpath) < cutoff:
                os.remove(fpath)
        print(f"[{datetime.now()}] [OK] Local SQLite database backed up to {dest}")
    except Exception as e:
        print(f"[{datetime.now()}] [ERROR] Failed to back up SQLite database: {e}")


def start_scheduler():
    """
    Initializes APScheduler for automated Meteorology Department operations:
    - Live METAR auto-fetching every 32 minutes (with 5-minute retry)
    - Daily 48-hour gap-fill METAR backup at 01:00 AM
    - Startup METAR sync 5 seconds after server launch
    - Daily cleanup of system logs (30-day retention) and temp weather maps (1-day retention)
    """
    scheduler = BackgroundScheduler(timezone="UTC")

    scheduler.add_job(
        smart_live_metar_fetch,
        "interval",
        minutes=32,
        args=[scheduler],
        id="live_metar_fetch_job",
        name="Live METAR Data Fetcher (32m)",
        replace_existing=True,
    )

    scheduler.add_job(
        lambda: fetch_and_store_live_metar(hours=48),
        "cron",
        hour=1,
        minute=0,
        id="live_metar_daily_backup",
        name="Live METAR Data Backup Fetcher (48h)",
        replace_existing=True,
    )

    scheduler.add_job(
        smart_live_metar_fetch,
        "date",
        run_date=datetime.now() + timedelta(seconds=5),
        args=[scheduler],
        id="initial_startup_fetch",
        name="Initial Startup METAR Fetch",
        replace_existing=True,
    )

    scheduler.add_job(
        clean_old_system_logs,
        "cron",
        hour=2,
        minute=0,
        id="daily_log_cleanup",
        name="Daily System Log Cleanup (30 Days)",
        replace_existing=True,
    )

    scheduler.add_job(
        clean_old_temp_maps,
        "cron",
        hour=3,
        minute=0,
        id="daily_temp_maps_cleanup",
        name="Daily Temp Maps Cleanup (1 Day)",
        replace_existing=True,
    )

    if DATABASE_BACKEND == "sqlite":
        scheduler.add_job(
            backup_sqlite_database,
            "cron",
            hour=2,
            minute=30,
            id="daily_sqlite_backup",
            name="Daily Local SQLite Backup (14-Day Retention)",
            replace_existing=True,
        )

    scheduler.start()
    print("[OK] Operational Automation Scheduler started.")
    print("[OK] Smart Live METAR Fetcher scheduled every 32 minutes (retries every 5m).")
    print("[OK] Daily 48h METAR Gap-Fill Backup scheduled at 01:00 AM.")
    print("[OK] Daily System Log Cleanup (30d) & Temp Maps Cleanup (1d) scheduled.")
    return scheduler


if __name__ == "__main__":
    sched = start_scheduler()
    try:
        while True:
            time.sleep(2)
    except (KeyboardInterrupt, SystemExit):
        sched.shutdown()
        print("Scheduler shut down.")
