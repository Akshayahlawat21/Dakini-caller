"""Safe declarative payload mapping for heterogeneous client CRM schemas."""

from typing import Any


def _lookup_path(payload: dict[str, Any], path: str) -> Any:
    current: Any = payload
    for part in path.split("."):
        if isinstance(current, dict) and part in current:
            current = current[part]
        else:
            return None
    return current


def apply_payload_mapping(
    base_payload: dict[str, Any],
    payload_mapping: dict[str, Any] | None,
) -> dict[str, Any]:
    """
    Transform a canonical Dakini CRM payload using configured field mappings.

    If payload_mapping is empty, returns canonical payload unchanged.
    Each mapping entry maps `target_crm_field -> source_dot_path` (e.g., {"lead_phone": "customer_phone"}).
    Canonical metadata (`event`, `event_id`, `organisation_id`) is always preserved if not overridden.
    """
    if not payload_mapping:
        return dict(base_payload)

    mapped: dict[str, Any] = {}
    for target_key, source_spec in payload_mapping.items():
        if isinstance(source_spec, str):
            spec = source_spec.strip()
            if spec.startswith("{{") and spec.endswith("}}"):
                spec = spec[2:-2].strip()
            val = _lookup_path(base_payload, spec)
            if val is not None:
                mapped[target_key] = val
        else:
            mapped[target_key] = source_spec

    for required_meta in (
        "event",
        "event_id",
        "organisation_id",
        "timestamp",
        "call_id",
        "recording_id",
        "transcript_id",
    ):
        if required_meta not in mapped and required_meta in base_payload:
            mapped[required_meta] = base_payload[required_meta]
    return mapped
