"""Resolve personal records within the caller's property scope."""
from collections import defaultdict
import re
from uuid import UUID

from sqlalchemy import case, func, or_, select, union

from app.core.exceptions import AppError
from app.models.building import Building
from app.models.person import (
    Person,
    UnitPersonRelationship,
    VIETNAMESE_UPPER,
    normalize_person_name,
    normalize_person_phone,
)
from app.models.property import LeaseContract
from app.models.resident_portal import LiabilityEpisode
from app.models.unit import Unit
from app.schemas.resident_registration import validate_identity_number
from app.services.person_contacts import EMAIL_PATTERN, PHONE_PATTERN, contact_details, identity_digest, mask_email, mask_phone
from app.services.resident_portal import MANAGERS, staff_conditions

RESULT_LIMIT = 5


def normalized_name(column):
    name = func.regexp_replace(func.trim(column), "[[:space:]]+", " ", "g")
    # PostgreSQL deployments using the C locale lowercase ASCII only.
    return func.lower(func.translate(name, VIETNAMESE_UPPER, VIETNAMESE_UPPER.lower()))


def _person_places(tenant_id):
    sources = (
        (UnitPersonRelationship, UnitPersonRelationship.person_id),
        (LeaseContract, LeaseContract.lessor_person_id),
        (LeaseContract, LeaseContract.lessee_person_id),
        (LiabilityEpisode, LiabilityEpisode.person_id),
    )
    return union(*(select(person.label("person_id"), model.unit_id)
                   .where(model.tenant_id == tenant_id) for model, person in sources)).subquery()


def identifier_condition(method: str, value: str, *, tenant_id=None, identity_type: str = "CCCD", auth_secret: str | None = None):
    if method == "code":
        try:
            return Person.id == UUID(value)
        except ValueError:
            raise AppError("ERR-PERSON-LOOKUP", "Nhập đầy đủ mã hồ sơ cá nhân.", 422) from None
    if method == "identity":
        if tenant_id is None or not auth_secret:
            raise AppError("ERR-PERSON-LOOKUP", "Không thể tra cứu theo số định danh.", 422)
        try:
            normalized_id = validate_identity_number(identity_type, value)
        except ValueError as exc:
            raise AppError("ERR-PERSON-LOOKUP", str(exc), 422) from None
        digest, _ = identity_digest(auth_secret, tenant_id, identity_type, normalized_id)
        return Person.identity_hash == digest
    if method == "phone":
        digits = re.sub(r"[^0-9]", "", value)
        if not PHONE_PATTERN.fullmatch(value) or not 8 <= len(digits) <= 15:
            raise AppError("ERR-PERSON-LOOKUP", "Nhập số điện thoại đầy đủ và hợp lệ.", 422)
        normalized = normalize_person_phone(value)
        return Person.phone_normalized == normalized
    if method == "email":
        if not EMAIL_PATTERN.fullmatch(value):
            raise AppError("ERR-PERSON-LOOKUP", "Nhập địa chỉ thư điện tử đầy đủ và hợp lệ.", 422)
        return Person.email_normalized == value.strip().lower()
    return Person.full_name_normalized == normalize_person_name(value)


def search_people(
    session,
    context,
    roles,
    method,
    value,
    unit_id,
    *,
    identity_type: str = "CCCD",
    auth_secret: str | None = None,
    page: int = 1,
    page_size: int = RESULT_LIMIT,
):
    predicate = identifier_condition(
        method,
        value,
        tenant_id=context.tenant_id,
        identity_type=identity_type,
        auth_secret=auth_secret,
    )
    places = _person_places(context.tenant_id)
    allowed_units = context.units_query().with_only_columns(Unit.id).where(*staff_conditions(context, Unit, roles))
    visible_places = select(places.c.person_id, places.c.unit_id).where(places.c.unit_id.in_(allowed_units))
    if unit_id is not None:
        visible_places = visible_places.where(places.c.unit_id == unit_id)
    visible_places = visible_places.subquery()

    visibility = Person.id.in_(select(visible_places.c.person_id))
    if unit_id is None and set(MANAGERS) & set(context.roles):
        # Records entered before the first lease or assignment have no unit yet.
        visibility = or_(visibility, ~Person.id.in_(select(places.c.person_id)))
    people = session.scalars(
        select(Person).where(Person.tenant_id == context.tenant_id, predicate, visibility)
        .order_by(Person.full_name, Person.id)
        .offset((page - 1) * page_size)
        .limit(page_size + 1)
    ).all()
    selected_people = people[:page_size]
    person_ids = [person.id for person in selected_people]
    units_by_person: dict[UUID, list[dict]] = defaultdict(list)
    if person_ids:
        unit_rows = session.execute(
            select(
                visible_places.c.person_id,
                Unit.id,
                Unit.unit_number,
                Building.name.label("building_name"),
            )
            .select_from(Unit)
            .join(visible_places, visible_places.c.unit_id == Unit.id)
            .join(Building, Building.id == Unit.building_id)
            .where(visible_places.c.person_id.in_(person_ids))
            .order_by(visible_places.c.person_id, Building.name, Unit.unit_number, Unit.id)
        ).mappings().all()
        for row in unit_rows:
            bucket = units_by_person[row["person_id"]]
            if len(bucket) < RESULT_LIMIT:
                bucket.append({
                    "id": row["id"],
                    "unit_number": row["unit_number"],
                    "building_name": row["building_name"],
                })
    items = []
    for person in selected_people:
        contact = contact_details(person)
        items.append({
            "id": person.id,
            "full_name": person.full_name,
            "phone_masked": mask_phone(contact["phone"]) if contact["phone"] and PHONE_PATTERN.fullmatch(contact["phone"]) else None,
            "email_masked": mask_email(contact["email"]) if contact["email"] and EMAIL_PATTERN.fullmatch(contact["email"]) else None,
            "entity_type": person.entity_type,
            "identity_type": person.identity_type,
            "identity_suffix": person.identity_suffix,
            "residency_type": person.residency_type,
            "units": units_by_person.get(person.id, []),
        })
    return {"items": items, "has_more": len(people) > page_size}
