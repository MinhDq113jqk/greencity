"""Scoped property history, independent identity records and spatial hierarchy."""
from collections import defaultdict
from datetime import date
from itertools import combinations
import hashlib
import re
import unicodedata
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import cast, exists, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship, normalize_person_name, normalize_person_phone
from app.models.property import LeaseContract, PersonMerge, PropertyNode, UnitProfileEpisode, UnitLocation
from app.models.resident_portal import LiabilityEpisode, PortalDossier, PortalDossierEvent
from app.models.site import Site
from app.models.unit import Unit
from app.schemas.property import NodeInput
from app.schemas.resident_portal import PortalAction, PortalInput
from app.schemas.resident_registration import validate_identity_number
from pydantic import Field, SecretStr, model_validator
from app.services.person_contacts import EMAIL_PATTERN, PHONE_PATTERN, contact_details, contact_updates, identity_digest, masked_contact_snapshot
from app.services.person_lookup import _person_places, identifier_condition, normalized_name, search_people
from app.services.property import person_family
from app.services.r2 import audit, idempotency_replay, remember_idempotency, require_version, validate_idempotency_key
from app.services.resident_portal import FINANCE, MANAGERS, command, resident, scope_values, scoped, staff_conditions, unit_for, view, visible_conditions

router = APIRouter(prefix='/portal/property',tags=['Property and leases'])
ROLES = (*MANAGERS,*FINANCE)


class PersonInput(PortalInput):
    full_name: str = Field(min_length=3,max_length=200)
    phone: str | None = Field(default=None, max_length=30)
    email: str | None = Field(default=None, max_length=254)
    phone_masked: str | None = Field(default=None, min_length=1, max_length=50)
    email_masked: str | None = Field(default=None, min_length=1, max_length=100)
    entity_type: Literal["INDIVIDUAL", "ORGANIZATION"] = "INDIVIDUAL"
    birth_date: date | None = None
    identity_type: Literal["CCCD", "PASSPORT", "BIRTH_CERT", "TAX_ID", "OTHER"] | None = None
    identity_number: SecretStr | None = Field(default=None, min_length=4, max_length=30)
    nationality: str | None = Field(default=None, min_length=2, max_length=80)
    residency_type: Literal["TEMPORARY", "PERMANENT", "UNSPECIFIED"] | None = None
    emergency_contact: str | None = Field(default=None, min_length=3, max_length=200)

    @model_validator(mode="after")
    def validate_contacts(self):
        if self.phone is None and self.phone_masked is None:
            raise ValueError("Cần nhập số điện thoại.")
        if self.phone is not None and not PHONE_PATTERN.fullmatch(self.phone):
            raise ValueError("Số điện thoại không hợp lệ.")
        if self.email is not None and not EMAIL_PATTERN.fullmatch(self.email):
            raise ValueError("Địa chỉ thư điện tử không hợp lệ.")
        if self.birth_date is not None and not date(1900, 1, 1) <= self.birth_date < date.today():
            raise ValueError("Ngày sinh không hợp lệ.")
        if self.identity_number is not None:
            if self.identity_type is None:
                self.identity_type = "TAX_ID" if self.entity_type == "ORGANIZATION" else "CCCD"
            validate_identity_number(self.identity_type, self.identity_number.get_secret_value())
        return self


def person_view(person: Person, masked: bool = True):
    base = view(person)
    if masked:
        return {**base, **masked_contact_snapshot(person)}
    return {**base, **contact_details(person)}


class PersonLookupInput(PortalInput):
    method: Literal["code", "phone", "email", "name", "identity"]
    value: str = Field(min_length=1, max_length=254)
    unit_id: UUID | None = None
    identity_type: Literal["CCCD", "PASSPORT", "TAX_ID", "BIRTH_CERT", "OTHER"] = "CCCD"
    page: int = Field(default=1, ge=1, le=1000)
    page_size: int = Field(default=5, ge=1, le=25)

    @model_validator(mode="after")
    def check_name_scope(self):
        if self.method == "name" and (self.unit_id is None or len(self.value) < 3):
            raise ValueError("Cần họ tên đầy đủ và căn hộ để tra cứu theo tên.")
        return self


