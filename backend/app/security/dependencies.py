"""FastAPI authentication, RBAC, and tenant isolation dependencies."""

from dataclasses import dataclass
from enum import Enum
from typing import Callable
from uuid import UUID

from fastapi import Depends, Header, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from app.core.errors import AuthenticationError, AuthorizationError, TenantIsolationError
from app.database.models import Device, Employee, Organisation
from app.database.session import get_db_session
from app.security.jwks import SupabaseJWTVerifier, VerifiedTokenClaims


class Role(str, Enum):
    """Supported platform authorization roles."""

    SUPER_ADMIN = "super_admin"
    COMPANY_ADMIN = "company_admin"
    EMPLOYEE = "employee"


_bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class Principal:
    """Verified server-derived identity and tenant membership context."""

    employee_id: UUID
    organisation_id: UUID
    auth_user_id: UUID
    email: str
    full_name: str
    roles: frozenset[Role]
    primary_role: Role
    device_id: UUID | None = None

    @property
    def is_super_admin(self) -> bool:
        return Role.SUPER_ADMIN in self.roles

    @property
    def is_company_admin(self) -> bool:
        return Role.COMPANY_ADMIN in self.roles


def get_jwt_verifier(request: Request) -> SupabaseJWTVerifier:
    """Resolve app-scoped SupabaseJWTVerifier instance."""
    return request.app.state.jwt_verifier


def _pick_primary_role(roles: frozenset[Role]) -> Role:
    if Role.SUPER_ADMIN in roles:
        return Role.SUPER_ADMIN
    if Role.COMPANY_ADMIN in roles:
        return Role.COMPANY_ADMIN
    return Role.EMPLOYEE


def get_current_principal(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    x_device_id: str | None = Header(default=None, alias="X-Device-Id"),
    session: Session = Depends(get_db_session),
    verifier: SupabaseJWTVerifier = Depends(get_jwt_verifier),
) -> Principal:
    """
    Verify JWT via JWKS and derive organisation membership and roles strictly from the database.

    Any client-supplied role or organisation headers are ignored for authorization.
    """
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise AuthenticationError("Missing Bearer authentication token.")

    claims: VerifiedTokenClaims = verifier.verify_token(credentials.credentials)

    try:
        auth_user_uuid = UUID(claims.sub)
    except ValueError as exc:
        raise AuthenticationError("Token subject ('sub') is not a valid UUID.") from exc

    stmt = (
        select(Employee)
        .options(selectinload(Employee.organisation), selectinload(Employee.roles))
        .where(Employee.auth_user_id == auth_user_uuid)
    )
    employee = session.execute(stmt).scalar_one_or_none()
    if employee is None:
        raise AuthorizationError(
            "Authenticated user is not provisioned as a Dakini Caller employee.",
            code="EMPLOYEE_NOT_PROVISIONED",
        )

    if employee.status != "active":
        raise AuthorizationError(
            "Employee account is deactivated.",
            code="EMPLOYEE_INACTIVE",
        )

    org: Organisation | None = employee.organisation
    if org is None or org.status != "active":
        raise AuthorizationError(
            "Organisation account is inactive.",
            code="ORGANISATION_INACTIVE",
        )

    valid_roles: set[Role] = set()
    for role_row in employee.roles:
        if role_row.organisation_id != employee.organisation_id:
            continue
        try:
            valid_roles.add(Role(role_row.role))
        except ValueError:
            continue

    if not valid_roles:
        raise AuthorizationError(
            "Employee has no valid role assigned.",
            code="NO_ROLE_ASSIGNED",
        )

    verified_device_id: UUID | None = None
    if x_device_id:
        try:
            candidate_device_id = UUID(x_device_id)
        except ValueError as exc:
            raise AuthorizationError("Invalid X-Device-Id header.", code="INVALID_DEVICE") from exc
        device = session.execute(
            select(Device).where(
                Device.id == candidate_device_id,
                Device.organisation_id == employee.organisation_id,
                Device.employee_id == employee.id,
            )
        ).scalar_one_or_none()
        if device is None or device.status != "active":
            raise AuthorizationError(
                "Registered device is inactive or revoked.",
                code="DEVICE_REVOKED",
            )
        verified_device_id = device.id

    frozen_roles = frozenset(valid_roles)
    principal = Principal(
        employee_id=employee.id,
        organisation_id=employee.organisation_id,
        auth_user_id=employee.auth_user_id,
        email=employee.email,
        full_name=employee.full_name,
        roles=frozen_roles,
        primary_role=_pick_primary_role(frozen_roles),
        device_id=verified_device_id,
    )
    request.state.principal = principal
    return principal


def require_roles(*allowed_roles: Role) -> Callable[[Principal], Principal]:
    """FastAPI dependency enforcing at least one required role."""
    allowed_set = set(allowed_roles)

    def _checker(principal: Principal = Depends(get_current_principal)) -> Principal:
        if not (principal.roles & allowed_set):
            raise AuthorizationError(
                "Insufficient permissions for this operation.",
                code="ROLE_FORBIDDEN",
            )
        return principal

    return _checker


def resolve_target_organisation_id(
    principal: Principal,
    requested_organisation_id: UUID | None,
) -> UUID:
    """Resolve effective tenant ID, rejecting cross-tenant access for non-super-admins."""
    if principal.is_super_admin:
        return requested_organisation_id or principal.organisation_id
    if (
        requested_organisation_id is not None
        and requested_organisation_id != principal.organisation_id
    ):
        raise TenantIsolationError(
            "Cross-organisation access is prohibited."
        )
    return principal.organisation_id


def enforce_tenant_membership(principal: Principal, resource_organisation_id: UUID) -> None:
    """Assert caller belongs to resource_organisation_id unless caller is super_admin."""
    if principal.is_super_admin:
        return
    if resource_organisation_id != principal.organisation_id:
        raise TenantIsolationError("Cross-organisation access is prohibited.")
