"""Module 8A routes for whitelisted configuration settings and default reclassification."""

from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.security import require_roles
from app.models.enums import UserRole
from app.models.users import User
from app.schemas.config import (
    ConfigSettingsResponse,
    ConfigSettingsUpdateRequest,
    ReclassifyResponse,
)
from app.services.config import (
    ConfigServiceError,
    get_editable_settings,
    reclassify_default_cases,
    update_editable_settings,
)

router = APIRouter(prefix="/config", tags=["config"])

READ_ROLES = (UserRole.L2_MANAGER, UserRole.L1_MANAGER, UserRole.EXECUTIVE)
WRITE_ROLES = (UserRole.L1_MANAGER, UserRole.EXECUTIVE)


@router.get("/settings", response_model=ConfigSettingsResponse)
def read_config_settings(
    _current_user: User = Depends(require_roles(*READ_ROLES)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConfigSettingsResponse:
    """Read whitelisted operational settings (L2 may read; L1 and EXECUTIVE may update)."""
    return ConfigSettingsResponse(**get_editable_settings(db, settings=settings))


@router.put("/settings", response_model=ConfigSettingsResponse)
def write_config_settings(
    payload: ConfigSettingsUpdateRequest,
    current_user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConfigSettingsResponse:
    """Update whitelisted operational settings with strict type/range checks (audited)."""
    updates = payload.model_dump(exclude_unset=True)
    try:
        updated = update_editable_settings(
            db,
            updates=updates,
            actor=current_user,
            settings=settings,
        )
    except ConfigServiceError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    return ConfigSettingsResponse(**updated)


@router.post("/reclassify", response_model=ReclassifyResponse)
def reclassify_defaults(
    current_user: User = Depends(require_roles(*WRITE_ROLES)),
    db: Session = Depends(get_db),
) -> ReclassifyResponse:
    """Re-evaluate is_default across all cases using the active default_missed_emis threshold."""
    summary = reclassify_default_cases(db, actor=current_user)
    return ReclassifyResponse(**summary)
