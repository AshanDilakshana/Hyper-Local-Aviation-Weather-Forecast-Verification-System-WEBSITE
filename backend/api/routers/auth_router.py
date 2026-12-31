import os
from datetime import datetime, timedelta
import bcrypt
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.data.database import get_db
from backend.data.models import User, SystemLogs
from backend.api.schemas import UserCreate, UserLogin, UserUpdate, UserResponse

_DEFAULT_SECRET = "met_dept_sri_lanka_aviation_secret_change_me"
SECRET_KEY = os.getenv("JWT_SECRET", "").strip() or _DEFAULT_SECRET
if SECRET_KEY == _DEFAULT_SECRET:
    print(
        "[SECURITY WARN] JWT_SECRET is not set in environment; using fallback development secret. "
        "Set a strong random JWT_SECRET in .env before production deployment!"
    )
ALGORITHM = "HS256"
ACCESS_TOKEN_EXPIRE_MINUTES = 60 * 24 * 7  # 7 days

router = APIRouter(
    prefix="/auth",
    tags=["Authentication"],
)

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="auth/login")


def get_password_hash(password: str) -> str:
    pw_bytes = password.encode("utf-8")[:72]
    salt = bcrypt.gensalt(rounds=12)
    return bcrypt.hashpw(pw_bytes, salt).decode("utf-8")


def verify_password(plain_password: str, hashed_password: str) -> bool:
    if not plain_password or not hashed_password:
        return False
    try:
        pw_bytes = plain_password.encode("utf-8")[:72]
        hash_bytes = hashed_password.encode("utf-8")
        return bcrypt.checkpw(pw_bytes, hash_bytes)
    except Exception:
        return False


def create_access_token(data: dict, expires_delta: timedelta | None = None) -> str:
    to_encode = data.copy()
    expire = datetime.utcnow() + (expires_delta or timedelta(minutes=15))
    to_encode.update({"exp": expire})
    return jwt.encode(to_encode, SECRET_KEY, algorithm=ALGORITHM)


def get_current_user(
    token: str = Depends(oauth2_scheme), db: Session = Depends(get_db)
) -> User:
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str | None = payload.get("sub")
        if username is None:
            raise credentials_exception
    except JWTError:
        raise credentials_exception

    user = (
        db.query(User)
        .filter(func.lower(User.username) == username.strip().lower())
        .first()
    )
    if user is None:
        raise credentials_exception
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Inactive user",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user


def require_roles(*allowed_roles: str):
    allowed = {r.strip().lower() for r in allowed_roles}

    def _checker(current_user: User = Depends(get_current_user)) -> User:
        if (current_user.role or "").strip().lower() not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Insufficient permissions for this operation.",
            )
        return current_user

    return _checker


@router.post("/register", response_model=UserResponse)
def register(user_in: UserCreate, db: Session = Depends(get_db)):
    clean_username = user_in.username.strip()
    existing = (
        db.query(User)
        .filter(func.lower(User.username) == clean_username.lower())
        .first()
    )
    if existing:
        raise HTTPException(
            status_code=400,
            detail="The user with this username already exists in the system.",
        )

    if user_in.role == "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin accounts cannot be created via public registration.",
        )

    if user_in.role not in ("forecaster", "pilot"):
        raise HTTPException(
            status_code=400,
            detail="Role must be either 'forecaster' or 'pilot'.",
        )

    if len(user_in.password) < 6:
        raise HTTPException(
            status_code=400,
            detail="Password must be at least 6 characters.",
        )

    user = User(
        username=clean_username,
        hashed_password=get_password_hash(user_in.password),
        role=user_in.role,
        name=user_in.name,
        email=user_in.email,
        organisation=user_in.organisation,
        station=user_in.station or "VCBI · Bandaranaike Intl.",
        is_active=False,
        approval_status="pending",
    )
    db.add(user)
    db.commit()
    db.refresh(user)

    db.add(
        SystemLogs(
            level="INFO",
            component="Auth_Register",
            message=f"New {user.role} access request pending admin approval: {user.username} ({user.name}).",
        )
    )
    db.commit()
    return user


@router.post("/login")
def login(login_data: UserLogin, db: Session = Depends(get_db)):
    clean_username = (login_data.username or "").strip()
    user = (
        db.query(User)
        .filter(func.lower(User.username) == clean_username.lower())
        .first()
    )
    if not user:
        raise HTTPException(status_code=400, detail="Incorrect username or password")

    if not verify_password(login_data.password, user.hashed_password):
        raise HTTPException(status_code=400, detail="Incorrect username or password")

    if (user.role or "").strip().lower() != (login_data.role or "").strip().lower():
        raise HTTPException(
            status_code=400, detail="User role does not match selected login role"
        )

    approval = (user.approval_status or "approved").strip().lower()
    if approval == "pending":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "code": "PENDING_APPROVAL",
                "message": "Your account is waiting for Administrator approval.",
                "user": {
                    "username": user.username,
                    "name": user.name,
                    "role": user.role,
                    "email": user.email,
                    "organisation": user.organisation,
                    "station": user.station,
                },
            },
        )

    if approval == "rejected":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Your access request was declined by the Administrator. Please contact the Department of Meteorology.",
        )

    if not user.is_active:
        raise HTTPException(status_code=400, detail="Account deactivated")

    user.last_seen_utc = datetime.utcnow()
    user.duty_status = "on_duty"
    db.commit()

    access_token = create_access_token(
        data={"sub": user.username, "role": user.role},
        expires_delta=timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES),
    )

    return {
        "access_token": access_token,
        "token_type": "bearer",
        "user": {
            "id": user.id,
            "username": user.username,
            "role": user.role,
            "name": user.name,
            "email": user.email,
            "phone": user.phone,
            "organisation": user.organisation,
            "station": user.station,
        },
    }


@router.get("/me", response_model=UserResponse)
def get_me(current_user: User = Depends(get_current_user)):
    return current_user


@router.put("/profile", response_model=UserResponse)
def update_profile(
    profile_data: UserUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if profile_data.name is not None:
        current_user.name = profile_data.name
    if profile_data.phone is not None:
        current_user.phone = profile_data.phone.strip()[:40]
    if profile_data.organisation is not None:
        current_user.organisation = profile_data.organisation
    if profile_data.station is not None:
        current_user.station = profile_data.station

    db.commit()
    db.refresh(current_user)
    return current_user


@router.post("/deactivate")
def deactivate_account(
    current_user: User = Depends(get_current_user), db: Session = Depends(get_db)
):
    current_user.is_active = False
    db.commit()
    return {"message": "Account deactivated successfully"}
