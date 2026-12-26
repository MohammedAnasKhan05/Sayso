"""Zero-dependency authentication service using stdlib scrypt and HMAC-SHA256 JWTs."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from typing import Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import get_db
from app.models import User

logger = logging.getLogger(__name__)

_bearer_scheme = HTTPBearer(auto_error=False)
_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

# Fallback signing secret only if AUTH_SECRET_KEY is not yet configured in environment.
# Tokens signed with this process-local key expire when the container restarts.
_ephemeral_secret: Optional[bytes] = None


class AuthError(Exception):
    """Base authentication error."""


class EmailAlreadyExistsError(AuthError):
    """Raised when registering an email that already exists."""


class InvalidCredentialsError(AuthError):
    """Raised on bad email/password login."""


class InvalidEmailError(AuthError):
    """Raised on malformed email addresses."""


def _get_signing_key() -> bytes:
    global _ephemeral_secret
    settings = get_settings()
    configured = (settings.auth_secret_key or "").strip()
    if configured:
        return configured.encode("utf-8")
    if _ephemeral_secret is None:
        logger.warning(
            "AUTH_SECRET_KEY is not set; using an ephemeral signing key. "
            "Set AUTH_SECRET_KEY in production so logins survive restarts."
        )
        _ephemeral_secret = secrets.token_bytes(32)
    return _ephemeral_secret


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def normalize_email(email: str) -> str:
    cleaned = (email or "").strip().lower()
    if not _EMAIL_RE.match(cleaned):
        raise InvalidEmailError("Please enter a valid email address.")
    return cleaned


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    n, r, p = 2**14, 8, 1
    derived = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=n, r=r, p=p, dklen=32)
    return f"scrypt${n}${r}${p}${_b64url_encode(salt)}${_b64url_encode(derived)}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        algo, n_s, r_s, p_s, salt_b64, hash_b64 = stored_hash.split("$")
        if algo != "scrypt":
            return False
        salt = _b64url_decode(salt_b64)
        expected = _b64url_decode(hash_b64)
        derived = hashlib.scrypt(
            password.encode("utf-8"),
            salt=salt,
            n=int(n_s),
            r=int(r_s),
            p=int(p_s),
            dklen=len(expected),
        )
        return hmac.compare_digest(derived, expected)
    except Exception:
        return False


def create_access_token(user_id: int) -> str:
    settings = get_settings()
    now = int(time.time())
    exp = now + int(settings.auth_token_expire_hours) * 3600
    header = _b64url_encode(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode("utf-8"))
    payload = _b64url_encode(
        json.dumps({"sub": str(user_id), "iat": now, "exp": exp}, separators=(",", ":")).encode("utf-8")
    )
    signing_input = f"{header}.{payload}".encode("ascii")
    sig = hmac.new(_get_signing_key(), signing_input, hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64url_encode(sig)}"


def decode_access_token(token: str) -> int:
    try:
        parts = token.split(".")
        if len(parts) != 3:
            raise ValueError("Malformed token")
        header_b64, payload_b64, sig_b64 = parts
        signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
        expected_sig = hmac.new(_get_signing_key(), signing_input, hashlib.sha256).digest()
        provided_sig = _b64url_decode(sig_b64)
        if not hmac.compare_digest(provided_sig, expected_sig):
            raise ValueError("Bad signature")
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        exp = int(payload.get("exp", 0))
        if exp < int(time.time()):
            raise ValueError("Token expired")
        return int(payload["sub"])
    except Exception as exc:
        raise InvalidCredentialsError("Invalid or expired session token.") from exc


def register_user(db: Session, *, name: str, email: str, password: str) -> User:
    clean_name = (name or "").strip()
    if not clean_name:
        raise AuthError("Name cannot be empty.")
    clean_email = normalize_email(email)
    if len(password or "") < 6:
        raise AuthError("Password must be at least 6 characters long.")

    existing = db.query(User).filter(User.email == clean_email).first()
    if existing is not None:
        raise EmailAlreadyExistsError("An account with this email already exists.")

    user = User(
        name=clean_name,
        email=clean_email,
        password_hash=hash_password(password),
    )
    try:
        db.add(user)
        db.commit()
        db.refresh(user)
        return user
    except IntegrityError as exc:
        db.rollback()
        raise EmailAlreadyExistsError("An account with this email already exists.") from exc


def authenticate_user(db: Session, *, email: str, password: str) -> User:
    try:
        clean_email = normalize_email(email)
    except InvalidEmailError as exc:
        raise InvalidCredentialsError("Invalid email or password.") from exc

    user = db.query(User).filter(User.email == clean_email).first()
    if user is None or not verify_password(password or "", user.password_hash):
        raise InvalidCredentialsError("Invalid email or password.")
    return user


def get_current_user(
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required. Please log in to continue.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        user_id = decode_access_token(credentials.credentials)
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Account not found. Please log in again.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    return user
