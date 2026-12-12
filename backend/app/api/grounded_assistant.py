from uuid import UUID
from fastapi import APIRouter, Depends, Header, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import select
from starlette.concurrency import run_in_threadpool
from app.api.assistant import consume_request_budget, consume_workflow_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, scope_not_found
from app.models.sad_extensions import AssistantConversation
from app.schemas.agentic_workflow import (
    WorkflowConverseInput,
    WorkflowConverseResponse,
    WorkflowResumeInput,
    WorkflowResumeResponse,
)
from app.schemas.resident_portal import PortalInput
from app.schemas.sad_extensions import AssistantRequest
from app.services.resident_portal import command, scope_values, view
from app.services.r2 import require_version, utc_now
from app.services import agentic_workflows, stateful_agent_graph
from app.services import grounded_assistant as service
from app.services import assistant_knowledge as knowledge
from app.services.ai_translation import detect_language
from app.services.local_assistant_client import CONTACT_DETAILS, CONTACT_REDACTION, LocalAssistantError

router = APIRouter(prefix='/portal/assistant', tags=['Grounded support'])
ROLES = ('admin', 'director', 'commercial_manager', 'cskh', 'accountant', 'technical_lead', 'technician', 'security', 'cleaning')
ASSISTANT_ACTORS = ('resident', 'merchant', *ROLES)


class KnowledgeQuestion(PortalInput):
    query: str = Field(min_length=3, max_length=1000)
    unit_id: UUID | None = None


def conversation_for(session, context, identifier, lock=False):
    q = select(AssistantConversation).where(AssistantConversation.id == identifier,
        *context.scope_conditions(AssistantConversation), AssistantConversation.account_id == context.account_id)
    row = session.scalar(q.with_for_update() if lock else q)
    if row is None: raise scope_not_found()
    return row


@router.get('/options')
def options(request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    from sqlalchemy import or_
    from app.models.service import ServiceRequest, ServiceCategory
    from app.models.building import Building
    from app.models.site import Site
    from app.models.unit import Unit
    from app.services.resident_portal import resident
    context.assert_role(*ASSISTANT_ACTORS)
    if context.is_merchant():
        context.assert_active_site()
        if unit_id is not None:
            raise scope_not_found()
        return {
            'knowledge_enabled': request.app.state.settings.assistant_knowledge_enabled,
            'translation_enabled': request.app.state.settings.ai_translation_enabled,
            'workflow_enabled': request.app.state.settings.ai_workflow_agent_enabled,
            'stateful_graph_enabled': request.app.state.settings.ai_stateful_graph_enabled,
            'streaming_enabled': request.app.state.settings.ai_chat_streaming_enabled,
            'hybrid_rag_enabled': request.app.state.settings.ai_hybrid_rag_enabled,
            'requests': [],
            'units': [],
            'records': [],
            'categories': [],
        }
    with request.app.state.database.get_session() as session:
        if resident(context):
            allowed_units = set(context.resident_units_for('requests')) | set(context.resident_units_for('finance')) | set(context.resident_units_for('documents')) | set(context.resident_units_for('profile'))
            visibility = Unit.id.in_(allowed_units)
        else:
            grants = [g for g in context.role_grants if g.role in ROLES
                and (g.building_id is not None or g.role in {'admin', 'director', 'commercial_manager', 'accountant', 'cleaning', 'technician'})]
            if not grants: raise scope_not_found()
            visibility = or_(*[(Building.id == g.building_id if g.building_id is not None else True) for g in grants])
        units = session.execute(select(Unit, Building).join(Building, Unit.building_id == Building.id)
            .join(Site, Building.site_id == Site.id).where(Building.site_id == context.assert_active_site(),
                Site.tenant_id == context.tenant_id, visibility).order_by(Building.code, Unit.unit_number)).all()
        if unit_id and not any(unit.id == unit_id for unit, _ in units): raise scope_not_found()
        building_ids = [building.id for unit, building in units if not unit_id or unit.id == unit_id]
        try:
            rows = list(session.scalars(service.request_query(context).where(
                *((ServiceRequest.unit_id == unit_id,) if unit_id else ())).order_by(ServiceRequest.created_at.desc()).limit(100)))
        except AppError:
            rows = []
        categories = session.scalars(select(ServiceCategory).where(*context.scope_conditions(ServiceCategory),
            ServiceCategory.is_active.is_(True), or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id.in_(building_ids))))
        return {'knowledge_enabled': request.app.state.settings.assistant_knowledge_enabled,
                'translation_enabled': request.app.state.settings.ai_translation_enabled,
                'workflow_enabled': request.app.state.settings.ai_workflow_agent_enabled,
                'stateful_graph_enabled': request.app.state.settings.ai_stateful_graph_enabled,
                'streaming_enabled': request.app.state.settings.ai_chat_streaming_enabled,
                'hybrid_rag_enabled': request.app.state.settings.ai_hybrid_rag_enabled,
                'requests': [{'id':str(r.id), 'label':r.code+' · '+r.title} for r in rows],
                'units': [{'id':str(unit.id), 'unit_number':unit.unit_number, 'building_id':str(building.id), 'building_name':building.name} for unit, building in units],
                'records': service.record_options(session,context,unit_id),
                'categories': [{'id':str(c.id),'label':c.name,'building_id':str(c.building_id) if c.building_id else None} for c in categories]}


