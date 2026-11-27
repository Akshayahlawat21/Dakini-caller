"""Authenticated, strictly tenant-isolated inbound CRM synchronization routes."""

from dataclasses import dataclass
from datetime import datetime, timezone
import hmac
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.core.config import resolve_settings
from app.core.errors import AuthenticationError, AuthorizationError, NotFoundError
from app.database.models import CallLog, CampaignContact, CrmIntegration, Customer, OptOut
from app.database.session import get_db_session
from app.security.dependencies import (
    Principal,
    Role,
    get_current_principal,
    get_jwt_verifier,
    resolve_target_organisation_id,
)
from app.security.encryption import SecretEncryptor


inbound_router = APIRouter(prefix="/crm/inbound", tags=["crm-inbound"])


@dataclass(frozen=True)
class InboundCrmScope:
    organisation_id: UUID
    actor_label: str
    principal: Principal | None = None
    integration_id: UUID | None = None


class InboundCustomerSyncRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    organisation_id: UUID | None = None
    phone_e164: str = Field(min_length=3, max_length=32)
    display_name: str | None = Field(default=None, max_length=200)
    external_crm_id: str | None = Field(default=None, max_length=128)
    contact_status: str | None = Field(default=None, max_length=64)
    follow_up_status: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=1000)


class InboundCustomerSyncOut(BaseModel):
    id: UUID
    organisation_id: UUID
    phone_e164: str
    display_name: str | None
    external_crm_id: str | None
    metadata_json: dict[str, Any]
    updated_at: datetime


class InboundCallAnnotationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    crm_reference_id: str | None = Field(default=None, max_length=128)
    customer_name: str | None = Field(default=None, max_length=200)
    follow_up_status: str | None = Field(default=None, max_length=64)
    contact_status: str | None = Field(default=None, max_length=64)
    annotation_note: str | None = Field(default=None, max_length=1000)


class InboundCallAnnotationOut(BaseModel):
    call_id: UUID
    organisation_id: UUID
    customer_id: UUID | None
    crm_sync_status: str
    external_crm_id: str | None
    follow_up_status: str | None


class InboundContactStatusRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: str = Field(pattern=r"^(pending|retry|completed|skipped|opted_out)$")
    follow_up_status: str | None = Field(default=None, max_length=64)
    opt_out_reason: str | None = Field(default=None, max_length=255)


class InboundContactStatusOut(BaseModel):
    contact_id: UUID
    organisation_id: UUID
    campaign_id: UUID
    status: str
    attempt_count: int


def _extract_presented_secret(
    authorization: str | None,
    x_api_key: str | None,
) -> str | None:
    if x_api_key:
        return x_api_key.strip()
    if authorization and authorization.lower().startswith("bearer "):
        return authorization.split(" ", 1)[1].strip()
    return None


def _resolve_crm_inbound_scope(
    request: Request,
    x_crm_integration_id: str | None = Header(default=None, alias="X-Dakini-CRM-Integration-Id"),
    authorization: str | None = Header(default=None),
    x_api_key: str | None = Header(default=None, alias="X-API-Key"),
    session: Session = Depends(get_db_session),
) -> InboundCrmScope:
    """
    Authenticate inbound CRM updates strictly to a single organisation.
    Supports scoped per-integration CRM secret OR org Admin JWT; rejects privilege/infra tampering.
    """
    if x_crm_integration_id:
        try:
            integration_uuid = UUID(x_crm_integration_id.strip())
        except ValueError as exc:
            raise AuthenticationError("Invalid X-Dakini-CRM-Integration-Id header.") from exc
        integration = session.get(CrmIntegration, integration_uuid)
        if integration is None or not integration.is_enabled or not integration.encrypted_secret:
            raise AuthorizationError("CRM integration inactive or credentials not configured.")
        presented = _extract_presented_secret(authorization, x_api_key)
        if not presented:
            raise AuthenticationError("Missing CRM authentication token.")
        settings = resolve_settings(request)
        expected = SecretEncryptor(settings.dakini_master_encryption_key).decrypt(
            integration.encrypted_secret
        )
        if not hmac.compare_digest(expected, presented):
            raise AuthenticationError("Invalid CRM integration credential.")
        return InboundCrmScope(
            organisation_id=integration.organisation_id,
            actor_label=f"crm_integration:{integration.id}",
            integration_id=integration.id,
        )

    if not authorization or not authorization.lower().startswith("bearer "):
        raise AuthenticationError(
            "Provide X-Dakini-CRM-Integration-Id + secret or Admin Bearer token."
        )

    raw_token = authorization.split(" ", 1)[1].strip()
    principal = get_current_principal(
        request=request,
        credentials=HTTPAuthorizationCredentials(scheme="Bearer", credentials=raw_token),
        x_device_id=None,
        session=session,
        verifier=get_jwt_verifier(request),
    )
    if Role.SUPER_ADMIN not in principal.roles and Role.COMPANY_ADMIN not in principal.roles:
        raise AuthorizationError("Only organisation administrators or scoped CRM keys may push inbound CRM updates.")
    return InboundCrmScope(
        organisation_id=principal.organisation_id,
        actor_label=f"admin:{principal.employee_id}",
        principal=principal,
    )


