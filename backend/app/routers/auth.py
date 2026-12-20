"""Authentication, token refresh/revocation, profile, and RBAC test routes."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db, utc_now
from app.core.rate_limit import enforce_rate_limit, extract_client_ip
from app.core.security import (
    TOKEN_USE_SYNC,
    create_access_token,
    create_sync_token,
    decode_access_token,
    get_current_user,
    get_logout_token_payload,
    get_visible_user_ids,
    require_roles,
    revoke_token,
    verify_password,
)
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.auth import (
    LoginRequest,
    LogoutRequest,
    MessageResponse,
    TestAccessResponse,
    TokenResponse,
    UserSummary,
)
from app.services.audit import log_action

router = APIRouter(prefix="/auth", tags=["auth"])


@router.post("/login", response_model=TokenResponse)
def login(
    payload: LoginRequest,
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Authenticate a staff user, enforce rate limits and 5-attempt lockout, and issue JWTs."""
    client_ip = extract_client_ip(request, settings)
    enforce_rate_limit(
        key=f"auth:login:{client_ip}",
        limit=settings.login_rate_limit_per_minute,
        window_seconds=60,
    )
    now = utc_now()
    username = payload.username.strip()
    user = db.query(User).filter(User.username == username).first()

    if user is None:
        log_action(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=None,
            actor_id=None,
            actor_role=None,
            details={"username": username, "reason": "unknown_user"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if not user.is_active:
        log_action(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=str(user.id),
            actor_id=user.id,
            actor_role=user.role.value,
            details={"reason": "inactive_user"},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    if user.locked_until is not None and user.locked_until > now:
        log_action(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=str(user.id),
            actor_id=user.id,
            actor_role=user.role.value,
            details={"reason": "account_locked", "locked_until": user.locked_until.isoformat()},
        )
        db.commit()
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail=f"Account is locked until {user.locked_until.isoformat()}. Please try again later.",
        )

    if not verify_password(payload.password, user.password_hash):
        user.failed_login_count += 1
        should_lock = user.failed_login_count >= settings.max_failed_logins
        if should_lock:
            user.locked_until = now + timedelta(minutes=settings.lockout_minutes)

        log_action(
            db,
            action="LOGIN_FAILED",
            entity_type="user",
            entity_id=str(user.id),
            actor_id=user.id,
            actor_role=user.role.value,
            details={"reason": "bad_credentials", "failed_login_count": user.failed_login_count},
        )
        if should_lock:
            log_action(
                db,
                action="ACCOUNT_LOCKED",
                entity_type="user",
                entity_id=str(user.id),
                actor_id=user.id,
                actor_role=user.role.value,
                details={
                    "failed_login_count": user.failed_login_count,
                    "locked_until": user.locked_until.isoformat() if user.locked_until else None,
                },
            )
            db.commit()
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail=(
                    f"Account locked for {settings.lockout_minutes} minutes after "
                    f"{settings.max_failed_logins} failed login attempts."
                ),
            )

        db.commit()
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username or password.",
        )

    user.failed_login_count = 0
    user.locked_until = None
    user.last_login_at = now
    access_token = create_access_token(user_id=user.id, role=user.role, settings=settings)
    sync_token: str | None = None
    sync_expires_in: int | None = None
    if user.role == UserRole.AGENT:
        sync_token = create_sync_token(user_id=user.id, role=user.role, settings=settings)
        sync_expires_in = settings.sync_token_hours * 3600

    log_action(
        db,
        action="LOGIN_SUCCESS",
        entity_type="user",
        entity_id=str(user.id),
        actor_id=user.id,
        actor_role=user.role.value,
        details={"username": user.username},
    )
    db.commit()
    db.refresh(user)

    return TokenResponse(
        access_token=access_token,
        expires_in=settings.effective_token_ttl_minutes * 60,
        sync_token=sync_token,
        sync_expires_in=sync_expires_in,
        user=UserSummary.model_validate(user),
    )


