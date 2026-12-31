from pydantic import BaseModel, ConfigDict
from typing import Optional, List


class VerifiedForecastRequest(BaseModel):
    target_time: str
    created_at: Optional[str] = None
    dry_temp_c: Optional[float] = None
    dew_point_c: Optional[float] = None
    wind_speed_kts: Optional[float] = None
    wind_dir: Optional[float] = None
    rh_percent: Optional[float] = None
    clouds: Optional[str] = None
    visibility: Optional[float] = None
    qnh_hpa: Optional[float] = None
    headwind_kts: Optional[float] = None
    crosswind_kts: Optional[float] = None
    remarks: Optional[str] = None


class VerifiedForecastBulkRequest(BaseModel):
    forecasts: List[VerifiedForecastRequest]


class UserCreate(BaseModel):
    username: str
    password: str
    role: str
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    organisation: Optional[str] = None
    station: Optional[str] = None


class UserLogin(BaseModel):
    username: str
    password: str
    role: str


class UserUpdate(BaseModel):
    name: Optional[str] = None
    email: Optional[str] = None
    organisation: Optional[str] = None
    station: Optional[str] = None
    phone: Optional[str] = None


class Token(BaseModel):
    access_token: str
    token_type: str


class UserResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    username: str
    role: str
    name: str
    email: Optional[str] = None
    phone: Optional[str] = None
    organisation: Optional[str] = None
    station: Optional[str] = None
    is_active: bool = True
    approval_status: str = "approved"