@router.post('/knowledge')
async def ask_knowledge(body: KnowledgeQuestion, request: Request,
                        context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*ASSISTANT_ACTORS)
    if not request.app.state.settings.assistant_knowledge_enabled:
        raise AppError('ERR-ASSISTANT-KNOWLEDGE-DISABLED', 'Hỏi nội quy chưa được bật.', 503)
    database = request.app.state.database
    query = CONTACT_DETAILS.sub(CONTACT_REDACTION, body.query)
    detected_lang, _ = detect_language(query)
    if agentic_workflows.CROSS_SCOPE_RE.search(body.query):
        return knowledge.result(detected_language=detected_lang)

    use_hybrid = request.app.state.settings.ai_hybrid_rag_enabled

    def prepare():
        with database.get_session() as session:
            guides = knowledge.approved_guides(session, context, body.unit_id)
            passages = knowledge.relevant_passages(guides, query, use_hybrid=use_hybrid)
            if passages:
                consume_request_budget(session, context.account_id)
            return passages

    passages = await run_in_threadpool(prepare)
    if not passages:
        return knowledge.result(detected_language=detected_lang)

    provider = getattr(request.app.state, 'local_assistant_client', None)
    if provider is None or (
        type(provider).__name__ == 'LocalAssistantClient'
        and hasattr(provider, 'is_known_offline_for_text')
        and provider.is_known_offline_for_text()
    ):
        return knowledge.result(passages[:2], fallback=True, detected_language=detected_lang)

    fallback = False
    try:
        passages = await knowledge.select_answer_passages(
            provider, query, passages,
            getattr(request.state, 'correlation_id', None),
        )
    except (LocalAssistantError, ValueError):
        passages = passages[:2]
        fallback = True

    if not passages:
        return knowledge.result(detected_language=detected_lang)

    versions = {passage['guide'].id: passage['guide'].version for passage in passages}

    def checked_result():
        with database.get_session() as session:
            current_guides = knowledge.approved_guides(session, context, body.unit_id, versions)
            if {guide.id: guide.version for guide in current_guides} != versions:
                return knowledge.result(detected_language=detected_lang)
            return knowledge.result(passages, fallback=fallback, detected_language=detected_lang)

    return await run_in_threadpool(checked_result)