@router.post("/logout", response_model=MessageResponse)
def logout(
    body: LogoutRequest | None = None,
    payload: dict[str, Any] = Depends(get_logout_token_payload),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> MessageResponse:
    """Revoke caller's access JWT (and optional own sync JWT) and record LOGOUT audit."""
    expires_at = datetime.fromtimestamp(int(payload["exp"]), tz=timezone.utc)
    revoke_token(db, jti=str(payload["jti"]), expires_at=expires_at)

    caller_sub = str(payload["sub"])
    caller_role = str(payload.get("role", ""))
    caller_id: int | None = int(caller_sub) if caller_sub.isdigit() else None
    user = db.get(User, caller_id) if caller_id is not None else None

    if body and body.sync_token:
        try:
            sync_payload = decode_access_token(body.sync_token, settings, verify_exp=False)
            if (
                str(sync_payload.get("token_use", "")).lower() == TOKEN_USE_SYNC
                and str(sync_payload.get("sub")) == caller_sub
            ):
                sync_exp = datetime.fromtimestamp(int(sync_payload["exp"]), tz=timezone.utc)
                revoke_token(db, jti=str(sync_payload["jti"]), expires_at=sync_exp)
        except jwt.PyJWTError:
            # Ignore invalid/foreign sync tokens safely while still revoking caller's active token.
            pass

    log_action(
        db,
        action="LOGOUT",
        entity_type="user",
        entity_id=str(caller_id) if caller_id is not None else None,
        actor_id=caller_id,
        actor_role=user.role.value if user else caller_role,
        details={"username": user.username} if user else {},
    )
    db.commit()
    return MessageResponse(message="Logged out successfully.")


@router.post("/refresh", response_model=TokenResponse)
def refresh(
    request: Request,
    current_user: User = Depends(get_current_user),
    settings: Settings = Depends(get_settings),
) -> TokenResponse:
    """Issue a new JWT access token to extend the active session idle window."""
    client_ip = extract_client_ip(request, settings)
    enforce_rate_limit(key=f"auth:refresh:{client_ip}", limit=60, window_seconds=60)
    new_token = create_access_token(user_id=current_user.id, role=current_user.role, settings=settings)
    return TokenResponse(
        access_token=new_token,
        expires_in=settings.effective_token_ttl_minutes * 60,
        user=UserSummary.model_validate(current_user),
    )


@router.get("/me", response_model=UserSummary)
def me(current_user: User = Depends(get_current_user)) -> UserSummary:
    """Return the authenticated user's profile."""
    return UserSummary.model_validate(current_user)


@router.get("/test/agent", response_model=TestAccessResponse)
def test_agent_access(
    current_user: User = Depends(
        require_roles(
            UserRole.AGENT,
            UserRole.L2_MANAGER,
            UserRole.L1_MANAGER,
            UserRole.EXECUTIVE,
        )
    ),
    db: Session = Depends(get_db),
) -> TestAccessResponse:
    """RBAC smoke-test route accessible to agents and all higher roles."""
    return TestAccessResponse(
        scope="agent",
        user_id=current_user.id,
        role=current_user.role,
        visible_user_count=len(get_visible_user_ids(db, current_user)),
    )


@router.get("/test/manager", response_model=TestAccessResponse)
def test_manager_access(
    current_user: User = Depends(
        require_roles(UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
    ),
    db: Session = Depends(get_db),
) -> TestAccessResponse:
    """RBAC smoke-test route accessible to L2/L1 managers and executives."""
    return TestAccessResponse(
        scope="manager",
        user_id=current_user.id,
        role=current_user.role,
        visible_user_count=len(get_visible_user_ids(db, current_user)),
    )


@router.get("/test/executive", response_model=TestAccessResponse)
def test_executive_access(
    current_user: User = Depends(require_roles(UserRole.EXECUTIVE)),
    db: Session = Depends(get_db),
) -> TestAccessResponse:
    """RBAC smoke-test route accessible only to executives."""
    return TestAccessResponse(
        scope="executive",
        user_id=current_user.id,
        role=current_user.role,
        visible_user_count=len(get_visible_user_ids(db, current_user)),
    )
