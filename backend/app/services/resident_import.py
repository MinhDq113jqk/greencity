"""Batched validation and atomic apply for bulk resident/owner CSV import runs."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.core.policy import UserContext
from app.models.billing import BillingAccount
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.unit import Unit
from app.schemas.import_run import ImportRowIssue
from app.schemas.resident_registration import validate_identity_number
from app.services.person_contacts import EMAIL_PATTERN, PHONE_PATTERN, identity_digest, mask_email, mask_phone
from app.services.property import person_families_batch, resolve_canonical_persons

ALLOWED_RELATIONS = frozenset({"owner", "tenant", "family_member"})
ALLOWED_ENTITIES = frozenset({"INDIVIDUAL", "ORGANIZATION"})
ALLOWED_ID_TYPES = frozenset({"CCCD", "PASSPORT", "BIRTH_CERT", "TAX_ID", "OTHER"})
ALLOWED_RESIDENCIES = frozenset({"TEMPORARY", "PERMANENT", "UNSPECIFIED"})
TRUTHY = frozenset({"1", "true", "yes", "y", "co", "có"})
FALSY = frozenset({"0", "false", "no", "n", "khong", "không"})


@dataclass(frozen=True)
class ResidentCandidate:
    row_number: int
    unit_id: UUID
    unit_number: str
    full_name: str
    relationship_type: str
    ownership_ratio: Decimal | None
    phone: str
    phone_masked: str
    email: str | None
    email_masked: str
    entity_type: str
    birth_date: date | None
    identity_type: str | None
    identity_hash: str | None
    identity_suffix: str | None
    nationality: str | None
    residency_type: str | None
    emergency_contact: str | None
    valid_from: date
    open_billing_account: bool
    existing_person_id: UUID | None = None


def _issue(code: str, column: str | None, message: str) -> ImportRowIssue:
    return ImportRowIssue(code=code, column=column, message=message)


def _cell(row_values: dict[str, str], mapping: dict[str, str], field: str) -> str:
    header = mapping.get(field)
    if not header:
        return ""
    return row_values.get(header, "").strip()


def _parse_iso_date(raw: str, column: str, *, require_past_birth: bool = False) -> tuple[date | None, ImportRowIssue | None]:
    if not raw:
        return None, None
    try:
        parsed = date.fromisoformat(raw)
    except ValueError:
        return None, _issue("ERR-IMPORT-ROW", column, "Ngày phải có định dạng YYYY-MM-DD.")
    if require_past_birth and not date(1900, 1, 1) <= parsed < date.today():
        return None, _issue("ERR-IMPORT-ROW", column, "Ngày sinh nằm ngoài phạm vi hợp lệ.")
    return parsed, None


def _parse_bool(raw: str, column: str, default: bool = True) -> tuple[bool, ImportRowIssue | None]:
    if not raw:
        return default, None
    lowered = raw.lower()
    if lowered in TRUTHY:
        return True, None
    if lowered in FALSY:
        return False, None
    return default, _issue("ERR-IMPORT-ROW", column, "Giá trị chỉ chấp nhận true/false hoặc 1/0.")


def evaluate_resident_rows(
    session: Session,
    context: UserContext,
    parsed,
    mapping: dict[str, str],
    building: Building,
    auth_secret: str,
    row_result_cls,
):
    units_by_number = {
        u.unit_number.upper(): u
        for u in session.scalars(select(Unit).where(Unit.building_id == building.id))
    }
    today = date.today()
    active_rels = session.scalars(
        select(UnitPersonRelationship).where(
            UnitPersonRelationship.tenant_id == context.tenant_id,
            UnitPersonRelationship.building_id == building.id,
            or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
        )
    ).all()
    units_with_active_owner = {r.unit_id for r in active_rels if r.relationship_type == "owner"}
    active_rel_keys = {(r.unit_id, r.person_id, r.relationship_type) for r in active_rels}

    # Pass 1: per-row validation & identity hashing (never storing raw identity_number in issues).
    staged: list[tuple[int, list[ImportRowIssue], ResidentCandidate | None]] = []
    batch_identity_hashes: set[str] = set()

    for row in parsed.rows:
        if row.structural_issue is not None:
            staged.append((row.row_number, [row.structural_issue], None))
            continue

        issues: list[ImportRowIssue] = []
        raw_unit = _cell(row.values, mapping, "unit_number")
        unit_key = raw_unit.upper()
        unit = units_by_number.get(unit_key)
        if not raw_unit or unit is None:
            issues.append(_issue("ERR-UNIT-NOT-FOUND", "unit_number", "Mã căn hộ không tồn tại trong tòa nhà đang chọn."))

        full_name = " ".join(_cell(row.values, mapping, "full_name").split())
        if not 3 <= len(full_name) <= 200:
            issues.append(_issue("ERR-IMPORT-ROW", "full_name", "Họ tên phải dài từ 3 đến 200 ký tự."))

        raw_rel = _cell(row.values, mapping, "relationship_type")
        rel_type = raw_rel.lower()
        if rel_type not in ALLOWED_RELATIONS:
            issues.append(_issue("ERR-IMPORT-ROW", "relationship_type", "Quan hệ chỉ chấp nhận owner, tenant hoặc family_member."))
        elif raw_rel != rel_type:
            issues.append(_issue("WARN-NORMALIZED", "relationship_type", "Quan hệ cư trú đã được chuẩn hóa."))

        phone = _cell(row.values, mapping, "phone")
        if not phone or not PHONE_PATTERN.fullmatch(phone):
            issues.append(_issue("ERR-IMPORT-ROW", "phone", "Số điện thoại không hợp lệ."))

        email_raw = _cell(row.values, mapping, "email")
        email: str | None = None
        if email_raw:
            if not EMAIL_PATTERN.fullmatch(email_raw) or len(email_raw) > 254:
                issues.append(_issue("ERR-IMPORT-ROW", "email", "Địa chỉ thư điện tử không hợp lệ."))
            else:
                email = email_raw.lower()

        raw_entity = _cell(row.values, mapping, "entity_type")
        entity_type = raw_entity.upper() if raw_entity else "INDIVIDUAL"
        if entity_type not in ALLOWED_ENTITIES:
            issues.append(_issue("ERR-IMPORT-ROW", "entity_type", "Loại chủ thể chỉ chấp nhận INDIVIDUAL hoặc ORGANIZATION."))

        birth_date, birth_issue = _parse_iso_date(_cell(row.values, mapping, "birth_date"), "birth_date", require_past_birth=True)
        if birth_issue:
            issues.append(birth_issue)

        raw_id_type = _cell(row.values, mapping, "identity_type").upper()
        raw_id_number = _cell(row.values, mapping, "identity_number")
        id_type: str | None = raw_id_type or None
        id_hash: str | None = None
        id_suffix: str | None = None
        if id_type is not None and id_type not in ALLOWED_ID_TYPES:
            issues.append(_issue("ERR-IMPORT-ROW", "identity_type", "Loại giấy tờ định danh không hợp lệ."))
            id_type = None
        if raw_id_number:
            effective_id_type = id_type or ("TAX_ID" if entity_type == "ORGANIZATION" else "CCCD")
            try:
                normalized_id = validate_identity_number(effective_id_type, raw_id_number)
                id_type = effective_id_type
                id_hash, id_suffix = identity_digest(auth_secret, context.tenant_id, effective_id_type, normalized_id)
                batch_identity_hashes.add(id_hash)
            except ValueError as exc:
                issues.append(_issue("ERR-IMPORT-ROW", "identity_number", str(exc)))

        nationality = _cell(row.values, mapping, "nationality") or None
        if nationality is not None and not 2 <= len(nationality) <= 80:
            issues.append(_issue("ERR-IMPORT-ROW", "nationality", "Quốc tịch cần dài từ 2 đến 80 ký tự."))

        raw_residency = _cell(row.values, mapping, "residency_type").upper()
        residency_type = raw_residency or None
        if residency_type is not None and residency_type not in ALLOWED_RESIDENCIES:
            issues.append(_issue("ERR-IMPORT-ROW", "residency_type", "Tình trạng cư trú chỉ chấp nhận TEMPORARY, PERMANENT hoặc UNSPECIFIED."))

        emergency_contact = _cell(row.values, mapping, "emergency_contact") or None
        if emergency_contact is not None and not 3 <= len(emergency_contact) <= 200:
            issues.append(_issue("ERR-IMPORT-ROW", "emergency_contact", "Liên hệ khẩn cấp cần dài từ 3 đến 200 ký tự."))

        valid_from_parsed, vf_issue = _parse_iso_date(_cell(row.values, mapping, "valid_from"), "valid_from")
        if vf_issue:
            issues.append(vf_issue)
        valid_from = valid_from_parsed or today

        open_ba, ba_issue = _parse_bool(_cell(row.values, mapping, "open_billing_account"), "open_billing_account", default=True)
        if ba_issue:
            issues.append(ba_issue)

        raw_ratio = _cell(row.values, mapping, "ownership_ratio")
        ownership_ratio: Decimal | None = None
        if rel_type == "owner":
            if not raw_ratio:
                ownership_ratio = Decimal("1.0000")
            else:
                try:
                    parsed_ratio = Decimal(raw_ratio)
                    if not parsed_ratio.is_finite() or not Decimal("0") < parsed_ratio <= Decimal("1") or parsed_ratio != parsed_ratio.quantize(Decimal("0.0001")):
                        raise ValueError("invalid")
                    ownership_ratio = parsed_ratio.quantize(Decimal("0.0001"))
                except (InvalidOperation, ValueError):
                    issues.append(_issue("ERR-IMPORT-ROW", "ownership_ratio", "Tỷ lệ sở hữu phải nằm trong (0, 1] và tối đa 4 chữ số thập phân."))
        elif raw_ratio:
            issues.append(_issue("ERR-IMPORT-ROW", "ownership_ratio", "Chỉ chủ sở hữu (owner) mới có tỷ lệ sở hữu."))

        if any(issue.code.startswith("ERR-") for issue in issues):
            staged.append((row.row_number, issues, None))
            continue

        candidate = ResidentCandidate(
            row_number=row.row_number,
            unit_id=unit.id,
            unit_number=unit.unit_number,
            full_name=full_name,
            relationship_type=rel_type,
            ownership_ratio=ownership_ratio,
            phone=phone,
            phone_masked=mask_phone(phone),
            email=email,
            email_masked=mask_email(email) if email else "",
            entity_type=entity_type,
            birth_date=birth_date,
            identity_type=id_type,
            identity_hash=id_hash,
            identity_suffix=id_suffix,
            nationality=nationality,
            residency_type=residency_type,
            emergency_contact=emergency_contact,
            valid_from=valid_from,
            open_billing_account=open_ba,
        )
        staged.append((row.row_number, issues, candidate))

    # Batched & chunked identity lookup against DB (O(batch_hashes), zero N+1),
    # resolving any merged PersonMerge chains to the active canonical target_person_id.
    existing_by_hash: dict[str, UUID] = {}
    matched_families: dict[UUID, set[UUID]] = {}
    if batch_identity_hashes:
        raw_by_hash: dict[str, UUID] = {}
        hash_list = list(batch_identity_hashes)
        for offset in range(0, len(hash_list), 500):
            chunk = hash_list[offset:offset + 500]
            for h, pid in session.execute(
                select(Person.identity_hash, Person.id)
                .where(Person.tenant_id == context.tenant_id, Person.identity_hash.in_(chunk))
                .order_by(Person.created_at.desc(), Person.id)
            ).all():
                if h and h not in raw_by_hash:
                    raw_by_hash[h] = pid
        if raw_by_hash:
            canonical_map = resolve_canonical_persons(session, context.tenant_id, set(raw_by_hash.values()))
            existing_by_hash = {h: canonical_map.get(pid, pid) for h, pid in raw_by_hash.items()}
            matched_families = person_families_batch(session, context.tenant_id, set(existing_by_hash.values()))

    # Pass 2: cross-row deduplication, existing-owner skip, and per-unit ownership ratio sum == 1.0000 check.
    intermediate: list[tuple[int, str, list[ImportRowIssue], ResidentCandidate | None]] = []
    seen_batch_rels: set[tuple[UUID, str, str]] = set()
    owner_indices_by_unit: dict[UUID, list[int]] = defaultdict(list)

    for row_number, issues, candidate in staged:
        if candidate is None:
            intermediate.append((row_number, "ERROR", issues, None))
            continue

        existing_pid = existing_by_hash.get(candidate.identity_hash) if candidate.identity_hash else None
        if existing_pid is not None:
            candidate = ResidentCandidate(**{**candidate.__dict__, "existing_person_id": existing_pid})
            issues.append(_issue("WARN-EXISTING-PERSON", "identity_number", "Khớp hồ sơ cá nhân theo số định danh; sẽ liên kết hồ sơ hiện có."))

        if candidate.relationship_type == "owner" and candidate.unit_id in units_with_active_owner:
            intermediate.append((
                row_number,
                "SKIPPED",
                [_issue("WARN-OWNER-EXISTS", "unit_number", "Căn hộ đã có chủ sở hữu; bỏ qua để tránh ghi đè (dùng hồ sơ chuyển nhượng).")],
                None,
            ))
            continue

        if existing_pid is not None:
            family_ids = matched_families.get(existing_pid, {existing_pid})
            if any((candidate.unit_id, fid, candidate.relationship_type) in active_rel_keys for fid in family_ids):
                intermediate.append((
                    row_number,
                    "SKIPPED",
                    [_issue("WARN-DUPLICATE-RELATION", "unit_number", "Quan hệ cư trú này đã tồn tại và đang hiệu lực.")],
                    None,
                ))
                continue

        person_batch_key = f"id:{candidate.identity_hash}" if candidate.identity_hash else f"row:{row_number}"
        batch_rel_key = (candidate.unit_id, person_batch_key, candidate.relationship_type)
        if batch_rel_key in seen_batch_rels:
            intermediate.append((
                row_number,
                "SKIPPED",
                [_issue("WARN-DUPLICATE-RELATION", "unit_number", "Quan hệ cư trú bị trùng trong cùng tệp CSV.")],
                None,
            ))
            continue
        seen_batch_rels.add(batch_rel_key)

        idx = len(intermediate)
        status = "WARNING" if issues else "VALIDATED"
        intermediate.append((row_number, status, issues, candidate))
        if candidate.relationship_type == "owner":
            owner_indices_by_unit[candidate.unit_id].append(idx)

    # Verify ownership ratio totals == 1.0000 for each newly onboarded owner unit in the batch.
    for unit_id, indices in owner_indices_by_unit.items():
        total_ratio = sum((intermediate[i][3].ownership_ratio for i in indices), Decimal("0"))
        if total_ratio != Decimal("1"):
            for i in indices:
                rn, _, row_issues, _ = intermediate[i]
                row_issues = list(row_issues) + [
                    _issue("ERR-OWNERSHIP-SUM", "ownership_ratio", "Tổng tỷ lệ sở hữu ban đầu cho căn hộ phải đúng bằng 1.0000 (100%).")
                ]
                intermediate[i] = (rn, "ERROR", row_issues, None)

    return [
        row_result_cls(row_number, status, tuple(issues), candidate)
        for row_number, status, issues, candidate in intermediate
    ]


def apply_resident_rows(
    session: Session,
    context: UserContext,
    building: Building,
    results,
    row_result_cls,
):
    candidates = [r.candidate for r in results if r.candidate is not None]
    if not candidates:
        return results

    existing_ba_units = set(
        session.scalars(select(BillingAccount.unit_id).where(BillingAccount.building_id == building.id))
    )
    taken_ba_numbers = set(
        session.scalars(select(BillingAccount.account_number).where(BillingAccount.site_id == building.site_id))
    )

    created_by_hash: dict[str, Person] = {}
    new_people_by_row: dict[int, Person] = {}

    for cand in candidates:
        if cand.existing_person_id is not None:
            continue
        if cand.identity_hash and cand.identity_hash in created_by_hash:
            new_people_by_row[cand.row_number] = created_by_hash[cand.identity_hash]
            continue
        person = Person(
            tenant_id=context.tenant_id,
            full_name=cand.full_name,
            phone=cand.phone,
            phone_masked=cand.phone_masked,
            email=cand.email,
            email_masked=cand.email_masked,
            entity_type=cand.entity_type,
            birth_date=cand.birth_date,
            identity_type=cand.identity_type,
            identity_hash=cand.identity_hash,
            identity_suffix=cand.identity_suffix,
            nationality=cand.nationality,
            residency_type=cand.residency_type,
            emergency_contact=cand.emergency_contact,
        )
        session.add(person)
        new_people_by_row[cand.row_number] = person
        if cand.identity_hash:
            created_by_hash[cand.identity_hash] = person

    session.flush()

    owner_ba_pending: dict[UUID, tuple[str, date]] = {}
    for cand in candidates:
        person_id = cand.existing_person_id or new_people_by_row[cand.row_number].id
        session.add(UnitPersonRelationship(
            tenant_id=context.tenant_id,
            site_id=building.site_id,
            building_id=building.id,
            unit_id=cand.unit_id,
            person_id=person_id,
            relationship_type=cand.relationship_type,
            ownership_ratio=cand.ownership_ratio,
            valid_from=cand.valid_from,
            valid_to=None,
        ))
        can_open_ba = bool({"admin", "director", "accountant"}.intersection(context.roles))
        if can_open_ba and cand.relationship_type == "owner" and cand.open_billing_account and cand.unit_id not in existing_ba_units:
            owner_ba_pending.setdefault(cand.unit_id, (cand.unit_number, cand.valid_from))

    for unit_id, (unit_number, opened_on) in owner_ba_pending.items():
        base_number = f"BA-{building.code}-{unit_number}"[:80]
        account_number = base_number if base_number not in taken_ba_numbers else f"{base_number[:73]}-{str(unit_id)[:6].upper()}"
        taken_ba_numbers.add(account_number)
        session.add(BillingAccount(
            tenant_id=context.tenant_id,
            site_id=building.site_id,
            building_id=building.id,
            unit_id=unit_id,
            account_number=account_number,
            status="ACTIVE",
            opened_on=opened_on,
            version=1,
        ))

    session.flush()
    return [
        row_result_cls(result.row_number, "IMPORTED", result.issues, result.candidate)
        if result.candidate is not None else result
        for result in results
    ]
