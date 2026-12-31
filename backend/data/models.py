from datetime import datetime
from sqlalchemy import Column, Integer, Float, String, DateTime, Boolean, ForeignKey
from backend.data.database import Base


class WeatherData(Base):
    __tablename__ = "weather_data"

    id = Column(Integer, primary_key=True, index=True)
    timestamp_utc = Column(DateTime, default=datetime.utcnow, index=True)

    year = Column(Integer)
    month = Column(Integer)
    date = Column(Integer)
    time_utc = Column(String)

    visibility = Column(Float, nullable=True)
    weather = Column(String, nullable=True)
    clouds = Column(String, nullable=True)

    wind_dir = Column(Float, nullable=True)
    wind_speed_kts = Column(Float, nullable=True)

    dry_temp_c = Column(Float, nullable=True)
    dew_point_c = Column(Float, nullable=True)
    rh_percent = Column(Float, nullable=True)
    qnh_hpa = Column(Float, nullable=True)


class SystemLogs(Base):
    __tablename__ = "system_logs"

    id = Column(Integer, primary_key=True, index=True)
    timestamp_utc = Column(DateTime, default=datetime.utcnow, index=True)
    level = Column(String, default="INFO")  # INFO, ERROR, WARNING, SUCCESS
    component = Column(String)
    message = Column(String)
    details = Column(String, nullable=True)


class VerifiedForecast(Base):
    __tablename__ = "Verified_Forcast"

    id = Column(Integer, primary_key=True, index=True)
    target_time = Column(DateTime, index=True)
    created_at = Column(DateTime, default=datetime.utcnow)

    dry_temp_c = Column(Float, nullable=True)
    dew_point_c = Column(Float, nullable=True)
    wind_speed_kts = Column(Float, nullable=True)
    wind_dir = Column(Float, nullable=True)
    rh_percent = Column(Float, nullable=True)
    clouds = Column(String, nullable=True)
    visibility = Column(Float, nullable=True)
    qnh_hpa = Column(Float, nullable=True)
    headwind_kts = Column(Float, nullable=True)
    crosswind_kts = Column(Float, nullable=True)
    remarks = Column(String, nullable=True)


class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)  # Met Officer ID / Licence / Admin ID
    hashed_password = Column(String)
    role = Column(String)  # 'forecaster', 'pilot', or 'admin'
    name = Column(String)
    email = Column(String, nullable=True)
    phone = Column(String, nullable=True)
    organisation = Column(String, nullable=True)
    station = Column(String, nullable=True)
    is_active = Column(Boolean, default=True)
    approval_status = Column(String, default="approved")  # 'pending', 'approved', 'rejected'
    last_seen_utc = Column(DateTime, nullable=True, index=True)
    duty_status = Column(String, default="offline")  # 'on_duty', 'away', 'offline'


class RouteAlternatives(Base):
    __tablename__ = "route_alternatives"

    id = Column(Integer, primary_key=True, index=True)
    region_name = Column(String, unique=True, index=True)
    airports = Column(String)  # Comma-separated list of ICAO codes


class FlightTimeAndFlights(Base):
    __tablename__ = "flight_time_and_flights"

    id = Column(Integer, primary_key=True, index=True)
    flight = Column(String, nullable=True)  # e.g. UL604
    departure_time_local = Column(String, nullable=True)  # e.g. 00:25
    destination = Column(String, index=True)  # e.g. MEL / WSSS
    time_period_mins = Column(Integer, nullable=True)  # e.g. 580


class PilotFlightPlan(Base):
    __tablename__ = "pilot_flight_plan"

    id = Column(Integer, primary_key=True, index=True)
    pilot_reference = Column(String, index=True)
    flight_no = Column(String)
    departure = Column(String)
    destination = Column(String)
    departure_time = Column(DateTime)
    duration_mins = Column(Integer)
    created_at = Column(DateTime, default=datetime.utcnow)


class ChatThread(Base):
    __tablename__ = "chat_threads"

    id = Column(Integer, primary_key=True, index=True)
    thread_type = Column(String, index=True)  # 'pilot_met' or 'met_admin'
    initiator_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    assigned_officer_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=True)
    flight_no = Column(String, nullable=True)
    status = Column(String, default="open")  # 'open' or 'resolved'
    created_at_utc = Column(DateTime, default=datetime.utcnow)
    updated_at_utc = Column(DateTime, default=datetime.utcnow, index=True)


class ChatMessage(Base):
    __tablename__ = "chat_messages"

    id = Column(Integer, primary_key=True, index=True)
    thread_id = Column(Integer, ForeignKey("chat_threads.id"), index=True, nullable=False)
    sender_id = Column(Integer, ForeignKey("users.id"), index=True, nullable=False)
    body = Column(String(1000), nullable=False)
    is_read = Column(Boolean, default=False)
    created_at_utc = Column(DateTime, default=datetime.utcnow, index=True)
