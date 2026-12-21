"""Password hashing, JWT lifecycle, revocation, role hierarchy, and FastAPI guards."""

from __future__ import annotations

import base64
import hashlib
import hmac
import secrets
import uuid
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db, utc_now
from app.models.enums import UserRole
from app.models.governance import RevokedToken
from app.models.users import User

PBKDF2_SCHEME = "pbkdf2_sha256"
PBKDF2_ITERATIONS = 600_000
PBKDF2_SALT_BYTES = 16

TOKEN_USE_ACCESS = "access"
TOKEN_USE_SYNC = "sync"

ROLE_HIERARCHY: dict[UserRole, int] = {
    UserRole.AGENT: 1,
    UserRole.L2_MANAGER: 2,
    UserRole.L1_MANAGER: 3,
    UserRole.EXECUTIVE: 4,
}

_bearer_scheme = HTTPBearer(auto_error=False)


def hash_password(password: str, iterations: int = PBKDF2_ITERATIONS) -> str:
    """Hash a plaintext password using stdlib PBKDF2-SHA256 with a random salt."""
    salt = secrets.token_bytes(PBKDF2_SALT_BYTES)
    derived = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    salt_b64 = base64.b64encode(salt).decode("ascii")
    derived_b64 = base64.b64encode(derived).decode("ascii")
    return f"{PBKDF2_SCHEME}${iterations}${salt_b64}${derived_b64}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-SHA256 hash in constant time."""
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != PBKDF2_SCHEME:
        return False
    try:
        iterations = int(parts[1])
        salt = base64.b64decode(parts[2].encode("ascii"), validate=True)
        expected = base64.b64decode(parts[3].encode("ascii"), validate=True)
    except (ValueError, TypeError):
        return False
    if iterations <= 0 or not salt or not expected:
        return False
    candidate = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    *,
    user_id: int,
    role: UserRole,
    settings: Settings,
    jti: str | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token bounded by the configured idle timeout."""
    now = utc_now()
    delta = expires_delta if expires_delta is not None else timedelta(minutes=settings.effective_token_ttl_minutes)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role.value,
        "token_use": TOKEN_USE_ACCESS,
        "jti": jti or uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def create_sync_token(
    *,
    user_id: int,
    role: UserRole,
    settings: Settings,
    jti: str | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a narrowly scoped AGENT-only JWT accepted exclusively on POST /sync/batch."""
    if role != UserRole.AGENT:
        raise ValueError("Sync tokens may only be issued for AGENT accounts.")
    now = utc_now()
    delta = expires_delta if expires_delta is not None else timedelta(hours=settings.sync_token_hours)
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role.value,
        "token_use": TOKEN_USE_SYNC,
        "scope": "sync:batch",
        "jti": jti or uuid.uuid4().hex,
        "iat": int(now.timestamp()),
        "exp": int((now + delta).timestamp()),
    }
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str, settings: Settings, *, verify_exp: bool = True) -> dict[str, Any]:
    """Decode and validate signature, algorithm, expiration, and required JWT claims."""
    return jwt.decode(
        token,
        settings.secret_key,
        algorithms=[settings.jwt_algorithm],
        options={"require": ["sub", "role", "jti", "iat", "exp"], "verify_exp": verify_exp},
    )


def is_token_revoked(db: Session, jti: str) -> bool:
    """Return True if the JWT token ID has been revoked (e.g., via logout)."""
    return db.query(RevokedToken.id).filter(RevokedToken.jti == jti).first() is not None


def revoke_token(db: Session, *, jti: str, expires_at: datetime) -> None:
    """Persist a revoked JWT token ID idempotently."""
    if is_token_revoked(db, jti):
        return
    db.add(RevokedToken(jti=jti, expires_at=expires_at, revoked_at=utc_now()))
    db.flush()


def has_role_or_higher(user_role: UserRole, minimum_role: UserRole) -> bool:
    """Return True when user_role meets or exceeds minimum_role in the hierarchy."""
    return ROLE_HIERARCHY[user_role] >= ROLE_HIERARCHY[minimum_role]


def get_visible_user_ids(db: Session, current_user: User) -> set[int]:
    """Return user IDs visible to current_user via the manager_id hierarchy tree."""
    if current_user.role == UserRole.EXECUTIVE:
        return {row[0] for row in db.query(User.id).all()}
    if current_user.role == UserRole.AGENT:
        return {current_user.id}

    # Build adjacency map once, then BFS with visited guard against cycles.
    children_by_manager: dict[int | None, list[int]] = {}
    for uid, manager_id in db.query(User.id, User.manager_id).all():
        children_by_manager.setdefault(manager_id, []).append(uid)

    visible: set[int] = {current_user.id}
    queue: deque[int] = deque([current_user.id])
    while queue:
        manager_uid = queue.popleft()
        for child_uid in children_by_manager.get(manager_uid, ()):
            if child_uid not in visible:
                visible.add(child_uid)
                queue.append(child_uid)
    return visible