@router.post("/persons/search")
def lookup_person(body: PersonLookupInput, request: Request,
                  context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*ROLES)
    with request.app.state.database.get_session() as session:
        return search_people(
            session,
            context,
            ROLES,
            body.method,
            body.value,
            body.unit_id,
            identity_type=body.identity_type,
            auth_secret=request.app.state.settings.auth_secret(),
            page=body.page,
            page_size=body.page_size,
        )


def _scoped_persons_query(context: UserContext):
    show_full_contacts = bool({'admin', 'director'}.intersection(context.roles))
    query = select(Person).where(Person.tenant_id == context.tenant_id)
    if not show_full_contacts:
        allowed = context.units_query().with_only_columns(Unit.id)
        associated = select(UnitPersonRelationship.person_id).where(UnitPersonRelationship.unit_id.in_(allowed))
        if 'cskh' in context.roles:
            places = _person_places(context.tenant_id)
            query = query.where(or_(Person.id.in_(associated), ~Person.id.in_(select(places.c.person_id))))
        else:
            query = query.where(Person.id.in_(associated))
    return query, show_full_contacts


@router.get('/persons')
def people(
    request: Request,
    q: str | None = Query(default=None, max_length=120),
    entity_type: Literal["INDIVIDUAL", "ORGANIZATION"] | None = None,
    residency_type: Literal["TEMPORARY", "PERMANENT", "UNSPECIFIED"] | None = None,
    has_unit: bool | None = None,
    include_units: bool = False,
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=50, ge=1, le=500),
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ROLES)
    with request.app.state.database.get_session() as session:
        query, show_full_contacts = _scoped_persons_query(context)
        today = date.today()
        if entity_type is not None:
            query = query.where(Person.entity_type == entity_type)
        if residency_type is not None:
            query = query.where(Person.residency_type == residency_type)
        if has_unit is not None:
            active_unit_exists = exists(
                select(UnitPersonRelationship.id).where(
                    UnitPersonRelationship.person_id == Person.id,
                    UnitPersonRelationship.tenant_id == context.tenant_id,
                    UnitPersonRelationship.valid_from <= today,
                    or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
                )
            )
            query = query.where(active_unit_exists if has_unit else ~active_unit_exists)
        if q and q.strip():
            stripped = q.strip()
            needle = stripped.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            norm_name = normalize_person_name(stripped)
            norm_needle = (norm_name or stripped.lower()).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            search_clauses = [
                Person.full_name_normalized.like(f"%{norm_needle}%", escape="\\"),
                Person.identity_suffix == stripped,
            ]
            if show_full_contacts:
                norm_phone = normalize_person_phone(stripped)
                if norm_phone:
                    search_clauses.append(Person.phone_normalized == norm_phone)
                search_clauses.extend((
                    Person.phone.ilike(f"%{needle}%", escape="\\"),
                    Person.email_normalized.like(f"%{needle.lower()}%", escape="\\"),
                ))
            query = query.where(or_(*search_clauses))
        total = session.scalar(select(func.count()).select_from(query.subquery())) or 0
        rows = session.scalars(
            query.order_by(Person.full_name, Person.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        ).all()
        units_by_person: dict[UUID, list[dict]] = defaultdict(list)
        if include_units and rows:
            person_ids = [p.id for p in rows]
            allowed_units = context.units_query().with_only_columns(Unit.id)
            for pid, uid, unit_number, building_id, building_name, rel_type, ratio in session.execute(
                select(
                    UnitPersonRelationship.person_id,
                    Unit.id,
                    Unit.unit_number,
                    Unit.building_id,
                    Building.name,
                    UnitPersonRelationship.relationship_type,
                    UnitPersonRelationship.ownership_ratio,
                )
                .select_from(UnitPersonRelationship)
                .join(Unit, Unit.id == UnitPersonRelationship.unit_id)
                .join(Building, Building.id == Unit.building_id)
                .where(
                    UnitPersonRelationship.tenant_id == context.tenant_id,
                    UnitPersonRelationship.person_id.in_(person_ids),
                    UnitPersonRelationship.unit_id.in_(allowed_units),
                    UnitPersonRelationship.valid_from <= today,
                    or_(UnitPersonRelationship.valid_to.is_(None), UnitPersonRelationship.valid_to > today),
                )
                .order_by(UnitPersonRelationship.person_id, Building.name, Unit.unit_number)
            ).all():
                if len(units_by_person[pid]) < 10:
                    units_by_person[pid].append({
                        'id': uid,
                        'unit_number': unit_number,
                        'building_id': building_id,
                        'building_name': building_name,
                        'relationship_type': rel_type,
                        'ownership_ratio': ratio,
                    })
        items = []
        for person in rows:
            entry = person_view(person, masked=not show_full_contacts)
            if include_units:
                entry['units'] = units_by_person.get(person.id, [])
            items.append(entry)
        return {
            'items': items,
            'page': page,
            'page_size': page_size,
            'total': total,
            'has_more': page * page_size < total,
        }


@router.post('/persons',status_code=201)
def create_person(body:PersonInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    context.assert_role(*MANAGERS)
    show_full_contacts = bool({'admin', 'director'}.intersection(context.roles))
    id_hash = None
    id_suffix = None
    if body.identity_number is not None:
        normalized_id = validate_identity_number(body.identity_type, body.identity_number.get_secret_value())
        id_hash, id_suffix = identity_digest(
            request.app.state.settings.auth_secret(), context.tenant_id, body.identity_type, normalized_id
        )
    payload = body.model_dump(mode='json', exclude_none=True, exclude={'identity_number'})
    if id_hash is not None:
        payload['identity_hash'] = id_hash
    with request.app.state.database.get_session() as session:
        validate_idempotency_key(key)
        session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(hashlib.sha256(f'{context.tenant_id}:{context.account_id}:person:{key}'.encode()).digest()[:8], 'big', signed=True))))
        replay=idempotency_replay(session,context,operation='property.person.create',key=key,payload=payload)
        if replay:
            person=session.scalar(select(Person).where(Person.id==replay.resource_id,Person.tenant_id==context.tenant_id))
            if person is None: raise scope_not_found()
            return person_view(person, masked=not show_full_contacts)
        if id_hash is not None:
            existing_id = session.scalar(select(Person.id).where(
                Person.tenant_id == context.tenant_id, Person.identity_hash == id_hash
            ).limit(1))
            if existing_id is not None:
                raise AppError('ERR-PERSON-DUPLICATE-IDENTITY', 'Số giấy tờ định danh đã tồn tại trên hồ sơ cá nhân khác.', 409)
        contacts = contact_updates(payload)
        contacts.setdefault('email_masked', '')
        duplicate_conditions = []
        if contacts.get('phone') and 8 <= len(re.sub(r'[^0-9]', '', contacts['phone'])) <= 15:
            duplicate_conditions.append(identifier_condition('phone', contacts['phone']))
        if contacts.get('email') and EMAIL_PATTERN.fullmatch(contacts['email']):
            duplicate_conditions.append(identifier_condition('email', contacts['email']))
        duplicate_contact_count = 0
        if duplicate_conditions:
            duplicate_contact_count = session.scalar(select(func.count(Person.id)).where(
                Person.tenant_id == context.tenant_id, or_(*duplicate_conditions)
            )) or 0
        person=Person(
            tenant_id=context.tenant_id,
            full_name=body.full_name,
            entity_type=body.entity_type,
            birth_date=body.birth_date,
            identity_type=body.identity_type,
            identity_hash=id_hash,
            identity_suffix=id_suffix,
            nationality=body.nationality,
            residency_type=body.residency_type,
            emergency_contact=body.emergency_contact,
            **contacts,
        )
        session.add(person);session.flush()
        audit(session,context,request,event_type='PersonCreated',action='create',resource_type='Person',resource_id=person.id,after={'full_name':person.full_name,'entity_type':person.entity_type,'identity_type':person.identity_type})
        remember_idempotency(session,context,operation='property.person.create',key=key,payload=payload,
            resource_type='Person',resource_id=person.id,response_status=201)
        session.commit()
        result = person_view(person, masked=not show_full_contacts)
        if duplicate_contact_count:
            result['duplicate_contact_count'] = duplicate_contact_count
        return result