@router.get('/conversations')
def conversations(request: Request, context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*ASSISTANT_ACTORS)
    with request.app.state.database.get_session() as session:
        rows = session.scalars(select(AssistantConversation).where(*context.scope_conditions(AssistantConversation),
            AssistantConversation.account_id == context.account_id).order_by(AssistantConversation.updated_at.desc()).limit(100))
        return {'items': [view(r) for r in rows]}


@router.get('/sources/{source}/{identifier}')
def source(source: str, identifier: UUID, request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*ASSISTANT_ACTORS)
    source = source.replace('-', '_')
    from app.models.resident_portal import PortalRequestMessage
    with request.app.state.database.get_session() as session:
        if source == 'portal_content':
            rows = service.retrieve(session, context, '', unit_id, identifier)
            if not rows: raise scope_not_found()
            from app.models.resident_portal import PortalContent
            return {**rows[0], 'body':session.get(PortalContent,identifier).body}
        if source == 'commercial_businesses':
            from app.models.commercial_business import CommercialBusiness
            from app.services.commercial_business import (
                COMMERCIAL_STAFF_READ_ROLES,
                business_currently_compliant,
                business_date,
                load_business_for_actor,
                serialize_business_for_resident,
                serialize_business_for_staff_or_merchant,
            )
            today = business_date()
            if resident(context):
                row = session.scalar(select(CommercialBusiness).where(
                    CommercialBusiness.id == identifier,
                    *context.scope_conditions(CommercialBusiness),
                    CommercialBusiness.status == 'ACTIVE',
                    CommercialBusiness.directory_visible.is_(True),
                ))
                if row is None or not business_currently_compliant(session, row, today=today):
                    raise scope_not_found()
                return serialize_business_for_resident(session, row, today=today)
            row = load_business_for_actor(session, context, identifier, staff_roles=COMMERCIAL_STAFF_READ_ROLES)
            return serialize_business_for_staff_or_merchant(session, row, today=today)
        if source == 'service_requests':
            row = service.authorized_request(session, context, identifier)
            return {'title':row.code, 'status':row.status, 'version':row.version, 'description':row.description}
        if source == 'resident_request_messages':
            row = session.scalar(select(PortalRequestMessage).where(PortalRequestMessage.id==identifier, *context.scope_conditions(PortalRequestMessage)))
            if not row: raise scope_not_found()
            parent = service.authorized_request(session, context, row.service_request_id)
            if row.building_id != parent.building_id or not service.can_read_request_conversation(context, parent):
                raise scope_not_found()
            return {'title':row.action, 'message':row.message, 'version':row.version, 'created_at':row.created_at}
        return service.authorized_record(session,context,source,identifier)


@router.post('/support')
def support(body: AssistantRequest, request: Request, context: UserContext = Depends(get_current_user_context), key: str = Header(..., alias='Idempotency-Key')):
    context.assert_role(*ASSISTANT_ACTORS)
    def execute(session):
        row = conversation_for(session, context, body.conversation_id, lock=True) if body.conversation_id else AssistantConversation(**scope_values(context), title=body.query[:200], messages=[])
        if body.conversation_id:
            if body.expected_version is None: raise AppError('ERR-VERSION-REQUIRED', 'Cần phiên bản cuộc trao đổi hiện tại.', 422)
            require_version(row.version, body.expected_version)
        else: session.add(row); session.flush()
        if len(row.messages) >= 100: raise AppError('ERR-ASSISTANT-LIMIT', 'Cuộc trao đổi đã đủ 100 lượt; mở cuộc mới để tiếp tục.', 409)
        if body.mode == 'HANDOFF':
            target = service.handoff(session, context, body, row)
            result = {'reply': f'Đã chuyển đến CSKH: {target.code}', 'citations': [{'source':'service_requests', 'id':str(target.id), 'title':target.code, 'version':target.version}], 'needs_handoff':False, 'mode':body.mode}
        else: result = service.answer(session, context, body)
        row.messages = [*row.messages, {'query': body.query, 'at': utc_now().isoformat(), **result}]; row.version += 1
        return row, 'profile'
    return command(request, context, key, 'assistant.support', body.model_dump(mode='json'), execute, roles=('merchant', *ROLES))