@inbound_router.post("/customers", response_model=InboundCustomerSyncOut, status_code=status.HTTP_200_OK)
def inbound_upsert_customer(
    payload: InboundCustomerSyncRequest,
    request: Request,
    scope: InboundCrmScope = Depends(_resolve_crm_inbound_scope),
    session: Session = Depends(get_db_session),
) -> InboundCustomerSyncOut:
    """Update customer profile, external CRM reference ID, contact status, and follow-up status."""
    target_org = (
        resolve_target_organisation_id(scope.principal, payload.organisation_id)
        if scope.principal is not None
        else scope.organisation_id
    )
    if payload.organisation_id is not None and scope.principal is None and payload.organisation_id != scope.organisation_id:
        raise AuthorizationError("Scoped CRM credential cannot modify another organisation.")

    phone = payload.phone_e164.strip()
    customer = session.execute(
        select(Customer).where(Customer.organisation_id == target_org, Customer.phone_e164 == phone)
    ).scalar_one_or_none()

    crm_meta_updates: dict[str, Any] = {}
    if payload.contact_status is not None:
        crm_meta_updates["contact_status"] = payload.contact_status
    if payload.follow_up_status is not None:
        crm_meta_updates["follow_up_status"] = payload.follow_up_status
    if payload.notes is not None:
        crm_meta_updates["crm_notes"] = payload.notes

    if customer is None:
        customer = Customer(
            organisation_id=target_org,
            phone_e164=phone,
            display_name=payload.display_name,
            external_crm_id=payload.external_crm_id,
            metadata_json=crm_meta_updates,
        )
        session.add(customer)
    else:
        if payload.display_name is not None:
            customer.display_name = payload.display_name
        if payload.external_crm_id is not None:
            customer.external_crm_id = payload.external_crm_id
        if crm_meta_updates:
            customer.metadata_json = {**(customer.metadata_json or {}), **crm_meta_updates}

    session.flush()
    record_audit_event(
        session,
        principal=scope.principal,
        action="crm_inbound.customer_synced",
        resource_type="customer",
        resource_id=customer.id,
        organisation_id=target_org,
        ip_address=request.client.host if request.client else None,
        details={"actor": scope.actor_label, "external_crm_id": customer.external_crm_id},
    )
    session.refresh(customer)
    return InboundCustomerSyncOut(
        id=customer.id,
        organisation_id=customer.organisation_id,
        phone_e164=customer.phone_e164,
        display_name=customer.display_name,
        external_crm_id=customer.external_crm_id,
        metadata_json=customer.metadata_json,
        updated_at=customer.updated_at,
    )


