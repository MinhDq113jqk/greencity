"""Community decisions, SLA ownership, initialization acceptance and source links."""
from datetime import timedelta
from uuid import UUID
from fastapi import APIRouter, Depends, Header, Request
from fastapi.encoders import jsonable_encoder
from sqlalchemy import select, func, or_
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.resident_portal import PortalContent
from app.models.account import Account
from app.models.sad_completion import CommunityTask, SlaPolicy, InitDataset
from app.schemas.resident_portal import PortalAction
from app.schemas.sad_completion import ContentRevision, Minutes, SlaInput, DatasetInput, DatasetManifest
from app.services.resident_portal import command, view, scope_values, staff_conditions, scoped, resident, unit_for
from app.services.operational_control import load, building_scope, independent, state, event, data_model, MANAGEMENT
from app.services.r2 import require_version, utc_now
from app.services.sad_completion import SERVICE_ROLES, assert_owner, dataset_sources, sla_deadline

router = APIRouter(prefix='/portal', tags=['SAD completion workflows'])


@router.get('/completion-options')
def completion_options(request:Request,building_id:UUID | None=None,context:UserContext=Depends(get_current_user_context)):
    from app.models.service import ServiceCategory,ServiceRequest
    from app.models.import_run import ImportRun
    from app.models.submission_import import SubmissionImportRun,SubmissionExternalReference
    with request.app.state.database.get_session() as session:
        if building_id:
            building_scope(session,context,building_id,SERVICE_ROLES)
        else:
            context.assert_building_role(None,'admin','director')
        accounts=[]
        for account in session.scalars(select(Account).where(Account.tenant_id==context.tenant_id,Account.is_active.is_(True)).order_by(Account.id)):
            try:assert_owner(session,context,account.id,building_id)
            except AppError:continue
            accounts.append({'id':str(account.id),'label':account.full_name})
        if building_id is None:
            return {'accounts':accounts,'categories':[],'requests':[],'csv_batches':[],'loader_batches':[],'max_recent_batches':200}
        categories=[{'id':str(r.id),'label':r.name} for r in session.scalars(select(ServiceCategory).where(*context.scope_conditions(ServiceCategory),ServiceCategory.is_active.is_(True),or_(ServiceCategory.building_id.is_(None),ServiceCategory.building_id==building_id)))]
        req_clauses = [*context.scope_conditions(ServiceRequest), ServiceRequest.building_id==building_id]
        if not context.matching_grants(frozenset(MANAGEMENT), building_id):
            from app.services.request_routing import technical_lead_visibility_clause
            req_clauses.append(technical_lead_visibility_clause(context))
        requests=[{'id':str(r.id),'label':r.code+' · '+r.title} for r in session.scalars(select(ServiceRequest).where(*req_clauses).order_by(ServiceRequest.created_at.desc()).limit(200))]
        csv=[{'id':str(r.id),'label':r.source_filename+' · '+r.status,'status':r.status,'applied_rows':r.applied_rows} for r in session.scalars(select(ImportRun).where(*context.scope_conditions(ImportRun),ImportRun.building_id==building_id).order_by(ImportRun.created_at.desc()).limit(200))]
        loaders=[]
        for run in session.scalars(select(SubmissionImportRun).order_by(SubmissionImportRun.created_at.desc()).limit(200)):
            tenants=set(session.scalars(select(SubmissionExternalReference.tenant_id).where(SubmissionExternalReference.import_run_id==run.id)))
            if tenants=={context.tenant_id}:
                from app.services.sad_completion import loader_references
                refs=session.scalars(select(SubmissionExternalReference).where(SubmissionExternalReference.import_run_id==run.id)).all()
                visible=loader_references(session,context,refs,building_id)
                if visible:loaders.append({'id':str(run.id),'label':run.stage+' · '+run.status,'status':run.status,'total_rows':run.total_rows,'scoped_references':len(visible)})
        return {'accounts':accounts,'categories':categories,'requests':requests,'csv_batches':csv,'loader_batches':loaders,'max_recent_batches':200}


def listing(request, context, model, roles, building_id=None):
    with request.app.state.database.get_session() as session:
        conditions = [*context.scope_conditions(model), *staff_conditions(context, model, roles)]
        if building_id: conditions.append(model.building_id == building_id)
        return {'items':[view(r) for r in session.scalars(select(model).where(*conditions).order_by(model.created_at.desc()).limit(200))]}


