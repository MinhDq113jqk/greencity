"""Scoped property history, independent identity records and spatial hierarchy."""
from itertools import combinations
import hashlib
import unicodedata
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Query, Request
from sqlalchemy import cast, func, or_, select
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.exc import IntegrityError
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.billing import AccountingPeriod, BillingAccount, BillingInvoice
from app.models.building import Building
from app.models.person import Person, UnitPersonRelationship
from app.models.property import LeaseContract, PersonMerge, PropertyNode, UnitProfileEpisode, UnitLocation
from app.models.resident_portal import LiabilityEpisode, PortalDossier, PortalDossierEvent
from app.models.site import Site
from app.models.unit import Unit
from app.schemas.property import NodeInput
from app.schemas.resident_portal import PortalAction, PortalInput
from pydantic import Field, model_validator
from app.services.person_contacts import EMAIL_PATTERN, PHONE_PATTERN, contact_details, contact_updates, masked_contact_snapshot
from app.services.person_lookup import normalized_name, search_people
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

    @model_validator(mode="after")
    def validate_contacts(self):
        if self.phone is None and self.phone_masked is None:
            raise ValueError("Cần nhập số điện thoại.")
        if self.email is None and self.email_masked is None:
            raise ValueError("Cần nhập địa chỉ thư điện tử.")
        if self.phone is not None and not PHONE_PATTERN.fullmatch(self.phone):
            raise ValueError("Số điện thoại không hợp lệ.")
        if self.email is not None and not EMAIL_PATTERN.fullmatch(self.email):
            raise ValueError("Địa chỉ thư điện tử không hợp lệ.")
        return self


def person_view(person: Person, masked: bool = True):
    base = view(person)
    if masked:
        return {**base, **masked_contact_snapshot(person)}
    return {**base, **contact_details(person)}


class PersonLookupInput(PortalInput):
    method: Literal["code", "phone", "email", "name"]
    value: str = Field(min_length=1, max_length=254)
    unit_id: UUID | None = None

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
        return search_people(session, context, ROLES, body.method, body.value, body.unit_id)


@router.get('/persons')
def people(request: Request, context: UserContext=Depends(get_current_user_context)):
    context.assert_role(*ROLES)
    with request.app.state.database.get_session() as session:
        show_full_contacts = bool({'admin', 'director'}.intersection(context.roles))
        query = select(Person).where(Person.tenant_id == context.tenant_id)
        if not show_full_contacts:
            allowed = context.units_query().with_only_columns(Unit.id)
            associated = select(UnitPersonRelationship.person_id).where(UnitPersonRelationship.unit_id.in_(allowed))
            query = query.where(Person.id.in_(associated))
        rows = session.scalars(query.order_by(Person.full_name, Person.id).limit(500))
        return {'items': [person_view(person, masked=not show_full_contacts) for person in rows]}


@router.post('/persons',status_code=201)
def create_person(body:PersonInput,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    context.assert_role('admin','director')
    payload=body.model_dump(mode='json', exclude_none=True)
    with request.app.state.database.get_session() as session:
        validate_idempotency_key(key)
        session.execute(select(func.pg_advisory_xact_lock(int.from_bytes(hashlib.sha256(f'{context.tenant_id}:{context.account_id}:person:{key}'.encode()).digest()[:8], 'big', signed=True))))
        replay=idempotency_replay(session,context,operation='property.person.create',key=key,payload=payload)
        if replay:
            person=session.scalar(select(Person).where(Person.id==replay.resource_id,Person.tenant_id==context.tenant_id))
            if person is None: raise scope_not_found()
            return person_view(person, masked=False)
        person=Person(tenant_id=context.tenant_id, full_name=body.full_name, **contact_updates(payload))
        session.add(person);session.flush()
        audit(session,context,request,event_type='PersonCreated',action='create',resource_type='Person',resource_id=person.id,after={'full_name':person.full_name})
        remember_idempotency(session,context,operation='property.person.create',key=key,payload=payload,
            resource_type='Person',resource_id=person.id,response_status=201)
        session.commit();return person_view(person, masked=False)


@router.get('/duplicates')
def duplicates(request:Request,context:UserContext=Depends(get_current_user_context)):
    result=people(request,context)['items']
    normalize=lambda value: ''.join(c for c in unicodedata.normalize('NFKD',value.casefold()) if not unicodedata.combining(c)).strip()
    candidates=[]
    for left,right in combinations(result,2):
        if normalize(left['full_name'])==normalize(right['full_name']):
            candidates.append({'source_person_id':left['id'],'target_person_id':right['id'],
                'name':left['full_name'],'basis':'NAME_MATCH_REQUIRES_EVIDENCE'})
    return {'items':candidates[:200],'automatic_merge':False}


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
def leases(request:Request,unit_id:UUID|None=None,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        conditions=list(visible_conditions(context,LeaseContract,roles=ROLES,own=False))
        if resident(context):
            limited = set(context.resident_limited_unit_ids) - set(context.resident_units_for("documents"))
            if limited:
                conditions.append(LeaseContract.unit_id.not_in(limited))
        if unit_id:
            unit_for(session,context,unit_id,roles=ROLES);conditions.append(LeaseContract.unit_id==unit_id)
        return {'items':[view(r) for r in session.scalars(select(LeaseContract).where(*conditions).order_by(LeaseContract.valid_from.desc()).limit(200))]}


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
def spatial_buildings(request: Request, include_units: bool = True,
                      context: UserContext=Depends(get_current_user_context)):
    context.assert_role(*MANAGERS)
    with request.app.state.database.get_session() as session:
        buildings = session.scalars(select(Building).join(Site).where(Building.site_id == context.assert_active_site(), Site.tenant_id == context.tenant_id).order_by(Building.code)).all()
        buildings = [b for b in buildings if context.matching_grants(frozenset(MANAGERS), b.id)]
        if not include_units:
            return {'items': [view(b) for b in buildings], 'units': []}
        ids = [b.id for b in buildings]
        units = session.scalars(select(Unit).where(Unit.building_id.in_(ids))).all()
        locations = {l.unit_id: l.floor_node_id for l in session.scalars(select(UnitLocation).where(UnitLocation.building_id.in_(ids), *context.scope_conditions(UnitLocation)))}
        return {'items': [view(b) for b in buildings], 'units': [{**view(u), 'floor_node_id': locations.get(u.id)} for u in units]}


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