@inbound_router.patch("/calls/{call_id}/annotation", response_model=InboundCallAnnotationOut)
def inbound_annotate_call(
    call_id: UUID,
    payload: InboundCallAnnotationRequest,
    request: Request,
    scope: InboundCrmScope = Depends(_resolve_crm_inbound_scope),
    session: Session = Depends(get_db_session),
) -> InboundCallAnnotationOut:
    """Attach CRM reference ID, follow-up status, and supported call annotations to a call."""
    call = session.get(CallLog, call_id)
    if call is None:
        raise NotFoundError("Call log not found.")
    if call.organisation_id != scope.organisation_id and not (
        scope.principal is not None and scope.principal.is_super_admin
    ):
        raise AuthorizationError("Cross-organisation CRM annotation rejected.")

    customer = (
        session.get(Customer, call.customer_id)
        if call.customer_id is not None
        else session.execute(
            select(Customer).where(
                Customer.organisation_id == call.organisation_id,
                Customer.phone_e164 == call.customer_phone,
            )
        ).scalar_one_or_none()
    )
    if customer is None:
        customer = Customer(
            organisation_id=call.organisation_id,
            phone_e164=call.customer_phone,
            display_name=payload.customer_name,
            external_crm_id=payload.crm_reference_id,
            metadata_json={},
        )
        session.add(customer)
        session.flush()
    else:
        if payload.customer_name is not None:
            customer.display_name = payload.customer_name
        if payload.crm_reference_id is not None:
            customer.external_crm_id = payload.crm_reference_id

    meta = dict(customer.metadata_json or {})
    if payload.follow_up_status is not None:
        meta["follow_up_status"] = payload.follow_up_status
    if payload.contact_status is not None:
        meta["contact_status"] = payload.contact_status
    if payload.annotation_note is not None:
        annotations = list(meta.get("call_annotations") or [])
        annotations.append(
            {
                "call_id": str(call.id),
                "note": payload.annotation_note,
                "follow_up_status": payload.follow_up_status,
                "recorded_at": datetime.now(timezone.utc).isoformat(),
            }
        )
        meta["call_annotations"] = annotations[-25:]
    customer.metadata_json = meta

    call.customer_id = customer.id
    call.crm_sync_status = "bidirectional_synced"
    session.flush()

    record_audit_event(
        session,
        principal=scope.principal,
        action="crm_inbound.call_annotated",
        resource_type="call_log",
        resource_id=call.id,
        organisation_id=call.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"actor": scope.actor_label, "follow_up_status": payload.follow_up_status},
    )
    return InboundCallAnnotationOut(
        call_id=call.id,
        organisation_id=call.organisation_id,
        customer_id=customer.id,
        crm_sync_status=call.crm_sync_status,
        external_crm_id=customer.external_crm_id,
        follow_up_status=payload.follow_up_status,
    )


@inbound_router.patch("/contacts/{contact_id}/status", response_model=InboundContactStatusOut)
def inbound_update_contact_status(
    contact_id: UUID,
    payload: InboundContactStatusRequest,
    request: Request,
    scope: InboundCrmScope = Depends(_resolve_crm_inbound_scope),
    session: Session = Depends(get_db_session),
) -> InboundContactStatusOut:
    """Update campaign contact disposition and persist org opt-outs from CRM."""
    contact = session.get(CampaignContact, contact_id)
    if contact is None:
        raise NotFoundError("Campaign contact not found.")
    if contact.organisation_id != scope.organisation_id and not (
        scope.principal is not None and scope.principal.is_super_admin
    ):
        raise AuthorizationError("Cross-organisation CRM contact update rejected.")

    contact.status = payload.status
    if payload.status == "opted_out":
        existing_opt = session.execute(
            select(OptOut).where(
                OptOut.organisation_id == contact.organisation_id,
                OptOut.phone_e164 == contact.phone_e164,
            )
        ).scalar_one_or_none()
        if existing_opt is None:
            session.add(
                OptOut(
                    organisation_id=contact.organisation_id,
                    phone_e164=contact.phone_e164,
                    reason=payload.opt_out_reason or "CRM inbound opt-out",
                    source=scope.actor_label,
                )
            )
    if payload.follow_up_status and contact.customer_id:
        cust = session.get(Customer, contact.customer_id)
        if cust is not None:
            cust.metadata_json = {**(cust.metadata_json or {}), "follow_up_status": payload.follow_up_status}

    session.flush()
    record_audit_event(
        session,
        principal=scope.principal,
        action="crm_inbound.contact_status_updated",
        resource_type="campaign_contact",
        resource_id=contact.id,
        organisation_id=contact.organisation_id,
        ip_address=request.client.host if request.client else None,
        details={"status": payload.status, "actor": scope.actor_label},
    )
    return InboundContactStatusOut(
        contact_id=contact.id,
        organisation_id=contact.organisation_id,
        campaign_id=contact.campaign_id,
        status=contact.status,
        attempt_count=contact.attempt_count,
    )