@router.get('/duplicates')
def duplicates(
    request: Request,
    basis: Literal["IDENTITY", "PHONE", "NAME"] | None = None,
    page: int = Query(default=1, ge=1, le=1000),
    page_size: int = Query(default=50, ge=1, le=200),
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ROLES)
    with request.app.state.database.get_session() as session:
        base_query, _ = _scoped_persons_query(context)
        already_merged = select(PersonMerge.source_person_id).where(PersonMerge.tenant_id == context.tenant_id)
        scoped_ids = base_query.where(~Person.id.in_(already_merged)).with_only_columns(Person.id).subquery()

        def collect_pairs(group_expr, label, extra_filter, max_pairs):
            groups = session.scalars(
                select(group_expr.label("dup_key"))
                .select_from(Person)
                .where(Person.id.in_(select(scoped_ids.c.id)), *extra_filter)
                .group_by(group_expr)
                .having(func.count(Person.id) > 1)
                .order_by(func.count(Person.id).desc(), group_expr)
                .limit(max_pairs)
            ).all()
            if not groups:
                return []
            rows = session.execute(
                select(Person.id, Person.full_name, group_expr.label("dup_key"))
                .where(Person.id.in_(select(scoped_ids.c.id)), group_expr.in_(groups))
                .order_by(group_expr, Person.created_at, Person.id)
            ).all()
            grouped: dict = {}
            for pid, full_name, key in rows:
                grouped.setdefault(key, []).append((pid, full_name))
            found = []
            for key in groups:
                members = grouped.get(key, [])
                if len(members) < 2:
                    continue
                target_id, target_name = members[0]
                for source_id, _ in members[1:]:
                    found.append({
                        'source_person_id': source_id,
                        'target_person_id': target_id,
                        'name': target_name,
                        'basis': label,
                    })
                    if len(found) >= max_pairs:
                        return found
            return found

        needed = page * page_size + 1
        candidates: list[dict] = []
        seen_pairs: set[tuple[UUID, UUID]] = set()
        checks = []
        if basis in (None, "IDENTITY"):
            checks.append((Person.identity_hash, 'IDENTITY_HASH_MATCH_REQUIRES_EVIDENCE', [Person.identity_hash.is_not(None)]))
        if basis in (None, "PHONE"):
            checks.append((Person.phone_normalized, 'PHONE_MATCH_REQUIRES_EVIDENCE', [Person.phone_normalized.is_not(None)]))
        if basis in (None, "NAME"):
            checks.append((Person.full_name_normalized, 'NAME_MATCH_REQUIRES_EVIDENCE', [Person.full_name_normalized.is_not(None)]))

        for expr, label, extra_filter in checks:
            if len(candidates) >= needed:
                break
            for item in collect_pairs(expr, label, extra_filter, needed):
                pair = (item['source_person_id'], item['target_person_id'])
                if pair not in seen_pairs:
                    seen_pairs.add(pair)
                    candidates.append(item)
                    if len(candidates) >= needed:
                        break

        start = (page - 1) * page_size
        page_items = candidates[start:start + page_size]
        return {
            'items': page_items,
            'page': page,
            'page_size': page_size,
            'has_more': len(candidates) > start + page_size,
            'automatic_merge': False,
        }


