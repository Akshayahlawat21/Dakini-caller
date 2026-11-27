"""Audit logging service with automatic secret redaction."""

from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.database.models import AuditLog
from app.security.dependencies import Principal
from app.security.encryption import redact_mapping


def record_audit_event(
    session: Session,
    *,
    principal: Principal | None,
    action: str,
    resource_type: str,
    resource_id: str | UUID | None = None,
    organisation_id: UUID | None = None,
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Insert an immutable audit_logs entry with sensitive values scrubbed."""
    target_org = organisation_id or (principal.organisation_id if principal else None)
    entry = AuditLog(
        organisation_id=target_org,
        actor_employee_id=principal.employee_id if principal else None,
        actor_role=principal.primary_role.value if principal else "system",
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        ip_address=ip_address,
        details_json=redact_mapping(details or {}),
    )
    session.add(entry)
    session.flush()
    return entry
