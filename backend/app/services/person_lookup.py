"""Resolve personal records within the caller's property scope."""
import re
from uuid import UUID

from sqlalchemy import case, func, or_, select, union

from app.core.exceptions import AppError
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.property import LeaseContract
from app.models.resident_portal import LiabilityEpisode
from app.models.unit import Unit
from app.services.person_contacts import EMAIL_PATTERN, PHONE_PATTERN, contact_details, mask_email, mask_phone
from app.services.resident_portal import staff_conditions

RESULT_LIMIT = 5
VIETNAMESE_UPPER = "ÀÁẢÃẠĂẰẮẲẴẶÂẦẤẨẪẬÈÉẺẼẸÊỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌÔỒỐỔỖỘƠỜỚỞỠỢÙÚỦŨỤƯỪỨỬỮỰỲÝỶỸỴĐ"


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


def identifier_condition(method: str, value: str):
    if method == "code":
        try:
            return Person.id == UUID(value)
        except ValueError:
            raise AppError("ERR-PERSON-LOOKUP", "Nhập đầy đủ mã hồ sơ cá nhân.", 422) from None
    if method == "phone":
        digits = re.sub(r"[^0-9]", "", value)
        if not PHONE_PATTERN.fullmatch(value) or not 8 <= len(digits) <= 15:
            raise AppError("ERR-PERSON-LOOKUP", "Nhập số điện thoại đầy đủ và hợp lệ.", 422)
        numbers = {digits}
        if len(digits) == 10 and digits.startswith("0"):
            numbers.add("84" + digits[1:])
        elif len(digits) == 11 and digits.startswith("84"):
            numbers.add("0" + digits[2:])
        legacy = case((Person.phone_masked.op("~")(r"^\+?[0-9 ()-]{8,30}$"), Person.phone_masked))
        return func.regexp_replace(func.coalesce(Person.phone, legacy), "[^0-9]", "", "g").in_(numbers)
    if method == "email":
        if not EMAIL_PATTERN.fullmatch(value):
            raise AppError("ERR-PERSON-LOOKUP", "Nhập địa chỉ thư điện tử đầy đủ và hợp lệ.", 422)
        legacy = case((~Person.email_masked.contains("*"), Person.email_masked))
        return func.lower(func.coalesce(Person.email, legacy)) == value.lower()
    return normalized_name(Person.full_name) == " ".join(value.lower().split())


def search_people(session, context, roles, method, value, unit_id):
    predicate = identifier_condition(method, value)
    places = _person_places(context.tenant_id)
    allowed_units = context.units_query().with_only_columns(Unit.id).where(*staff_conditions(context, Unit, roles))
    visible_places = select(places.c.person_id, places.c.unit_id).where(places.c.unit_id.in_(allowed_units))
    if unit_id is not None:
        visible_places = visible_places.where(places.c.unit_id == unit_id)
    visible_places = visible_places.subquery()

    visibility = Person.id.in_(select(visible_places.c.person_id))
    if unit_id is None and {"admin", "director"} & set(context.roles):
        # Records entered before the first lease or assignment have no unit yet.
        visibility = or_(visibility, ~Person.id.in_(select(places.c.person_id)))
    people = session.scalars(
        select(Person).where(Person.tenant_id == context.tenant_id, predicate, visibility)
        .order_by(Person.full_name, Person.id).limit(RESULT_LIMIT + 1)
    ).all()
    items = []
    for person in people[:RESULT_LIMIT]:
        units = session.execute(
            select(Unit.id, Unit.unit_number, Building.name.label("building_name"))
            .select_from(Unit)
            .join(visible_places, visible_places.c.unit_id == Unit.id)
            .join(Building, Building.id == Unit.building_id)
            .where(visible_places.c.person_id == person.id)
            .order_by(Building.name, Unit.unit_number, Unit.id).limit(RESULT_LIMIT)
        ).mappings().all()
        contact = contact_details(person)
        items.append({
            "id": person.id,
            "full_name": person.full_name,
            "phone_masked": mask_phone(contact["phone"]) if contact["phone"] and PHONE_PATTERN.fullmatch(contact["phone"]) else None,
            "email_masked": mask_email(contact["email"]) if contact["email"] and EMAIL_PATTERN.fullmatch(contact["email"]) else None,
            "units": [dict(unit) for unit in units],
        })
    return {"items": items, "has_more": len(people) > RESULT_LIMIT}
