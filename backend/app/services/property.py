"""Apply checked property dossiers without rewriting issued financial records."""
from datetime import date
from decimal import Decimal
from uuid import UUID
from sqlalchemy import Uuid, bindparam, func, or_, select, text, update
from sqlalchemy.dialects.postgresql import ARRAY
from app.core.exceptions import AppError
from app.core.policy import scope_not_found
from app.models.account import Account
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.property import LeaseContract, PersonMerge, UnitProfileEpisode
from app.models.resident_portal import LiabilityEpisode
from app.models.unit import Unit
from app.services.portal_finance import business_date
from app.services.resident_portal import scope_values

PROPERTY_KINDS = {'LEASE', 'LEASE_RENEW', 'LEASE_AMEND', 'LEASE_TERMINATE', 'LIABILITY_CHANGE',
    'UNIT_PROFILE', 'HANDOVER', 'UNIT_STATUS', 'PERSON_MERGE', 'INITIAL_OWNER'}


def renovation_permission(session,unit,operation):
    if unit.status!='UNDER_RENOVATION':return
    from app.models.resident_portal import PortalDossier
    active=session.scalar(select(PortalDossier).where(PortalDossier.unit_id==unit.id,
        PortalDossier.kind=='RENOVATION',PortalDossier.status=='IN_PROGRESS'))
    if active is None or operation not in active.data.get('allowed_operations',[]):
        raise AppError('ERR-RENOVATION-RESTRICTED','Căn đang thi công; nghiệp vụ chưa được BQL cho phép trong hồ sơ cải tạo.',409)


def person_families_batch(session, tenant_id, person_ids):
    roots = list(dict.fromkeys(pid for pid in person_ids if pid is not None))
    if not roots:
        return {}
    stmt = text(
        "WITH RECURSIVE fam(root_id, pid) AS ("
        "  SELECT r.id, r.id FROM unnest(:roots) AS r(id) "
        "  UNION "
        "  SELECT fam.root_id, "
        "    CASE WHEN pm.source_person_id = fam.pid THEN pm.target_person_id ELSE pm.source_person_id END "
        "  FROM greencity.person_merges pm "
        "  JOIN fam ON pm.tenant_id = :tenant_id "
        "    AND (pm.source_person_id = fam.pid OR pm.target_person_id = fam.pid)"
        ") "
        "SELECT root_id, pid FROM fam"
    ).bindparams(bindparam("roots", type_=ARRAY(Uuid)), bindparam("tenant_id", type_=Uuid))
    rows = session.execute(stmt, {"roots": roots, "tenant_id": tenant_id}).all()
    grouped = {root: {root} for root in roots}
    for root_id, pid in rows:
        grouped.setdefault(root_id, {root_id}).add(pid)
    return grouped


def person_family(session, tenant_id, person_id):
    return person_families_batch(session, tenant_id, [person_id]).get(person_id, {person_id})


def resolve_canonical_persons(session, tenant_id, person_ids):
    roots = list(dict.fromkeys(pid for pid in person_ids if pid is not None))
    if not roots:
        return {}
    stmt = text(
        "WITH RECURSIVE chain(root_id, pid, depth) AS ("
        "  SELECT r.id, r.id, 0 FROM unnest(:roots) AS r(id) "
        "  UNION ALL "
        "  SELECT chain.root_id, pm.target_person_id, chain.depth + 1 "
        "  FROM greencity.person_merges pm "
        "  JOIN chain ON pm.tenant_id = :tenant_id AND pm.source_person_id = chain.pid "
        "  WHERE chain.depth < 32"
        ") "
        "SELECT DISTINCT ON (root_id) root_id, pid "
        "FROM chain "
        "ORDER BY root_id, depth DESC"
    ).bindparams(bindparam("roots", type_=ARRAY(Uuid)), bindparam("tenant_id", type_=Uuid))
    rows = session.execute(stmt, {"roots": roots, "tenant_id": tenant_id}).all()
    resolved = {root: root for root in roots}
    for root_id, target_id in rows:
        resolved[root_id] = target_id
    return resolved


def resolve_person(session, tenant_id, value):
    try:
        identifier = UUID(str(value))
    except (TypeError, ValueError):
        raise AppError('ERR-PROPERTY-DATA', 'Cần mã hồ sơ người hợp lệ.', 422) from None
    person = session.scalar(select(Person).where(Person.id == identifier, Person.tenant_id == tenant_id))
    if person is None:
        raise scope_not_found()
    return person