def apply_org_case_scope(query, user: User):
    """Apply optional branch/region scoping on Case queries when configured on a manager."""
    from app.models.cases import Case

    if user.role in (UserRole.L1_MANAGER, UserRole.L2_MANAGER):
        if getattr(user, "branch", None):
            query = query.filter(Case.branch == user.branch)
        if getattr(user, "region", None):
            query = query.filter(Case.region == user.region)
    return query


def is_case_in_org_scope(user: User, case: object) -> bool:
    """Return True when a case satisfies the user's configured branch/region scope."""
    if user.role not in (UserRole.L1_MANAGER, UserRole.L2_MANAGER):
        return True
    user_branch = getattr(user, "branch", None)
    user_region = getattr(user, "region", None)
    if user_branch and getattr(case, "branch", None) != user_branch:
        return False
    if user_region and getattr(case, "region", None) != user_region:
        return False
    return True


def _unauthorized(detail: str = "Invalid or expired authentication token.") -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detail,
        headers={"WWW-Authenticate": "Bearer"},
    )


def _decode_and_check_revocation(
    credentials: HTTPAuthorizationCredentials | None,
    db: Session,
    settings: Settings,
    *,
    allowed_uses: frozenset[str],
) -> dict[str, Any]:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise _unauthorized("Authentication credentials were not provided.")
    try:
        payload = decode_access_token(credentials.credentials, settings)
    except jwt.ExpiredSignatureError as exc:
        raise _unauthorized("Token has expired. Please log in again.") from exc
    except jwt.PyJWTError as exc:
        raise _unauthorized("Invalid authentication token.") from exc

    token_use = str(payload.get("token_use", "")).strip().lower()
    if token_use not in allowed_uses:
        if token_use == TOKEN_USE_SYNC:
            raise _unauthorized("Sync tokens are only valid for offline batch syncing.")
        raise _unauthorized("Invalid authentication token type.")

    jti = str(payload.get("jti", ""))
    if not jti or is_token_revoked(db, jti):
        raise _unauthorized("Token has been revoked. Please log in again.")
    return payload


def _resolve_active_user(payload: dict[str, Any], db: Session) -> User:
    try:
        user_id = int(payload["sub"])
    except (ValueError, TypeError) as exc:
        raise _unauthorized("Invalid token subject.") from exc

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise _unauthorized("User account is inactive or no longer exists.")

    now = utc_now()
    if user.locked_until is not None and user.locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account is temporarily locked due to repeated failed login attempts.",
        )
    return user


def get_current_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Extract, verify, and check revocation for a full Bearer access JWT (rejects sync tokens)."""
    return _decode_and_check_revocation(
        credentials,
        db,
        settings,
        allowed_uses=frozenset({TOKEN_USE_ACCESS}),
    )


def get_logout_token_payload(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Validate an access or sync Bearer JWT for logout revocation."""
    return _decode_and_check_revocation(
        credentials,
        db,
        settings,
        allowed_uses=frozenset({TOKEN_USE_ACCESS, TOKEN_USE_SYNC}),
    )


def get_sync_or_access_agent(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> User:
    """Allow an AGENT using either a normal access JWT or a scoped sync JWT on /sync/batch."""
    payload = _decode_and_check_revocation(
        credentials,
        db,
        settings,
        allowed_uses=frozenset({TOKEN_USE_ACCESS, TOKEN_USE_SYNC}),
    )
    user = _resolve_active_user(payload, db)
    if user.role != UserRole.AGENT:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Role '{user.role.value}' is not authorized for this resource.",
        )
    return user


def get_current_user(
    payload: dict[str, Any] = Depends(get_current_token_payload),
    db: Session = Depends(get_db),
) -> User:
    """Resolve the active, unlocked User represented by the validated access JWT payload."""
    return _resolve_active_user(payload, db)


def require_roles(*allowed_roles: UserRole) -> Callable[..., User]:
    """FastAPI dependency factory restricting an endpoint to the specified roles."""
    allowed_set = set(allowed_roles)

    def _role_guard(current_user: User = Depends(get_current_user)) -> User:
        if current_user.role not in allowed_set:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{current_user.role.value}' is not authorized for this resource.",
            )
        return current_user

    return _role_guard
