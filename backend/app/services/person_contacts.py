"""Keep full contact details separate from legacy masked projections."""
import hashlib
import hmac
import re

from app.models.person import Person

PHONE_PATTERN = re.compile(r"\+?[0-9 ()-]{8,30}")
EMAIL_PATTERN = re.compile(r"[^\s@<>]+@[^\s@<>]+\.[^\s@<>]+")


def identity_digest(secret: str, tenant_id, identity_type: str, normalized_raw: str) -> tuple[str, str]:
    material = f"{tenant_id}:{normalized_raw}" if identity_type == "CCCD" else f"{tenant_id}:{identity_type}:{normalized_raw}"
    digest = hmac.new(secret.encode(), f"resident-registration:identity:{material}".encode(), hashlib.sha256).hexdigest()
    return digest, normalized_raw[-4:]


def mask_phone(value: str) -> str:
    return "***" + re.sub(r"[^0-9]", "", value)[-4:]


def mask_email(value: str) -> str:
    local, domain = value.split("@", 1)
    return local[:1] + "***@" + domain[-90:]


CONTACT_FIELDS = (
    ("phone", PHONE_PATTERN, mask_phone),
    ("email", EMAIL_PATTERN, mask_email),
)


def complete_legacy_value(value: str, pattern: re.Pattern) -> str | None:
    return value if "*" not in value and pattern.fullmatch(value) else None


def contact_details(person: Person) -> dict[str, str | None]:
    return {
        field: getattr(person, field) or complete_legacy_value(getattr(person, f"{field}_masked"), pattern)
        for field, pattern, _ in CONTACT_FIELDS
    }


def contact_updates(data: dict) -> dict[str, str | None]:
    updates = {}
    for field, pattern, mask in CONTACT_FIELDS:
        masked_field = f"{field}_masked"
        value = data.get(field)
        if value is None and masked_field in data:
            value = complete_legacy_value(data[masked_field], pattern)
        if value is not None or masked_field in data:
            updates[field] = value
            updates[masked_field] = mask(value) if value is not None else data[masked_field]
    return updates


def masked_contact_snapshot(person: Person) -> dict[str, str]:
    snapshot = {"full_name": person.full_name}
    for field, pattern, mask in CONTACT_FIELDS:
        masked_field = f"{field}_masked"
        legacy_value = getattr(person, masked_field)
        snapshot[masked_field] = mask(legacy_value) if complete_legacy_value(legacy_value, pattern) else legacy_value
    return snapshot