def _assert_financial_date(session, row):
    posted = session.scalar(select(BillingInvoice.id).join(AccountingPeriod, AccountingPeriod.id == BillingInvoice.accounting_period_id)
        .join(BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id).where(
            BillingAccount.unit_id == row.unit_id, BillingInvoice.status.not_in(('DRAFT', 'VOID')),
            AccountingPeriod.period_end >= row.valid_from).limit(1))
    if posted:
        raise AppError('ERR-PROPERTY-POSTED-PERIOD', 'Ngày thay đổi ảnh hưởng hóa đơn đã phát hành; cần hồ sơ điều chỉnh tài chính riêng.', 409)


def set_profile(session, row, unit, data):
    if unit.status == 'UNDER_RENOVATION':
        raise AppError('ERR-RENOVATION-STATE', 'Cần nghiệm thu đợt cải tạo trước khi thay đổi hồ sơ căn.', 409)
    if set(data) & {'area_m2','net_area_m2','gross_area_m2'}:
        _assert_financial_date(session, row)
    episodes = session.scalars(select(UnitProfileEpisode).where(UnitProfileEpisode.unit_id == unit.id)
        .order_by(UnitProfileEpisode.valid_from).with_for_update()).all()
    if episodes and (episodes[-1].valid_from >= row.valid_from or episodes[-1].valid_to is not None):
        raise AppError('ERR-PROPERTY-HISTORY', 'Ngày thay đổi xung đột lịch sử căn đã xác nhận.', 409)
    prior = episodes[-1] if episodes else None
    if prior is None and row.valid_from > date.min and unit.area_m2 > 0:
        session.add(UnitProfileEpisode(**scope_values_from_row(row), valid_from=date.min, valid_to=row.valid_from,
            area_m2=Decimal(str(unit.area_m2)), use_purpose='Chưa xác minh', operating_status=unit.status,
            reason='LEGACY_BASELINE: giá trị được lưu trước điều chỉnh; chưa có lịch cũ.'))
    if prior:
        prior.valid_to = row.valid_from
        prior.version += 1
    values = dict(area_m2=Decimal(str(prior.area_m2 if prior else unit.area_m2)),
        net_area_m2=prior.net_area_m2 if prior else None, gross_area_m2=prior.gross_area_m2 if prior else None,
        use_purpose=prior.use_purpose if prior else 'Chưa xác minh', operating_status=prior.operating_status if prior else unit.status)
    values.update({k: v for k, v in data.items() if k in values})
    session.add(UnitProfileEpisode(**scope_values_from_row(row), dossier_id=row.id,
        valid_from=row.valid_from, valid_to=row.valid_to, reason=row.decision_reason or row.title, **values))
    if row.valid_to:
        restored = dict(area_m2=prior.area_m2 if prior else Decimal(str(unit.area_m2)),
            net_area_m2=prior.net_area_m2 if prior else None, gross_area_m2=prior.gross_area_m2 if prior else None,
            use_purpose=prior.use_purpose if prior else 'Chưa xác minh', operating_status=prior.operating_status if prior else unit.status)
        session.add(UnitProfileEpisode(**scope_values_from_row(row), dossier_id=row.id,
            valid_from=row.valid_to, valid_to=None, reason='Kết thúc thay đổi có thời hạn: ' + row.title, **restored))
    if row.valid_from <= business_date():
        unit.area_m2 = float(values['area_m2']); unit.status = values['operating_status']; unit.version += 1


def scope_values_from_row(row):
    return {k: getattr(row, k) for k in ('tenant_id','site_id','building_id','unit_id','account_id')}


