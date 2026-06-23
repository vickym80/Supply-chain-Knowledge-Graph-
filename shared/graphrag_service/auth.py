"""OAuth2/JWT authentication for the GraphRAG API.

Provides:
- JWT token creation and verification
- FastAPI dependency ``get_current_user`` for route protection
- ``/v1/auth/token`` endpoint for obtaining a bearer token (dev-mode only)
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer, OAuth2PasswordRequestForm
from pydantic import BaseModel

try:
    from jose import JWTError, jwt  # type: ignore[import]
    from passlib.context import CryptContext  # type: ignore[import]
    _AUTH_AVAILABLE = True
except ImportError:
    _AUTH_AVAILABLE = False

from config.settings import Settings, get_settings

oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/v1/auth/token", auto_error=False)

# Password hashing context
if _AUTH_AVAILABLE:
    # pbkdf2_sha256 avoids the passlib 1.7.x + bcrypt ≥4.x incompatibility
    # where detect_wrap_bug() passes a >72-byte constant that bcrypt now rejects.
    _pwd_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")


# ── Pydantic models ────────────────────────────────────────────────────────────

class TokenData(BaseModel):
    sub: str
    role: str = "ANALYST"
    exp: Optional[datetime] = None


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class UserInDB(BaseModel):
    username: str
    hashed_password: str
    role: str = "ANALYST"


# ── Dev-mode user store (replace with real DB in production) ───────────────────

def _get_fake_user_db(settings: Settings) -> dict[str, UserInDB]:
    """In production, fetch from a real user store. This is dev scaffolding."""
    if not _AUTH_AVAILABLE:
        return {}
    return {
        "analyst": UserInDB(
            username="analyst",
            hashed_password=_pwd_context.hash("analyst-pass"),
            role="ANALYST",
        ),
        "admin": UserInDB(
            username="admin",
            hashed_password=_pwd_context.hash("admin-pass"),
            role="ADMIN",
        ),
    }


# ── Token utilities ────────────────────────────────────────────────────────────

def create_access_token(data: dict, settings: Settings) -> str:
    if not _AUTH_AVAILABLE:
        raise RuntimeError("Install python-jose and passlib for JWT auth")
    to_encode = data.copy()
    expire = datetime.now(tz=timezone.utc) + timedelta(minutes=settings.access_token_expire_minutes)
    to_encode["exp"] = expire
    return jwt.encode(
        to_encode,
        settings.secret_key.get_secret_value(),
        algorithm=settings.algorithm,
    )


def decode_token(token: str, settings: Settings) -> TokenData:
    if not _AUTH_AVAILABLE:
        raise RuntimeError("Install python-jose for JWT auth")
    credentials_exception = HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Could not validate credentials",
        headers={"WWW-Authenticate": "Bearer"},
    )
    try:
        payload = jwt.decode(
            token,
            settings.secret_key.get_secret_value(),
            algorithms=[settings.algorithm],
        )
        sub: str = payload.get("sub", "")
        role: str = payload.get("role", "ANALYST")
        if not sub:
            raise credentials_exception
        return TokenData(sub=sub, role=role)
    except JWTError:
        raise credentials_exception


# ── FastAPI dependencies ───────────────────────────────────────────────────────

async def get_current_user(
    token: Optional[str] = Depends(oauth2_scheme),
    settings: Settings = Depends(get_settings),
) -> TokenData:
    """Validate the bearer token. Returns TokenData if valid."""
    if settings.environment == "development" and not token:
        # Allow unauthenticated access in development mode
        return TokenData(sub="dev-user", role="ADMIN")
    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return decode_token(token, settings)


# ── Login endpoint handler ─────────────────────────────────────────────────────

async def login_for_access_token(
    form_data: OAuth2PasswordRequestForm = Depends(),
    settings: Settings = Depends(get_settings),
) -> Token:
    if not _AUTH_AVAILABLE:
        raise HTTPException(status_code=501, detail="Auth libraries not installed")
    fake_db = _get_fake_user_db(settings)
    user = fake_db.get(form_data.username)
    if not user or not _pwd_context.verify(form_data.password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )
    token = create_access_token({"sub": user.username, "role": user.role}, settings)
    return Token(access_token=token)