@router.post('/content/{identifier}/revision')
def revision(identifier: UUID, body: ContentRevision, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        row = scoped(session, context, PortalContent, identifier, lock=True)
        context.assert_role(*MANAGEMENT); require_version(row.version, body.expected_version)
        values = body.content.model_dump(exclude={'building_id','unit_id'})
        if body.content.building_id != row.building_id or body.content.unit_id != row.unit_id or body.content.kind != row.kind:
            raise AppError('ERR-CONTENT-SCOPE', 'Bản sửa phải giữ loại và đối tượng công bố.', 422)
        if body.content.document_id:
            from app.api.portal_documents import _document
            doc = _document(session, context, body.content.document_id)
            if not doc.published or doc.revoked_at or doc.quarantined or (doc.building_id and doc.building_id != row.building_id) or (doc.unit_id and doc.unit_id != row.unit_id):
                raise AppError('ERR-DOCUMENT-AUDIENCE', 'Tài liệu không phù hợp đối tượng công bố.', 409)
        guide = row.kind == 'GUIDE'
        if row.status in ('DRAFT','REJECTED') or (guide and row.status == 'APPROVED'):
            for k,v in values.items(): setattr(row,k,v)
            row.status = 'DRAFT'; row.approved_by_id = None; row.change_reason = body.reason; row.version += 1
            if guide:
                row.account_id = context.account_id
        else:
            revisable_states = ('PUBLISHED', 'CLOSED', 'WITHDRAWN') if guide else ('PUBLISHED', 'CLOSED')
            state(row, revisable_states)
            if session.scalar(select(PortalContent.id).where(PortalContent.previous_id == row.id)):
                raise AppError('ERR-CONTENT-SUCCESSOR', 'Đã có bản thay thế; tiếp tục sửa bản đó.', 409)
            row = PortalContent(**{k:getattr(row,k) for k in ('tenant_id','site_id','building_id','unit_id')},
                account_id=context.account_id, previous_id=row.id, change_reason=body.reason, **values)
            session.add(row)
        event(session, context, row, 'REVISION', body.reason)
        return row, 'documents'
    return command(request, context, key, 'content.revision', {'id':str(identifier), **body.model_dump(mode='json')}, execute)


@router.get('/content/{identifier}/chain')
def chain(identifier: UUID, request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    from app.services.grounded_assistant import _row_allowed_for_actor
    with request.app.state.database.get_session() as session:
        is_manager = not resident(context) and any(r in MANAGEMENT for r in context.roles)
        if resident(context):
            unit = unit_for(session, context, unit_id, 'documents')
            row = session.scalar(select(PortalContent).where(PortalContent.id == identifier, *context.scope_conditions(PortalContent)))
            if not row or row.status not in ('PUBLISHED','CLOSED','WITHDRAWN') or row.publish_at > utc_now() or row.building_id not in (None, unit.building_id) or row.unit_id not in (None,unit.id) or not _row_allowed_for_actor(row, context): raise scope_not_found()
        else:
            row = scoped(session, context, PortalContent, identifier)
            if not is_manager and not _row_allowed_for_actor(row, context): raise scope_not_found()
        items = []; seen = set()
        while row.previous_id and row.id not in seen:
            seen.add(row.id); row = session.get(PortalContent, row.previous_id)
        while row and row.id not in {r['id'] for r in items}:
            if (is_manager or _row_allowed_for_actor(row, context)) and (not resident(context) or row.status in ('PUBLISHED','CLOSED','WITHDRAWN') and row.publish_at <= utc_now()): items.append(view(row))
            row = session.scalar(select(PortalContent).where(PortalContent.previous_id == row.id))
        return {'items':items}


@router.post('/content/{identifier}/minutes')
def minutes(identifier: UUID, body: PortalAction, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        row = scoped(session, context, PortalContent, identifier, lock=True); context.assert_role(*MANAGEMENT)
        require_version(row.version, body.expected_version); state(row, ('PUBLISHED',))
        if body.action != 'RECORD_MINUTES' or row.kind != 'MEETING' or row.minutes:
            raise AppError('ERR-MINUTES-STATE', 'Biên bản chỉ ghi một lần cho cuộc họp đã công bố.', 409)
        checked = data_model(Minutes, body.data)
        for d in checked.decisions:
            assert_owner(session, context, d.owner_id, row.building_id)
            session.add(CommunityTask(**{k:getattr(row,k) for k in ('tenant_id','site_id','building_id','unit_id')}, account_id=context.account_id,
                content_id=row.id, decision_key=d.key, title=d.title, owner_id=d.owner_id, due_at=d.due_at))
        row.minutes = checked.model_dump(mode='json'); row.version += 1; event(session, context, row, body.action, body.reason)
        return row, 'documents'
    return command(request, context, key, 'content.minutes', {'id':str(identifier), **body.model_dump(mode='json')}, execute)


@router.get('/community-tasks')
def tasks(request: Request, building_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    return listing(request, context, CommunityTask, SERVICE_ROLES, building_id)


@router.post('/community-tasks/{identifier}/actions')
def task_action(identifier: UUID, body: PortalAction, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        row = load(session, context, CommunityTask, identifier, SERVICE_ROLES, lock=True); require_version(row.version, body.expected_version)
        if context.account_id != row.owner_id: context.assert_building_role(row.building_id,'admin','director')
        state(row, ('OPEN','IN_PROGRESS'))
        if body.action == 'START': row.status = 'IN_PROGRESS'
        elif body.action in ('COMPLETE','CANCEL'):
            if body.action == 'CANCEL': context.assert_building_role(row.building_id, 'admin','director')
            evidence = body.data.get('evidence_reference','')
            if not isinstance(evidence,str) or not 3 <= len(evidence) <= 300: raise AppError('ERR-EVIDENCE-REQUIRED','Cần căn cứ kết quả.',422)
            row.status = 'COMPLETED' if body.action == 'COMPLETE' else 'CANCELLED'; row.result = body.reason; row.evidence_reference = evidence
        else: raise AppError('ERR-STATE-TRANSITION','Thao tác nhiệm vụ không hợp lệ.',409)
        row.version += 1; event(session, context, row, body.action, body.reason); return row,'profile'
    return command(request, context, key, 'community-task.'+body.action, {'id':str(identifier), **body.model_dump(mode='json')}, execute, roles=SERVICE_ROLES)


@router.get('/sla-policies')
def policies(request: Request, building_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    return listing(request, context, SlaPolicy, SERVICE_ROLES, building_id)


@router.post('/sla-policies', status_code=201)
def policy_create(body: SlaInput, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        from app.models.service import ServiceCategory
        building_scope(session, context, body.building_id, MANAGEMENT)
        category = session.get(ServiceCategory, body.category_id)
        if not category or category.tenant_id != context.tenant_id or category.site_id != context.assert_active_site() or category.building_id not in (None, body.building_id) or not category.is_active: raise scope_not_found()
        row = SlaPolicy(**scope_values(context, building_id=body.building_id), category_id=body.category_id, definition=body.definition.model_dump(mode='json')); session.add(row)
        return row,'profile'
    return command(request, context, key, 'sla-policy.create', body.model_dump(mode='json'), execute)


@router.post('/sla-policies/{identifier}/actions')
def policy_action(identifier: UUID, body: PortalAction, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        row = load(session, context, SlaPolicy, identifier, MANAGEMENT, lock=True); require_version(row.version, body.expected_version)
        if body.action != 'PUBLISH': raise AppError('ERR-STATE-TRANSITION','Cần tạo bản chính sách mới để thay đổi.',409)
        state(row, ('DRAFT',)); independent(context,row)
        from app.services.operational_control import financial_lock
        financial_lock(session,context)
        old = session.scalars(select(SlaPolicy).where(SlaPolicy.tenant_id == row.tenant_id, SlaPolicy.site_id == row.site_id,
            SlaPolicy.building_id == row.building_id, SlaPolicy.category_id == row.category_id, SlaPolicy.status == 'ACTIVE').with_for_update()).all()
        for p in old: p.status = 'RETIRED'; p.version += 1
        row.status = 'ACTIVE'; row.approved_by_id = context.account_id; row.version += 1; event(session,context,row,body.action,body.reason)
        return row,'profile'
    return command(request,context,key,'sla-policy.publish',{'id':str(identifier), **body.model_dump(mode='json')},execute)


@router.get('/requests/{identifier}/control')
def request_control(identifier: UUID, request: Request, context: UserContext = Depends(get_current_user_context)):
    from app.models.service import ServiceRequest
    from app.services.request_routing import can_technical_lead_view_request
    with request.app.state.database.get_session() as session:
        row = load(session,context,ServiceRequest,identifier,SERVICE_ROLES)
        if not context.matching_grants(frozenset(MANAGEMENT), row.building_id) and not can_technical_lead_view_request(session, context, row):
            raise scope_not_found()
        return {**view(row), 'sla_deadline':sla_deadline(row)}


@router.post('/requests/{identifier}/control')
def request_action(identifier: UUID, body: PortalAction, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    from app.models.service import ServiceRequest
    from app.services.request_routing import can_technical_lead_view_request
    def execute(session):
        row = load(session,context,ServiceRequest,identifier,SERVICE_ROLES,lock=True)
        if not context.matching_grants(frozenset(MANAGEMENT), row.building_id) and not can_technical_lead_view_request(session, context, row):
            raise scope_not_found()
        require_version(row.version,body.expected_version)
        state(row,('NEW','TRIAGED','IN_PROGRESS','WAITING_INFO','RESOLVED'))
        now = utc_now(); pauses = list(row.sla_pauses or []); handoff = row.handoff or {}
        if body.action == 'PAUSE':
            code = body.data.get('pause_reason')
            if code not in (row.sla_policy_snapshot or {}).get('pause_reasons',[]) or any(not p.get('ended_at') for p in pauses):
                raise AppError('ERR-SLA-PAUSE','Chính sách tại lúc tạo không cho phép dừng vì lý do này.',409)
            if row.sla_breached_at or sla_deadline(row,as_of=now)<=now: raise AppError('ERR-SLA-PAUSE','SLA đã quá hạn; không được dừng để xóa vi phạm.',409)
            pauses.append({'started_at':now.isoformat(),'reason_code':code,'basis':body.reason,'actor_id':str(context.account_id)})
            row.sla_pauses = pauses
        elif body.action == 'RESUME':
            if not pauses or pauses[-1].get('ended_at'): raise AppError('ERR-SLA-PAUSE','SLA chưa dừng.',409)
            pauses[-1] = {**pauses[-1], 'ended_at':now.isoformat(),'resume_basis':body.reason}; row.sla_pauses = pauses
        elif body.action == 'TRANSFER':
            if handoff.get('status') in ('PENDING','ESCALATED'): raise AppError('ERR-HANDOFF-PENDING','Chuyển giao trước chưa được tiếp nhận.',409)
            target = body.data.get('owner_id'); department = body.data.get('department')
            try: target = UUID(target)
            except (ValueError,TypeError): raise AppError('ERR-CONTROL-INPUT','Cần người nhận hợp lệ.',422) from None
            if not isinstance(department,str) or not 3 <= len(department) <= 200: raise AppError('ERR-CONTROL-INPUT','Cần tổ/bộ phận nhận.',422)
            assert_owner(session,context,target,row.building_id)
            if target == row.owner_account_id: raise AppError('ERR-HANDOFF-SAME','Người nhận đã phụ trách.',409)
            routing_keys = {k: v for k, v in handoff.items() if k.startswith('routing_')}
            row.handoff = {**routing_keys, 'status':'PENDING','previous':handoff, 'from_id':str(row.owner_account_id),'to_id':str(target),'department':department,
                'requested_by':str(context.account_id),'requested_at':now.isoformat(),'reason':body.reason,
                'due_at':(now+timedelta(minutes=(row.sla_policy_snapshot or {}).get('handoff_minutes',60))).isoformat()}
        elif body.action == 'ACK':
            if handoff.get('status') not in ('PENDING','ESCALATED') or handoff.get('to_id') != str(context.account_id): raise AppError('ERR-HANDOFF-ACK','Chỉ người nhận được tiếp nhận.',403)
            assert_owner(session,context,context.account_id,row.building_id)
            row.owner_account_id = context.account_id; row.handoff = {**handoff,'status':'ACCEPTED','accepted_at':now.isoformat(),'acceptance_basis':body.reason}
        elif body.action == 'REPEAT_CAUSE':
            if len(body.reason)>200: raise AppError('ERR-CONTROL-INPUT','Nguyên nhân tối đa 200 ký tự.',422)
            row.repeat_cause = body.reason
        else: raise AppError('ERR-STATE-TRANSITION','Thao tác điều phối không hợp lệ.',409)
        row.version += 1; row.updated_by_id=context.account_id; event(session,context,row,body.action,body.reason)
        # command requires PortalScope projections; ServiceRequest has owner scope instead.
        row.account_id = row.owner_account_id
        return row,'profile'
    return command(request,context,key,'request.control.'+body.action,{'id':str(identifier), **body.model_dump(mode='json')},execute,roles=SERVICE_ROLES)


@router.get('/service-quality')
def quality(request: Request, building_id: UUID, context: UserContext = Depends(get_current_user_context)):
    from app.models.service import ServiceRequest, CaseRecord
    with request.app.state.database.get_session() as session:
        building_scope(session,context,building_id,SERVICE_ROLES)
        req_clauses = [*context.scope_conditions(ServiceRequest), ServiceRequest.building_id==building_id]
        if not context.matching_grants(frozenset(MANAGEMENT), building_id):
            from app.services.request_routing import technical_lead_visibility_clause
            req_clauses.append(technical_lead_visibility_clause(context))
        rows = session.scalars(select(ServiceRequest).where(*req_clauses)).all()
        groups = {}
        for row in rows:
            key = row.repeat_cause or 'UNCLASSIFIED'
            group = groups.setdefault(key,{'cause':key,'request_ids':[],'scores':[],'linked':[],'cases':[]})
            group['request_ids'].append(str(row.id))
            if row.csat_score is not None: group['scores'].append(row.csat_score)
            if row.linked_request_id: group['linked'].append({'id':str(row.id),'linked_id':str(row.linked_request_id),'type':row.link_type})
        cases = session.scalars(select(CaseRecord).where(*context.scope_conditions(CaseRecord),CaseRecord.building_id==building_id)).all()
        by_request = {str(r.id):r.repeat_cause or 'UNCLASSIFIED' for r in rows}
        for case in cases:
            if str(case.service_request_id) in by_request: groups[by_request[str(case.service_request_id)]]['cases'].append({'id':str(case.id),'status':case.status})
        for g in groups.values(): g['csat_average']=sum(g['scores'])/len(g['scores']) if g['scores'] else None; g['count']=len(g['request_ids'])
        return {'items':list(groups.values()),'as_of':utc_now()}


@router.get('/init-datasets')
def datasets(request: Request, building_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        rows=session.scalars(select(InitDataset).where(*context.scope_conditions(InitDataset),*staff_conditions(context,InitDataset,MANAGEMENT),
            *([InitDataset.building_id==building_id] if building_id else [])).order_by(InitDataset.created_at.desc()).limit(50)).all()
        items=[]
        for row in rows:
            _,digest=dataset_sources(session,context,row)
            items.append({**view(row),'source_changed':digest!=row.source_digest,'effective_status':'STALE' if digest!=row.source_digest else row.status})
        return {'items':items,'limit':50}


@router.post('/init-datasets',status_code=201)
def dataset_create(body: DatasetInput, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    def execute(session):
        building_scope(session,context,body.building_id,MANAGEMENT)
        row=InitDataset(**scope_values(context,building_id=body.building_id),name=body.name,manifest=body.manifest.model_dump(mode='json'))
        row.checks,row.source_digest=dataset_sources(session,context,row); session.add(row); return row,'profile'
    return command(request,context,key,'dataset.create',body.model_dump(mode='json'),execute)


@router.get('/init-datasets/{identifier}')
def dataset_detail(identifier:UUID,request:Request,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:
        row=load(session,context,InitDataset,identifier,MANAGEMENT)
        checks,digest=dataset_sources(session,context,row)
        return {**view(row),'current_checks':checks,'source_changed':digest!=row.source_digest,
            'effective_status':'STALE' if digest!=row.source_digest else row.status}


@router.post('/init-datasets/{identifier}/actions')
def dataset_action(identifier:UUID,body:PortalAction,request:Request,context:UserContext=Depends(get_current_user_context),key:str=Header(...,alias='Idempotency-Key')):
    def execute(session):
        row=load(session,context,InitDataset,identifier,MANAGEMENT,lock=True);require_version(row.version,body.expected_version)
        if body.action=='UPDATE':
            state(row,('DRAFT','REJECTED')); row.manifest=data_model(DatasetManifest,body.data).model_dump(mode='json')
            row.checks,row.source_digest=dataset_sources(session,context,row);row.status='DRAFT';row.checker_id=None;row.confirmer_id=None
        elif body.action=='REFRESH':
            row.checks,row.source_digest=dataset_sources(session,context,row);row.status='DRAFT';row.checker_id=None;row.confirmer_id=None
        else:
            checks,digest=dataset_sources(session,context,row)
            if digest!=row.source_digest: raise AppError('ERR-DATASET-STALE','Nguồn thay đổi; cập nhật và xác nhận lại.',409)
            if body.action=='SUBMIT': state(row,('DRAFT','REJECTED'));row.status='SUBMITTED'
            elif body.action=='CHECK':
                state(row,('SUBMITTED',));independent(context,row)
                if not checks['passed']: raise AppError('ERR-DATASET-CHECKS','Còn sai lệch hoặc batch chưa được áp dụng đầy đủ.',409)
                row.checker_id=context.account_id;row.status='CHECKED'
            elif body.action=='CONFIRM':
                state(row,('CHECKED',));independent(context,row)
                if context.account_id==row.checker_id: raise AppError('ERR-INDEPENDENT-CHECKER','Người xác nhận phải khác người kiểm tra.',403)
                assert_owner(session,context,row.checker_id,row.building_id,('admin','director'))
                if not checks['passed']: raise AppError('ERR-DATASET-CHECKS','Kiểm tra bắt buộc chưa đạt.',409)
                row.confirmer_id=context.account_id;row.status='ACCEPTED'
            elif body.action=='REJECT': state(row,('SUBMITTED','CHECKED'));independent(context,row);row.status='REJECTED'
            else: raise AppError('ERR-STATE-TRANSITION','Thao tác bộ dữ liệu không hợp lệ.',409)
            row.checks=checks
        row.version+=1;event(session,context,row,body.action,body.reason);return row,'profile'
    return command(request,context,key,'dataset.'+body.action,{'id':str(identifier),**body.model_dump(mode='json')},execute)


def source_catalog():
    from app.models.sad_extensions import CommercialLedger
    from app.models.service import ServiceRequest,WorkOrder
    from app.models.maintenance import Asset
    from app.models.operational_control import OperationsRecord,StockMovement,StockItem,Expense,Meter,MeterReading,TreasuryMovement,TreasuryAccount
    from app.models.resident_portal import PortalDossier,PortalFeeSource,PortalDeposit,VehicleRegistration,FacilityBooking,ResidentCredential,ServiceEnrollment,PortalFinancialAdjustment
    from app.models.billing import BillingInvoice,BillingInvoiceItem,Payment,PaymentAllocation,ArLedgerEntry
    from app.models.financial_control import ArCase,FinanceCommand
    from app.services.operational_control import TECHNICAL,FINANCIAL,SECURITY
    return {m.__tablename__:(m,roles) for models,roles in (
        ((ServiceRequest,WorkOrder,CommunityTask),SERVICE_ROLES),((Asset,Meter,MeterReading,StockItem,StockMovement),TECHNICAL),
        ((CommercialLedger,Expense,TreasuryMovement,TreasuryAccount,PortalFeeSource,PortalDeposit,PortalFinancialAdjustment,BillingInvoice,BillingInvoiceItem,Payment,PaymentAllocation,ArLedgerEntry,ArCase,FinanceCommand),FINANCIAL),
        ((PortalDossier,VehicleRegistration,FacilityBooking,ServiceEnrollment),MANAGEMENT),((ResidentCredential,),SECURITY),((OperationsRecord,),('admin','director','cskh','accountant','security','technical_lead','cleaning')))
        for m in models}


def source_view(session,context,source,identifier,*,expected_building=None):
    spec=source_catalog().get(source)
    if not spec:raise scope_not_found()
    model,roles=spec;row=load(session,context,model,identifier,roles)
    if expected_building and row.building_id!=expected_building:raise scope_not_found()
    if source=='service_requests' and not context.matching_grants(frozenset(MANAGEMENT), row.building_id):
        from app.services.request_routing import can_technical_lead_view_request
        if not can_technical_lead_view_request(session, context, row):
            raise scope_not_found()
    if source=='operations_records':
        from app.services.operations_records import definition
        _,specific=definition(row.kind);context.assert_building_role(row.building_id,*specific)
    links=[]
    fields={'service_request_id':'service_requests','work_order_id':'work_orders','asset_id':'assets','budget_id':'treasury_accounts','fund_id':'treasury_accounts',
        'expense_id':'operational_expenses','procurement_id':'operations_records','meter_id':'operational_meters','payment_id':'payments',
        'billing_invoice_id':'billing_invoices','invoice_id':'billing_invoices','content_id':'portal_content',
        'project_id':'operations_records','lease_id':'operations_records','policy_id':'operations_records','target_id':'operations_records','measure_id':'operations_records','contract_id':'operations_records','source_record_id':'operations_records','proposal_id':'operations_records','space_id':'operations_records'}
    from app.services.report_metrics import number_safe_json
    data=number_safe_json(view(row));nested=data.get('data',{})
    if source in ('portal_fee_sources','portal_deposits'):
        target={'PARKING':'resident_vehicles','BOOKING':'resident_bookings','SERVICE':'resident_service_enrollments','METER':'operational_meter_readings'}.get(data['source_kind'])
        if target:fields['source_id']=target
    if source=='finance_commands':
        kind_target={'CREDIT':'billing_invoices','WRITE_OFF':'billing_invoices','INVOICE_VOID':'billing_invoices',
            'PAYMENT_REFUND':'payments','PAYMENT_REVERSE':'payments','ALLOCATE':'payments',
            'DEPOSIT_DEDUCT':'portal_deposits','DEPOSIT_RELEASE':'portal_deposits','DEPOSIT_REFUND':'portal_deposits'}.get(data.get('kind'))
        if kind_target:fields['target_id']=kind_target
        else:fields.pop('target_id',None)
    for field,target in fields.items():
        value=data.get(field) or nested.get(field)
        if value and target in source_catalog():
            try:
                model,roles=source_catalog()[target];related=load(session,context,model,UUID(str(value)),roles)
                if target=='operations_records':
                    from app.services.operations_records import definition
                    _,specific=definition(related.kind);context.assert_building_role(related.building_id,*specific)
            except (AppError,ValueError):continue
            if related.building_id==row.building_id:links.append({'source':target,'id':str(related.id),'label':getattr(related,'code',getattr(related,'title',target))})
    from app.models.operational_control import StockMovement,Expense
    if source=='billing_invoices':
        from app.models.resident_portal import PortalFeePosting,PortalFeeSource
        from app.models.billing import BillingInvoiceItem
        for child in session.scalars(select(BillingInvoiceItem).where(*context.scope_conditions(BillingInvoiceItem),BillingInvoiceItem.building_id==row.building_id,BillingInvoiceItem.billing_invoice_id==row.id)):
            links.append({'source':child.__tablename__,'id':str(child.id),'label':child.description})
        sources=session.scalars(select(PortalFeeSource).join(PortalFeePosting,PortalFeePosting.fee_source_id==PortalFeeSource.id).where(
            *context.scope_conditions(PortalFeeSource),PortalFeeSource.building_id==row.building_id,PortalFeePosting.invoice_id==row.id)).all()
        for fee in sources:links.append({'source':fee.__tablename__,'id':str(fee.id),'label':fee.description})
    if source=='work_orders':
        from app.services.operational_control import TECHNICAL
        try:
            context.assert_building_role(row.building_id,*TECHNICAL)
            for m in session.scalars(select(StockMovement).where(*context.scope_conditions(StockMovement),StockMovement.building_id==row.building_id,StockMovement.work_order_id==row.id)):
                links.append({'source':m.__tablename__,'id':str(m.id),'label':m.reference})
        except AppError:pass
    documents=[]
    document_id=data.get('document_id') or nested.get('document_id')
    if document_id:
        from app.api.portal_documents import _document
        try:
            doc=_document(session,context,UUID(str(document_id)))
            if doc.building_id in (None,row.building_id) and not doc.revoked_at and not doc.quarantined:
                documents.append({'id':str(doc.id),'title':doc.title,'content_version':doc.content_version,'unit_id':str(doc.unit_id) if doc.unit_id else None})
        except (AppError,ValueError):pass
    return {'source':source,'current':data,'links':links,'evidence_documents':documents,'as_of':utc_now(),'evidence_reference':data.get('evidence_reference') or nested.get('evidence_reference'),
        'integration_state':'NOT_CONFIGURED' if source=='resident_credentials' and data.get('sync_status')=='NOT_CONFIGURED' else None}


@router.get('/sources/{source}/{identifier}')
def source_detail(source:str,identifier:UUID,request:Request,context:UserContext=Depends(get_current_user_context)):
    with request.app.state.database.get_session() as session:return source_view(session,context,source,identifier)


def _secret_present(field) -> bool:
    if not field:
        return False
    value = field.get_secret_value().strip()
    return bool(value) and not value.lower().startswith(('replace_', 'your_', 'change_me'))


def _vnpay_missing(settings, tenant_id) -> list[str]:
    from urllib.parse import urlsplit

    missing = []
    if not settings.vnpay_enabled:
        missing.append('VNPAY_ENABLED')
    if not settings.vnpay_tmn_code:
        missing.append('VNPAY_TMN_CODE')
    if not settings.vnpay_hash_secret:
        missing.append('VNPAY_HASH_SECRET')
    if settings.vnpay_tenant_id != tenant_id:
        missing.append('VNPAY_TENANT_ID')
    if settings.vnpay_service_account_id is None:
        missing.append('VNPAY_SERVICE_ACCOUNT_ID')
    if not settings.vnpay_return_url:
        missing.append('VNPAY_RETURN_URL')
    else:
        callback = urlsplit(settings.vnpay_return_url)
        if callback.scheme != 'https' and not (settings.app_env != 'production' and callback.hostname in {'localhost', '127.0.0.1'}):
            missing.append('VNPAY_RETURN_URL (HTTPS)')
    target = urlsplit(settings.vnpay_payment_url)
    if (target.scheme != 'https' or target.username or target.password or target.query or target.fragment
            or target.hostname not in {'sandbox.vnpayment.vn', 'pay.vnpay.vn'}):
        missing.append('VNPAY_PAYMENT_URL')
    return missing


def _vietqr_missing(settings, tenant_id) -> list[str]:
    import re
    from app.services.vietqr import secret_value

    missing = []
    if not settings.vietqr_enabled:
        missing.append('VIETQR_ENABLED')
    if tenant_id is None or settings.vietqr_tenant_id != tenant_id:
        missing.append('VIETQR_TENANT_ID')
    if settings.vietqr_service_account_id is None:
        missing.append('VIETQR_SERVICE_ACCOUNT_ID')
    if (settings.app_env == 'production') != (settings.vietqr_environment == 'production'):
        missing.append('VIETQR_ENVIRONMENT')
    if not settings.vietqr_api_username:
        missing.append('VIETQR_API_USERNAME')
    if not secret_value(settings.vietqr_api_password):
        missing.append('VIETQR_API_PASSWORD')
    if not re.fullmatch(r'[A-Za-z0-9]{2,16}', settings.vietqr_bank_code):
        missing.append('VIETQR_BANK_CODE')
    if not re.fullmatch(r'[A-Za-z0-9]{1,64}', secret_value(settings.vietqr_bank_account)):
        missing.append('VIETQR_BANK_ACCOUNT')
    if not re.fullmatch(r"[A-Za-z0-9 .&'-]{1,100}", settings.vietqr_bank_name_on_account):
        missing.append('VIETQR_BANK_NAME_ON_ACCOUNT')
    if not settings.vietqr_callback_username or ':' in settings.vietqr_callback_username:
        missing.append('VIETQR_CALLBACK_USERNAME')
    if len(secret_value(settings.vietqr_callback_password).encode()) < 32:
        missing.append('VIETQR_CALLBACK_PASSWORD')
    if len(secret_value(settings.vietqr_callback_signing_key).encode()) < 32:
        missing.append('VIETQR_CALLBACK_SIGNING_KEY')
    return missing


def _smtp_missing(settings) -> list[str]:
    missing = []
    if not settings.smtp_enabled:
        missing.append('SMTP_ENABLED')
    if not settings.smtp_host or any(c in settings.smtp_host for c in '\r\n'):
        missing.append('SMTP_HOST')
    if not settings.smtp_from_email or any(c in settings.smtp_from_email for c in '\r\n'):
        missing.append('SMTP_FROM_EMAIL')
    if settings.smtp_username and not settings.smtp_password:
        missing.append('SMTP_PASSWORD')
    return missing


@router.get('/capabilities')
def capabilities(request:Request,context:UserContext=Depends(get_current_user_context)):
    context.assert_role('admin','director','cskh','accountant','technical_lead','technician','security','cleaning','resident')
    settings=request.app.state.settings
    is_admin=any(role in {'admin','director'} for role in context.roles)
    from app.services.vnpay import require_configuration as require_vnpay
    from app.services.vietqr import require_configuration as require_vietqr
    from app.services.portal_mail import require_smtp
    def configured(check):
        try:check()
        except AppError:return 'NOT_CONFIGURED'
        return 'CONFIGURED'
    from app.models.operational_control import IntegrationEndpoint
    from app.models.unit import Unit
    from app.services.resident_portal import resident, staff_conditions
    with request.app.state.database.get_session() as session:
        allowed = [IntegrationEndpoint.building_id.in_(select(Unit.building_id).where(Unit.id.in_(context.resident_unit_ids)))] if resident(context) else list(staff_conditions(context, IntegrationEndpoint, ('admin','director','cskh','accountant','technical_lead','technician','security','cleaning')))
        endpoints = session.scalars(select(IntegrationEndpoint).where(*context.scope_conditions(IntegrationEndpoint), *allowed)).all()

    def env_item(key, name, category, status, description, missing_keys, configured_detail):
        shown_missing = missing_keys if is_admin and status != 'CONFIGURED' else []
        if status == 'CONFIGURED':
            guidance = configured_detail
        elif is_admin:
            guidance = 'Thiết lập biến môi trường máy chủ (backend/.env) rồi khởi động lại dịch vụ.'
        else:
            guidance = 'Liên hệ quản trị viên để cấu hình kết nối này trên máy chủ.'
        return {
            'key': key,
            'name': name,
            'status': status,
            'category': category,
            'config_mode': 'SERVER_ENV',
            'description': description,
            'guidance': guidance,
            'missing_keys': shown_missing,
            'active_count': None,
            'disabled_count': None,
            'endpoint_kinds': [],
            'target_operation': None,
        }

    def exchange_item(key, name, kinds, description):
        matching = [r for r in endpoints if r.kind in kinds]
        active = [r for r in matching if r.status == 'ACTIVE']
        disabled = [r for r in matching if r.status != 'ACTIVE']
        status = 'CONFIGURED' if active else 'NOT_CONFIGURED'
        if active:
            guidance = f'Đang có {len(active)} kênh hoạt động theo chuẩn GREENCITY-JSON-1 trong phạm vi.'
        elif disabled and is_admin:
            guidance = f'Đã tạo {len(disabled)} kênh nhưng đang tạm dừng. Mở Hệ thống kết nối → Thiết lập & trao đổi dữ liệu để bật Hoạt động.'
        elif is_admin:
            guidance = 'Vào Vận hành & nguồn lực → Hệ thống kết nối, tạo kênh rồi mở Thiết lập & trao đổi dữ liệu để bật Hoạt động.'
        else:
            guidance = 'Chưa có kênh trao đổi đang hoạt động trong phạm vi. Liên hệ quản trị viên hoặc giám đốc vận hành.'
        return {
            'key': key,
            'name': name,
            'status': status,
            'category': 'EXCHANGE',
            'config_mode': 'PORTAL_EXCHANGE',
            'description': description,
            'guidance': guidance,
            'missing_keys': [],
            'active_count': len(active),
            'disabled_count': len(disabled),
            'endpoint_kinds': list(kinds),
            'target_operation': 'integrations' if is_admin else None,
        }

    vnpay_status = configured(lambda: require_vnpay(settings, context.tenant_id))
    vietqr_status = configured(lambda: require_vietqr(settings, context.tenant_id))
    smtp_status = configured(lambda: require_smtp(settings))

    vietqr_ready = 'Đã cấu hình cổng nhận thông báo chuyển khoản tự động VietQR.'
    if vietqr_status != 'CONFIGURED' and settings.timo_payment_demo_available:
        vietqr_desc = 'Tạo mã QR chuyển khoản tự động đối chiếu giao dịch ngân hàng (hiện đang bật mô phỏng Timo cho môi trường phát triển).'
    else:
        vietqr_desc = 'Tạo mã QR chuyển khoản và tự động đối chiếu khoản thu ngân hàng.'

    assistant_modes = ['Tra cứu hồ sơ & nguồn trích dẫn']
    if settings.assistant_knowledge_enabled:
        assistant_modes.append('Hỏi đáp nội quy')
    if settings.ai_workflow_agent_enabled:
        assistant_modes.append('Hội thoại đa bước')
    if settings.assistant_copilot_enabled:
        assistant_modes.append('Gợi ý phản hồi')
    if settings.ai_translation_enabled:
        assistant_modes.append('Dịch tự động')
    ai_note = ' (đã nạp khóa mô hình AI)' if is_admin and _secret_present(settings.gemini_api_key) else ''

    items = [
        env_item(
            'vnpay',
            'VNPay',
            'PAYMENT',
            vnpay_status,
            'Cổng thanh toán trực tuyến hóa đơn dịch vụ và đối soát giao dịch VNPay.',
            _vnpay_missing(settings, context.tenant_id),
            'Cổng thanh toán VNPay đã sẵn sàng cho khu đô thị hiện tại.',
        ),
        env_item(
            'vietqr',
            'VietQR',
            'PAYMENT',
            vietqr_status,
            vietqr_desc,
            _vietqr_missing(settings, context.tenant_id),
            vietqr_ready,
        ),
        env_item(
            'smtp',
            'SMTP email',
            'NOTIFICATION',
            smtp_status,
            'Gửi email kích hoạt tài khoản, khôi phục mật khẩu, xác minh email và thông báo cư dân.',
            _smtp_missing(settings),
            'Máy chủ gửi thư SMTP đã sẵn sàng.',
        ),
        exchange_item(
            'access_json',
            'Kiểm soát ra vào qua hợp đồng JSON',
            ('ACCESS', 'PARKING'),
            'Đồng bộ thẻ cư dân, phạm vi ra vào và tiếp nhận sự kiện vào/ra bãi xe theo chuẩn GREENCITY-JSON-1.',
        ),
        exchange_item(
            'accounting_json',
            'Trao đổi kế toán qua hợp đồng JSON',
            ('ACCOUNTING',),
            'Xuất gói hóa đơn, khoản thu và chứng từ chi sang phần mềm kế toán (MISA, FAST...) theo chuẩn GREENCITY-JSON-1.',
        ),
        exchange_item(
            'meter_json',
            'Chỉ số đồng hồ qua hợp đồng JSON',
            ('METER',),
            'Tiếp nhận chỉ số điện, nước từ hệ thống đo đếm ngoài theo chuẩn GREENCITY-JSON-1.',
        ),
        exchange_item(
            'bank_json',
            'Giao dịch ngân hàng qua hợp đồng JSON',
            ('BANK',),
            'Tiếp nhận và đối chiếu bản tin báo có ngân hàng theo chuẩn GREENCITY-JSON-1.',
        ),
        {
            'key': 'grounded_assistant',
            'name': 'Trợ lý có nguồn tham chiếu',
            'status': 'CONFIGURED',
            'category': 'ASSISTANT',
            'config_mode': 'BUILTIN',
            'description': 'Hỗ trợ tra cứu hồ sơ, yêu cầu và tài liệu trong phạm vi quyền kèm nguồn trích dẫn kiểm chứng được.',
            'guidance': 'Đang bật: ' + ', '.join(assistant_modes) + ai_note + '.',
            'missing_keys': [],
            'active_count': None,
            'disabled_count': None,
            'endpoint_kinds': [],
            'target_operation': None,
        },
    ]
    configured_count = sum(1 for item in items if item['status'] == 'CONFIGURED')
    return {
        'items': items,
        'summary': {
            'total': len(items),
            'configured': configured_count,
            'not_configured': len(items) - configured_count,
        },
    }