def apply_property(session, context, row, unit):
    data = row.data
    if row.kind in {'LEASE','LEASE_RENEW','LEASE_AMEND','LEASE_TERMINATE'}:
        previous = None
        if row.kind != 'LEASE':
            previous = session.scalar(select(LeaseContract).where(LeaseContract.id == UUID(data['lease_id']),
                LeaseContract.unit_id == unit.id, LeaseContract.tenant_id == row.tenant_id).with_for_update())
            if previous is None:
                raise scope_not_found()
            if previous.status != 'ACTIVE' and not (row.kind == 'LEASE_RENEW' and previous.status == 'EXPIRED'):
                raise AppError('ERR-LEASE-STATE', 'Hợp đồng không còn hiệu lực để thay đổi.', 409)
        if row.kind == 'LEASE_TERMINATE':
            if not previous.valid_from < row.valid_from <= previous.valid_to:
                raise AppError('ERR-LEASE-DATE', 'Ngày thanh lý nằm ngoài hợp đồng.', 409)
            previous.status = 'TERMINATED'; previous.terminated_on = row.valid_from; previous.version += 1
            return
        if row.valid_to is None:
            raise AppError('ERR-LEASE-DATE', 'Hợp đồng cần ngày kết thúc.', 422)
        if previous:
            if row.kind == 'LEASE_RENEW' and row.valid_from != previous.valid_to:
                raise AppError('ERR-LEASE-DATE', 'Gia hạn bắt đầu tại ngày hợp đồng trước kết thúc.', 409)
            if row.kind == 'LEASE_AMEND' and not previous.valid_from < row.valid_from < previous.valid_to:
                raise AppError('ERR-LEASE-DATE', 'Phụ lục cần mốc mới trong khoảng hợp đồng.', 409)
            previous.status = 'SUPERSEDED'; previous.terminated_on = row.valid_from; previous.version += 1
            lessee = resolve_person(session, row.tenant_id, data.get('target_person_id', previous.lessee_person_id))
            lessor = previous.lessor_person_id
        else:
            lessee = resolve_person(session, row.tenant_id, data['target_person_id']); lessor = row.person_id
        if lessee.id == lessor:
            raise AppError('ERR-LEASE-PARTIES', 'Bên thuê cần khác bên cho thuê.', 422)
        overlap = session.scalar(select(LeaseContract.id).where(LeaseContract.unit_id == unit.id,
            LeaseContract.status == 'ACTIVE', LeaseContract.valid_from < row.valid_to,
            LeaseContract.valid_to > row.valid_from).limit(1))
        if overlap:
            raise AppError('ERR-LEASE-OVERLAP', 'Khoảng thuê chồng hợp đồng đang hiệu lực; cần giải quyết hồ sơ trước.', 409)
        session.add(LeaseContract(**scope_values_from_row(row), dossier_id=row.id,
            previous_id=previous.id if previous else None, lessor_person_id=lessor, lessee_person_id=lessee.id,
            reference=data['contract_reference'], terms=data.get('terms', {}), valid_from=row.valid_from, valid_to=row.valid_to))
    elif row.kind == 'LIABILITY_CHANGE':
        _assert_financial_date(session, row)
        payer = resolve_person(session, row.tenant_id, data['liable_person_id'])
        old = session.scalars(select(LiabilityEpisode).where(LiabilityEpisode.unit_id == unit.id,
            or_(LiabilityEpisode.valid_to.is_(None), LiabilityEpisode.valid_to > row.valid_from)).with_for_update()).all()
        if any(r.valid_from >= row.valid_from or r.valid_to is not None for r in old):
            raise AppError('ERR-LIABILITY-OVERLAP', 'Ngày thay người chịu phí chồng lịch đã xác nhận.', 409)
        for episode in old:
            episode.valid_to = row.valid_from
            episode.version += 1
        session.add(LiabilityEpisode(**scope_values_from_row(row), dossier_id=row.id, person_id=payer.id,
            valid_from=row.valid_from, valid_to=row.valid_to))
    elif row.kind in {'UNIT_PROFILE','HANDOVER','UNIT_STATUS'}:
        if row.kind == 'HANDOVER':
            data = {'operating_status': 'HANDED_OVER'}
        set_profile(session, row, unit, data)
    elif row.kind == 'INITIAL_OWNER':
        existing_owner = session.scalar(select(UnitPersonRelationship.id).where(
            UnitPersonRelationship.unit_id == unit.id,
            UnitPersonRelationship.tenant_id == row.tenant_id,
            UnitPersonRelationship.relationship_type == 'owner',
            or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > row.valid_from),
        ).limit(1))
        if existing_owner is not None:
            raise AppError('ERR-INITIAL-OWNER-EXISTS', 'Căn hộ đã có chủ sở hữu; hãy dùng hồ sơ chuyển nhượng.', 409)
        primary = resolve_person(session, row.tenant_id, row.person_id)
        shares = [(primary, Decimal(str(data.get('ownership_ratio', '1.0000'))))]
        seen = {primary.id}
        for item in data.get('co_owners', []):
            co_person = resolve_person(session, row.tenant_id, item['person_id'])
            if co_person.id in seen:
                raise AppError('ERR-OWNERSHIP', 'Danh sách chủ sở hữu không được trùng người.', 422)
            seen.add(co_person.id)
            shares.append((co_person, Decimal(str(item['ownership_ratio']))))
        if sum((ratio for _, ratio in shares), Decimal('0')) != Decimal('1'):
            raise AppError('ERR-OWNERSHIP', 'Tổng tỷ lệ sở hữu ban đầu phải bằng 1.0000 (100%).', 422)
        for owner_person, ratio in shares:
            session.add(UnitPersonRelationship(
                tenant_id=row.tenant_id, site_id=row.site_id, building_id=row.building_id,
                unit_id=unit.id, person_id=owner_person.id, relationship_type='owner',
                ownership_ratio=ratio, valid_from=row.valid_from, valid_to=None,
            ))
        profile_fields = {
            k: v for k, v in data.items()
            if k in {'area_m2', 'net_area_m2', 'gross_area_m2', 'use_purpose', 'operating_status'} and v is not None
        }
        if profile_fields:
            set_profile(session, row, unit, profile_fields)
        if data.get('open_billing_account', True):
            existing_ba = session.scalar(select(BillingAccount.id).where(
                BillingAccount.building_id == unit.building_id,
                BillingAccount.unit_id == unit.id,
            ).limit(1))
            if existing_ba is None:
                building = session.get(Building, unit.building_id)
                requested_number = data.get('billing_account_number')
                if requested_number:
                    taken = session.scalar(select(BillingAccount.id).where(
                        BillingAccount.site_id == row.site_id,
                        BillingAccount.account_number == requested_number,
                    ).limit(1))
                    if taken is not None:
                        raise AppError('ERR-BILLING-ACCOUNT-CONFLICT', 'Mã tài khoản tính phí đã tồn tại trong khu đô thị.', 409)
                    account_number = requested_number
                else:
                    base_number = f"BA-{building.code}-{unit.unit_number}"[:80]
                    taken = session.scalar(select(BillingAccount.id).where(
                        BillingAccount.site_id == row.site_id,
                        BillingAccount.account_number == base_number,
                    ).limit(1))
                    account_number = base_number if taken is None else f"{base_number[:73]}-{str(unit.id)[:6].upper()}"
                session.add(BillingAccount(
                    tenant_id=row.tenant_id, site_id=row.site_id, building_id=unit.building_id,
                    unit_id=unit.id, account_number=account_number, status='ACTIVE',
                    opened_on=row.valid_from, version=1,
                ))
    elif row.kind == 'PERSON_MERGE':
        context.assert_role('admin','director')
        session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(str(row.tenant_id).encode()[:8], 'big', signed=True))))
        source = resolve_person(session, row.tenant_id, data['source_person_id'])
        target = resolve_person(session, row.tenant_id, data['target_person_id'])
        family = person_family(session, row.tenant_id, source.id) | person_family(session, row.tenant_id, target.id)
        if source.id in person_family(session, row.tenant_id, target.id) or session.scalar(select(PersonMerge.id).where(PersonMerge.source_person_id == source.id)):
            raise AppError('ERR-PERSON-MERGE', 'Hai hồ sơ đã cùng một danh tính hợp nhất.', 409)
        # All relationships of both identities must be inside the approver's scope.
        unit_ids = set(session.scalars(select(UnitPersonRelationship.unit_id).where(
            UnitPersonRelationship.person_id.in_(family))))
        allowed = set(session.scalars(context.units_query().with_only_columns(Unit.id)))
        if not unit_ids or not unit_ids <= allowed:
            raise scope_not_found()
        session.add(PersonMerge(**scope_values_from_row(row), dossier_id=row.id, source_person_id=source.id,
            target_person_id=target.id, evidence_reference=data['evidence_reference']))
        # Current login identity changes; historical relationships and invoice snapshots stay linked to their original IDs.
        session.execute(update(Account).where(Account.tenant_id == row.tenant_id, Account.person_id == source.id).values(person_id=target.id))
