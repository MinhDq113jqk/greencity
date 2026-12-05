"""Find recent, similar reports within one authorized building."""

import re
from dataclasses import dataclass
from datetime import timedelta
from heapq import nsmallest
from math import sqrt

from sqlalchemy import or_, select

from app.models.service import ServiceRequest, WorkOrder
from app.schemas.r2 import DuplicateSuggestion
from app.services.assistant_knowledge_search import STOP_TERMS, fold
from app.services.local_assistant_client import CONTACT_DETAILS, CONTACT_REDACTION
from app.services.request_routing import ROUTING_DEPARTMENTS, extract_routing, routing_department_expr


DUPLICATE_SOURCE_STATES = ("NEW", "TRIAGED", "WAITING_INFO")
OPEN_REQUEST_STATES = (*DUPLICATE_SOURCE_STATES, "IN_PROGRESS")
GENERIC_TERMS = set("bao anh chi cu dan de nghi giup ho tro kiem tra xu ly su co toa nha tang so khu hom sang nay roi".split())
WORDS = re.compile(r"[a-z]+")
PHRASES = (
    (re.compile(r"\b(?:cup dien|dien khong co|khong co dien)\b"), "mat dien"),
    (re.compile(r"\b(?:cup nuoc|khong co nuoc|nuoc khong (?:chay|ra)|voi khong (?:chay|ra))\b"), "mat nuoc"),
    (re.compile(r"\b(?:nuoc (?:ro|ri)(?: ri)?|(?:ro|ri)(?: ri)? nuoc)\b"), "ro nuoc"),
    (re.compile(r"\b(?:den (?:khong sang|tat(?: han)?|hong|chay)|bong(?: den)? khong sang)\b"), "mat den"),
    (re.compile(r"\b(?:nhap nhay|chop(?: sang)?(?: lien tuc)?)\b"), "nhap nhay"),
    (re.compile(r"\b(?:khong (?:khep|dong)(?: duoc| lai)?)\b"), "khong dong"),
    (re.compile(r"\b(?:khong nghe tieng|khong phat(?: ra)? tieng)\b"), "khong keu"),
    (re.compile(r"\b(?:phat tieng keu|co tieng keu|phat tieng rit|keu rit|tieng rit)\b"), "tieng on"),
    (re.compile(r"\b(?:ca toa(?: nha)?|toan bo toa(?: nha)?|toan toa nha)\b"), "toan toa"),
    (re.compile(r"\b(?:vung nuoc|nuoc dong)\b"), "nuoc dong"),
    (re.compile(r"\b(?:mui hoi|boc mui|mui rac)\b"), "mui hoi"),
    (re.compile(r"\bbon rua\b"), "chau rua"),
    (re.compile(r"\b(?:quat thong gio|quat hut mui)\b"), "quat hut"),
    (re.compile(r"\bphong tam\b"), "nha tam"),
    (re.compile(r"\bmay lanh\b"), "dieu hoa"),
    (re.compile(r"\bgach (?:lat(?: nen)?|nen)\b"), "gach"),
    (re.compile(r"\bo cam dien\b"), "o cam"),
    (re.compile(r"\bvoi (nong|lanh)\b"), r"voi nuoc \1"),
)
NUMBER_WORDS = "mot hai ba bon nam sau bay tam chin muoi".split()
WRITTEN_NUMBERS = {word: str(number) for number, word in enumerate(NUMBER_WORDS, 1)}
WRITTEN_NUMBERS.update({f"muoi {word}": str(number) for number, word in enumerate(NUMBER_WORDS[:9], 11)})
WRITTEN_NUMBER = "|".join(sorted(WRITTEN_NUMBERS, key=len, reverse=True))
NUMBERED_FEATURES = {
    "floor": re.compile(rf"\btang ([0-9]{{1,3}}|{WRITTEN_NUMBER})\b"),
    "basement": re.compile(rf"\b(?:ham b?\s*|tang b\s*)([0-9]{{1,2}}|{WRITTEN_NUMBER})\b"),
    "lift": re.compile(rf"\bthang may (?:so )?([a-z]?[0-9]{{1,3}}|{WRITTEN_NUMBER})\b"),
    "unit": re.compile(r"\bcan(?: ho)? ([a-z][a-z0-9]{0,4}-[0-9]{2,5}|[a-z]?[0-9]{3,5})\b"),
}
SHARED_AREAS = re.compile(r"\b(?:hanh lang|sanh chinh|sanh tang|cua chinh|loi vao|bai xe|phong rac|"
                          r"thang may|toan toa)\b")
NAMED_AREAS = {"sanh chinh", "cua chinh", "loi vao", "toan toa"}
LANDMARK_NAMES = r"cua chinh|quay tiep tan|cong bao ve|bon hoa|chau cay"
EQUIPMENT_NAMES = (r"thang may|cua cuon|cua tu dong|cua so|chuong cua|quat hut|dieu hoa|may giat|"
                   r"tu dien|o cam|thung rac|chau rua|voi|van|gach|den|kinh|cong")
LOCATION_DETAILS = {
    "room": re.compile(r"\b(?:phong khach|phong ngu|nha tam|nha ve sinh|bep|ban cong)\b"),
    "landmark": re.compile(rf"\b(?:{LANDMARK_NAMES})\b"),
    "origin": re.compile(rf"\btu (?:vi tri )?({LANDMARK_NAMES}|{EQUIPMENT_NAMES})\b"),
    "wing": re.compile(r"\b(?:phia|huong|canh) (dong|tay|nam|bac)\b"),
    "water_line": re.compile(r"\bnuoc (nong|lanh)\b"),
}
EQUIPMENT = re.compile(rf"\b(?:{EQUIPMENT_NAMES})\b")
SYMPTOMS = re.compile(r"\b(?:mat dien|mat nuoc|mat den|ro nuoc|ngap nuoc|tham nuoc|nuoc dong|mui khet|"
                      r"mui hoi|tieng on|nhap nhay|khong dong|khong keu|khong phan hoi|mo cham|"
                      r"ngung quay|ket|vet nut|nut vo)\b")