def _person_invoice_history(session, context, unit_id, person_ids):
    identifiers = {str(identifier) for identifier in person_ids}
    snapshot = cast(BillingInvoice.responsibility_snapshot, JSONB)
    rows = session.execute(
        select(BillingInvoice, AccountingPeriod.period_key)
        .join(BillingAccount, BillingAccount.id == BillingInvoice.billing_account_id)
        .join(AccountingPeriod, AccountingPeriod.id == BillingInvoice.accounting_period_id)
        .where(*context.scope_conditions(BillingInvoice), BillingAccount.unit_id == unit_id,
               BillingInvoice.status.notin_(("DRAFT", "VOID")),
               or_(*(snapshot.contains({"episodes": [{"person_id": identifier}]}) for identifier in identifiers)))
        .order_by(AccountingPeriod.period_start.desc(), BillingInvoice.issued_on.desc(), BillingInvoice.id)
    ).all()
    items = []
    for invoice, period_key in rows:
        shared = any(not isinstance(episode, dict) or episode.get("person_id") not in identifiers
                     for episode in invoice.responsibility_snapshot["episodes"])
        items.append({
            "id": invoice.id, "invoice_number": invoice.invoice_number, "period": period_key,
            "issued_on": invoice.issued_on, "status": invoice.status, "shared_responsibility": shared,
            "outstanding_vnd": None if shared else invoice.outstanding_vnd,
        })
    return items


