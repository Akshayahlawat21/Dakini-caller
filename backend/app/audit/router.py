"""Audit log query endpoints with tenant isolation."""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.models import AuditLog
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    require_roles,
    resolve_target_organisation_id,
)


router = APIRouter(prefix="/audit", tags=["audit"])


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    organisation_id: UUID | None
    actor_employee_id: UUID | None
    actor_role: str
    action: str
    resource_type: str
    resource_id: str | None
    ip_address: str | None
    details_json: dict[str, Any]
    created_at: datetime


@router.get("/logs", response_model=list[AuditLogOut])
def list_audit_logs(
    organisation_id: UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    offset: int = Query(default=0, ge=0),
    principal: Principal = Depends(require_roles(Role.SUPER_ADMIN, Role.COMPANY_ADMIN)),
    session: Session = Depends(get_db_session),
) -> list[AuditLog]:
    """List audit events. Super admins can filter globally; company admins see own org only."""
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc())
    if principal.is_super_admin:
        if organisation_id is not None:
            stmt = stmt.where(AuditLog.organisation_id == organisation_id)
    else:
        scoped_org = resolve_target_organisation_id(principal, organisation_id)
        stmt = stmt.where(AuditLog.organisation_id == scoped_org)
    stmt = stmt.offset(offset).limit(limit)
    return list(session.execute(stmt).scalars().all())