@dataclass(frozen=True)
class IncidentFeatures:
    terms: set[str]
    positions: dict[str, set[str]]
    shared_areas: set[str]
    equipment: set[str]
    symptoms: set[str]


def can_mark_as_duplicate(session, record):
    if record.status not in DUPLICATE_SOURCE_STATES:
        return False
    return not session.scalar(select(WorkOrder.id).where(
        WorkOrder.service_request_id == record.id,
        WorkOrder.tenant_id == record.tenant_id, WorkOrder.site_id == record.site_id,
        WorkOrder.building_id == record.building_id,
    ).limit(1))


def has_duplicate_children(session, context, source):
    return bool(session.scalar(select(ServiceRequest.id).where(
        *context.scope_conditions(ServiceRequest), ServiceRequest.building_id == source.building_id,
        ServiceRequest.linked_request_id == source.id, ServiceRequest.link_type == "DUPLICATE",
    ).limit(1)))


def _position_label(value: str) -> str:
    if value in WRITTEN_NUMBERS:
        return WRITTEN_NUMBERS[value]
    prefix = value.rstrip("0123456789").rstrip("-")
    digits = value[len(prefix):].lstrip("-")
    return f"{prefix}-{int(digits)}" if prefix else str(int(digits))


def incident_features(title: str, description: str) -> IncidentFeatures:
    content = fold(CONTACT_DETAILS.sub(" ", f"{title} {description}"))
    content = re.sub(r"\s+", " ", content)
    for pattern, replacement in PHRASES:
        content = pattern.sub(replacement, content)
    positions = {name: {_position_label(value) for value in pattern.findall(content)}
                 for name, pattern in NUMBERED_FEATURES.items()}
    positions["level"] = positions.pop("floor") | {f"b{label}" for label in positions.pop("basement")}
    positions.update({name: set(pattern.findall(content)) for name, pattern in LOCATION_DETAILS.items()})
    return IncidentFeatures(
        terms=set(WORDS.findall(content)) - STOP_TERMS - GENERIC_TERMS,
        positions=positions, shared_areas=set(SHARED_AREAS.findall(content)),
        equipment=set(EQUIPMENT.findall(content)), symptoms=set(SYMPTOMS.findall(content)),
    )


def _conflict(left: set[str], right: set[str]) -> bool:
    return bool(left and right and left.isdisjoint(right))


def match_incidents(source: IncidentFeatures, candidate: IncidentFeatures, same_unit: bool):
    if any(_conflict(values, candidate.positions[name]) for name, values in source.positions.items()):
        return None
    if (_conflict(source.equipment, candidate.equipment) or _conflict(source.symptoms, candidate.symptoms)
            or _conflict(source.shared_areas, candidate.shared_areas)):
        return None
    shared_areas = source.shared_areas & candidate.shared_areas
    shared_position = any(source.positions[name] & candidate.positions[name] for name in ("level", "lift"))
    common_area = bool(shared_areas & NAMED_AREAS or (shared_areas and shared_position))
    if not same_unit and not common_area:
        return None
    overlap = source.terms & candidate.terms
    if len(overlap) < 2:
        return None
    score = len(overlap) / sqrt(len(source.terms) * len(candidate.terms))
    corroborated = bool(source.symptoms & candidate.symptoms and (common_area or source.equipment & candidate.equipment))
    if score < (0.45 if corroborated else 0.65):
        return None
    if corroborated:
        score += (1 - score) * 0.15
    return score, ["SIMILAR_DESCRIPTION", "SAME_UNIT" if same_unit else "SAME_REPORTED_AREA"]


def ranked_suggestions(session, context, source, now):
    if (source.linked_request_id is not None or not can_mark_as_duplicate(session, source)
            or has_duplicate_children(session, context, source)):
        return []
    department = extract_routing(source)["routing_department"]
    route = routing_department_expr()
    compatible = or_(route.is_(None), route.not_in(ROUTING_DEPARTMENTS), route == department) if department else True
    candidates = session.execute(select(
        ServiceRequest.id, ServiceRequest.version, ServiceRequest.code, ServiceRequest.title,
        ServiceRequest.description, ServiceRequest.created_at, ServiceRequest.status, ServiceRequest.unit_id,
    ).where(
        *context.scope_conditions(ServiceRequest), ServiceRequest.building_id == source.building_id,
        ServiceRequest.category_id == source.category_id, ServiceRequest.id != source.id,
        ServiceRequest.linked_request_id.is_(None), ServiceRequest.status.in_(OPEN_REQUEST_STATES),
        compatible,
        ServiceRequest.created_at >= now - timedelta(hours=48), ServiceRequest.created_at <= now,
    ).execution_options(yield_per=200))
    source_features = incident_features(source.title, source.description)

    def matches():
        for row in candidates:
            same_unit = source.unit_id is not None and source.unit_id == row.unit_id
            match = match_incidents(source_features, incident_features(row.title, row.description), same_unit)
            if match:
                score, reasons = match
                yield score, DuplicateSuggestion(id=row.id, version=row.version, code=row.code,
                    title=CONTACT_DETAILS.sub(CONTACT_REDACTION, row.title),
                    created_at=row.created_at, status=row.status, reason_codes=reasons)

    return [item for _, item in nsmallest(5, matches(),
            key=lambda pair: (-pair[0], -pair[1].created_at.timestamp(), pair[1].id))]