@router.get('/units/{unit_id}/history')
def unit_history(unit_id: UUID, request: Request, person_id: UUID | None = None,
                 context: UserContext = Depends(get_current_user_context)):
    if person_id is not None:
        context.assert_role(*ROLES)
    with request.app.state.database.get_session() as session:
        unit=unit_for(session,context,unit_id,roles=ROLES)
        resident_request = resident(context)
        if resident_request and context.resident_person_id is None:
            raise scope_not_found()
        history_person_id = context.resident_person_id if resident_request else person_id
        result={'unit':view(unit)}
        family = person_family(session, context.tenant_id, history_person_id) if history_person_id is not None else None
        for name,model in [('profiles',UnitProfileEpisode),('leases',LeaseContract),('liabilities',LiabilityEpisode),('relationships',UnitPersonRelationship)]:
            if resident_request and unit.id in context.resident_limited_unit_ids:
                permission = {LeaseContract: "documents", LiabilityEpisode: "finance"}.get(model)
                if permission and unit.id not in context.resident_units_for(permission):
                    result[name] = []
                    continue
            query = select(model).where(model.unit_id == unit.id, model.tenant_id == context.tenant_id)
            if family is not None and model is LeaseContract:
                query = query.where(or_(model.lessor_person_id.in_(family), model.lessee_person_id.in_(family)))
            elif family is not None and model is not UnitProfileEpisode:
                query = query.where(model.person_id.in_(family))
            result[name] = [view(row) for row in session.scalars(query.order_by(model.created_at))]
        dossier_query = select(PortalDossier).where(
            PortalDossier.unit_id == unit.id, *visible_conditions(context, PortalDossier, roles=ROLES))
        if family is not None:
            keys = ("target_person_id", "liable_person_id", "source_person_id")
            identifiers = [str(identifier) for identifier in family]
            dossier_query = dossier_query.where(or_(PortalDossier.person_id.in_(family), *(
                PortalDossier.data[key].as_string().in_(identifiers) for key in keys)))
        dossiers = session.scalars(dossier_query).all()
        result['dossiers']=[{'id':r.id,'kind':r.kind,'status':r.status,'title':r.title} for r in dossiers]
        result['events']=[{'id':e.id,'dossier_id':e.dossier_id,'action':e.action,'message':e.message,'created_at':e.created_at}
            for e in session.scalars(select(PortalDossierEvent).where(PortalDossierEvent.dossier_id.in_([r.id for r in dossiers])).order_by(PortalDossierEvent.created_at))]
        if person_id is not None and context.matching_grants(frozenset(FINANCE), unit.building_id):
            result["invoices"] = _person_invoice_history(session, context, unit.id, family)
        return result