@router.post('/workflow', response_model=WorkflowConverseResponse)
async def converse_workflow(
    body: WorkflowConverseInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
) -> WorkflowConverseResponse:
    context.assert_role(*ASSISTANT_ACTORS)
    if not request.app.state.settings.ai_workflow_agent_enabled:
        raise AppError(
            'ERR-ASSISTANT-WORKFLOW-DISABLED',
            'Trợ lý hội thoại đa bước hiện chưa được bật.',
            503,
        )

    database = request.app.state.database
    provider = getattr(request.app.state, 'local_assistant_client', None)
    correlation_id = getattr(request.state, 'correlation_id', None)

    settings = request.app.state.settings
    result = await agentic_workflows.run_workflow(
        database=database,
        context=context,
        provider=provider,
        query=body.query,
        unit_id=body.unit_id,
        history=body.history,
        correlation_id=correlation_id,
        reserve_budget_fn=consume_workflow_budget,
        use_hybrid_rag=settings.ai_hybrid_rag_enabled,
        use_stateful_graph=settings.ai_stateful_graph_enabled,
        conversation_id=body.conversation_id,
        expected_version=body.expected_version,
    )
    return result


@router.post('/workflow/stream')
async def stream_workflow(
    body: WorkflowConverseInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
) -> StreamingResponse:
    context.assert_role(*ASSISTANT_ACTORS)
    settings = request.app.state.settings
    if not settings.ai_workflow_agent_enabled or not settings.ai_chat_streaming_enabled:
        raise AppError(
            'ERR-ASSISTANT-WORKFLOW-DISABLED',
            'Trợ lý hội thoại đa bước trực tuyến hiện chưa được bật.',
            503,
        )

    database = request.app.state.database
    provider = getattr(request.app.state, 'local_assistant_client', None)
    correlation_id = getattr(request.state, 'correlation_id', None)

    def preflight():
        with database.get_session() as session:
            agentic_workflows._validate_unit_access(session, context, body.unit_id)
            _, active_cp = (
                stateful_agent_graph.load_active_checkpoint(session, context, body.conversation_id)
                if settings.ai_stateful_graph_enabled
                else (None, None)
            )
            if body.conversation_id is not None and body.expected_version is not None:
                conv_row = conversation_for(session, context, body.conversation_id, lock=False)
                require_version(conv_row.version, body.expected_version)
            if provider is not None:
                consume_workflow_budget(session, context.account_id)
                session.commit()
            return active_cp

    active_cp = await run_in_threadpool(preflight)

    generator = agentic_workflows.stream_workflow_events(
        database=database,
        context=context,
        provider=provider,
        query=body.query,
        unit_id=body.unit_id,
        history=body.history,
        correlation_id=correlation_id,
        reserve_budget_fn=consume_workflow_budget,
        use_hybrid_rag=settings.ai_hybrid_rag_enabled,
        use_stateful_graph=settings.ai_stateful_graph_enabled,
        conversation_id=body.conversation_id,
        expected_version=body.expected_version,
        active_checkpoint=active_cp,
    )
    return StreamingResponse(generator, media_type='text/event-stream')


@router.post('/workflow/resume', response_model=WorkflowResumeResponse)
def resume_workflow(
    body: WorkflowResumeInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    key: str = Header(..., alias='Idempotency-Key'),
) -> WorkflowResumeResponse:
    context.assert_role(*ASSISTANT_ACTORS)
    settings = request.app.state.settings
    if not settings.ai_workflow_agent_enabled or not settings.ai_stateful_graph_enabled:
        raise AppError(
            'ERR-ASSISTANT-WORKFLOW-DISABLED',
            'Trợ lý hội thoại đa bước hiện chưa được bật.',
            503,
        )
    return stateful_agent_graph.resume_workflow_checkpoint(request, context, key, body)