@router.get('/leases')
def leases(
    request: Request,
    unit_id: UUID | None = None,
    status: str | None = None,
    q: str | None = Query(default=None, max_length=120),
    page: int = Query(default=1, ge=1, le=10000),
    page_size: int = Query(default=50, ge=1, le=200),
    context: UserContext = Depends(get_current_user_context),
):
    with request.app.state.database.get_session() as session:
        conditions = list(visible_conditions(context, LeaseContract, roles=ROLES, own=False))
        if resident(context):
            limited = set(context.resident_limited_unit_ids) - set(context.resident_units_for("documents"))
            if limited:
                conditions.append(LeaseContract.unit_id.not_in(limited))
        if unit_id:
            unit_for(session, context, unit_id, roles=ROLES)
            conditions.append(LeaseContract.unit_id == unit_id)
        if status:
            conditions.append(LeaseContract.status == status)
        if q and q.strip():
            needle = q.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            conditions.append(LeaseContract.reference.ilike(f"%{needle}%", escape="\\"))
        total = session.scalar(select(func.count(LeaseContract.id)).where(*conditions)) or 0
        rows = session.scalars(
            select(LeaseContract)
            .where(*conditions)
            .order_by(LeaseContract.valid_from.desc(), LeaseContract.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return {
            'items': [view(r) for r in rows],
            'page': page,
            'page_size': page_size,
            'total': total,
            'has_more': page * page_size < total,
        }


@router.get('/nodes')
def nodes(request:Request,context:UserContext=Depends(get_current_user_context)):
    context.assert_role(*MANAGERS)
    with request.app.state.database.get_session() as session:
        return {'items':[view(r) for r in session.scalars(select(PropertyNode).where(
            *context.scope_conditions(PropertyNode), or_(PropertyNode.kind == 'ZONE', *staff_conditions(context,PropertyNode,MANAGERS))).order_by(PropertyNode.code))]}


@router.get("/nodes/search")
def search_nodes(request: Request, value: str = Query(min_length=1, max_length=200),
                 building_id: UUID | None = None,
                 kind: Literal["ZONE", "FLOOR", "COMMON_AREA", "COMMERCIAL_SPACE"] | None = None,
                 active_only: bool = False,
                 context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*MANAGERS)
    query = select(PropertyNode, Building.name.label("building_name")).outerjoin(
        Building, Building.id == PropertyNode.building_id).where(
        *context.scope_conditions(PropertyNode),
        or_(PropertyNode.kind == "ZONE", *staff_conditions(context, PropertyNode, MANAGERS)),
        or_(func.lower(PropertyNode.code) == value.strip().lower(),
            normalized_name(PropertyNode.name) == " ".join(value.lower().split())),
    )
    if building_id is not None:
        context.assert_building_role(building_id, *MANAGERS)
        query = query.where(PropertyNode.building_id == building_id)
    if kind is not None:
        query = query.where(PropertyNode.kind == kind)
    if active_only:
        query = query.where(PropertyNode.status == "ACTIVE")
    with request.app.state.database.get_session() as session:
        rows = session.execute(query.order_by(PropertyNode.code, PropertyNode.id).limit(6)).all()
        manage_zones = any(grant.role in ("admin", "director") and grant.building_id is None
                           for grant in context.role_grants)
        return {"items": [
            {"id": row.id, "code": row.code, "name": row.name, "kind": row.kind, "status": row.status,
             "version": row.version, "building_id": row.building_id, "building_name": building_name,
             "can_manage": row.kind != "ZONE" or manage_zones}
            for row, building_name in rows[:5]
        ], "has_more": len(rows) > 5}


@router.get('/buildings')
def spatial_buildings(
    request: Request,
    include_units: bool = True,
    building_id: UUID | None = None,
    unit_q: str | None = Query(default=None, max_length=50),
    unit_limit: int = Query(default=200, ge=1, le=500),
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*MANAGERS)
    with request.app.state.database.get_session() as session:
        buildings = session.scalars(select(Building).join(Site).where(Building.site_id == context.assert_active_site(), Site.tenant_id == context.tenant_id).order_by(Building.code)).all()
        buildings = [b for b in buildings if context.matching_grants(frozenset(MANAGERS), b.id)]
        allowed_ids = [b.id for b in buildings]
        if building_id is not None and building_id not in allowed_ids:
            raise scope_not_found()
        if not include_units:
            return {'items': [view(b) for b in buildings], 'units': [], 'units_total': 0, 'units_truncated': False}
        ids = [building_id] if building_id is not None else allowed_ids
        units_query = select(Unit).where(Unit.building_id.in_(ids)) if ids else select(Unit).where(False)
        if unit_q and unit_q.strip():
            needle = unit_q.strip().lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
            units_query = units_query.where(Unit.unit_number_normalized.like(f"%{needle}%", escape="\\"))
        units_total = session.scalar(select(func.count()).select_from(units_query.subquery())) or 0
        units = session.scalars(units_query.order_by(Unit.building_id, Unit.unit_number, Unit.id).limit(unit_limit)).all()
        unit_ids = [u.id for u in units]
        locations = (
            {
                l.unit_id: l.floor_node_id
                for l in session.scalars(select(UnitLocation).where(UnitLocation.unit_id.in_(unit_ids), *context.scope_conditions(UnitLocation)))
            }
            if unit_ids else {}
        )
        return {
            'items': [view(b) for b in buildings],
            'units': [{**view(u), 'floor_node_id': locations.get(u.id)} for u in units],
            'units_total': units_total,
            'units_truncated': units_total > len(units),
        }


@router.post('/nodes',status_code=201)
def create_node(body:NodeInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        context.assert_role(*MANAGERS)
        if body.kind == 'ZONE':
            context.assert_role('admin','director')
            if not any(g.role in ('admin', 'director') and g.building_id is None for g in context.role_grants):
                raise scope_not_found()
            if body.building_id or body.parent_id:
                raise AppError('ERR-PROPERTY-PARENT','Phân khu thuộc khu đô thị, không thuộc tòa/tầng.',422)
        session.scalar(select(Site).where(Site.id==context.assert_active_site(),Site.tenant_id==context.tenant_id).with_for_update())
        if body.kind!='ZONE':
            context.assert_building_role(body.building_id,*MANAGERS)
            building=session.scalar(select(Building).where(Building.id==body.building_id,Building.site_id==context.assert_active_site()))
            if building is None:raise scope_not_found()
            if building.status != 'ACTIVE':raise AppError('ERR-PROPERTY-PARENT','Tòa đã ngừng hiệu lực.',409)
        if body.parent_id:
            parent=session.scalar(select(PropertyNode).where(PropertyNode.id == body.parent_id, PropertyNode.site_id == context.assert_active_site(), PropertyNode.tenant_id == context.tenant_id)) if body.kind == 'FLOOR' else scoped(session,context,PropertyNode,body.parent_id,roles=MANAGERS)
            if parent is None: raise scope_not_found()
            required='ZONE' if body.kind=='FLOOR' else 'FLOOR'
            if parent.kind!=required or parent.status!='ACTIVE' or (parent.building_id is not None and parent.building_id!=body.building_id):
                raise AppError('ERR-PROPERTY-PARENT','Không gian cha không đúng loại/phạm vi hoặc đã ngừng hiệu lực.',409)
        if body.kind == 'FLOOR':
            if not building.zone_id or body.parent_id != building.zone_id:
                raise AppError('ERR-BUILDING-ZONE', 'Tòa cần được gán phân khu; tầng phải thuộc phân khu của tòa.', 409)
        elif body.kind not in {'ZONE','FLOOR'} and not body.parent_id:
            raise AppError('ERR-PROPERTY-PARENT','Không gian này cần tầng cha.',422)
        if session.scalar(select(PropertyNode.id).where(PropertyNode.site_id==context.assert_active_site(),PropertyNode.code==body.code)):
            raise AppError('ERR-PROPERTY-CODE','Mã không gian đã tồn tại; không tái sử dụng mã ngừng hiệu lực.',409)
        if body.kind=='FLOOR' and type(body.data.get('floor_number')) is not int:
            raise AppError('ERR-PROPERTY-DATA','Tầng cần số tầng nguyên.',422)
        row=PropertyNode(**scope_values(context,building_id=body.building_id),parent_id=body.parent_id,
            kind=body.kind,code=body.code,name=body.name,data=body.data)
        session.add(row);return row,'profile'
    return command(request,context,key,'property.node.create',body.model_dump(mode='json'),execute)


@router.post('/nodes/{identifier}/actions')
def node_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        row=scoped(session,context,PropertyNode,identifier,lock=True)
        require_version(row.version,body.expected_version)
        if body.action == 'RENAME':
            name = body.data.get('name')
            if not isinstance(name, str) or not 2 <= len(name.strip()) <= 200:
                raise AppError('ERR-PROPERTY-NAME', 'Tên không gian cần 2–200 ký tự.', 422)
            row.name = name.strip(); row.version += 1; return row, 'profile'
        if body.action not in {'ACTIVATE','DEACTIVATE'}:raise AppError('ERR-STATE-TRANSITION','Thao tác không gian không hợp lệ.',409)
        if body.action=='DEACTIVATE' and session.scalar(select(PropertyNode.id).where(PropertyNode.parent_id==row.id,PropertyNode.status=='ACTIVE').limit(1)):
            raise AppError('ERR-PROPERTY-CHILD','Cần xử lý không gian con đang hoạt động trước.',409)
        if body.action == 'DEACTIVATE' and row.kind == 'ZONE' and session.scalar(select(Building.id).where(Building.zone_id == row.id, Building.status == 'ACTIVE').limit(1)):
            raise AppError('ERR-PROPERTY-CHILD', 'Phân khu còn tòa nhà liên kết.', 409)
        if body.action=='DEACTIVATE' and session.scalar(select(Unit.id).join(UnitLocation,UnitLocation.unit_id==Unit.id)
            .where(UnitLocation.floor_node_id==row.id,Unit.status!='INACTIVE').limit(1)):
            raise AppError('ERR-PROPERTY-CHILD','Tầng còn căn đang hoạt động.',409)
        if body.action=='ACTIVATE' and row.parent_id:
            parent = session.scalar(select(PropertyNode).where(PropertyNode.id == row.parent_id, PropertyNode.site_id == row.site_id, PropertyNode.tenant_id == row.tenant_id)) if row.kind == 'FLOOR' else scoped(session,context,PropertyNode,row.parent_id)
            if parent is None: raise scope_not_found()
            if parent.status!='ACTIVE':raise AppError('ERR-PROPERTY-PARENT','Không gian cha chưa hoạt động.',409)
        if body.action == 'ACTIVATE' and row.building_id and session.get(Building, row.building_id).status != 'ACTIVE':
            raise AppError('ERR-PROPERTY-PARENT','Tòa đã ngừng hiệu lực.',409)
        row.status='ACTIVE' if body.action=='ACTIVATE' else 'INACTIVE';row.version+=1
        return row,'profile'
    return command(request,context,key,'property.node.action',{'id':str(identifier),**body.model_dump(mode='json')},execute)


class UnitInput(PortalInput):
    floor_node_id: UUID
    unit_number: str = Field(min_length=1, max_length=50, pattern=r'^[A-Z0-9][A-Z0-9._-]*$')
    area_m2: float = Field(gt=0, le=9999999999, allow_inf_nan=False)


@router.post('/units', status_code=201)
def create_unit(body: UnitInput, request: Request, context: UserContext=Depends(get_current_user_context), key: str=Header(...,alias='Idempotency-Key')):
    payload=body.model_dump(mode='json')
    with request.app.state.database.get_session() as session:
        validate_idempotency_key(key)
        node=scoped(session,context,PropertyNode,body.floor_node_id,lock=True)
        if node.kind != 'FLOOR' or node.status != 'ACTIVE':
            raise AppError('ERR-PROPERTY-PARENT','Cần tầng đang hoạt động trước khi tạo căn.',409)
        if session.get(Building, node.building_id).status != 'ACTIVE':
            raise AppError('ERR-PROPERTY-PARENT','Tòa đã ngừng hiệu lực.',409)
        replay=idempotency_replay(session,context,operation='property.unit.create',key=key,payload=payload)
        if replay: return view(unit_for(session,context,replay.resource_id))
        if session.scalar(select(Unit.id).where(Unit.building_id==node.building_id,Unit.unit_number==body.unit_number)):
            raise AppError('ERR-PROPERTY-CODE','Mã căn đã tồn tại và không được tái sử dụng.',409)
        unit=Unit(building_id=node.building_id,floor=node.data['floor_number'],
            unit_number=body.unit_number,area_m2=body.area_m2,status='vacant')
        session.add(unit);session.flush()
        session.add(UnitLocation(**scope_values(context, unit), floor_node_id=node.id))
        audit(session,context,request,event_type='UnitCreated',action='create',resource_type='Unit',resource_id=unit.id,building_id=unit.building_id,after={'floor_node_id':str(node.id)})
        remember_idempotency(session,context,operation='property.unit.create',key=key,payload=payload,resource_type='Unit',resource_id=unit.id,response_status=201)
        session.commit();return view(unit)
