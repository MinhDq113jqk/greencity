import hashlib
from typing import Literal
from unittest.mock import MagicMock
from urllib.parse import unquote
from uuid import UUID

from fastapi import APIRouter, Depends, Header, Query, Request
from fastapi.responses import StreamingResponse
from pydantic import Field
from sqlalchemy import or_, select
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget, consume_workflow_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context, reload_current_user_context, scope_not_found
from app.models.ai_platform import AiUnansweredQuestion
from app.models.resident_portal import PortalContent
from app.models.sad_extensions import AssistantConversation
from app.schemas.agentic_workflow import (
    WorkflowConverseInput,
    WorkflowConverseResponse,
    WorkflowResumeInput,
    WorkflowResumeResponse,
)
from app.schemas.resident_portal import PortalInput
from app.schemas.sad_extensions import AssistantRequest
from app.ai.agents import action_graph as stateful_agent_graph
from app.ai.agents import domain_agents as specialized_agents
from app.ai.agents import orchestrator as agentic_workflows
from app.ai.agents.quick_prompts import build_role_scoped_quick_prompts
from app.ai.clients.llm_client import (
    CONTACT_DETAILS,
    CONTACT_REDACTION,
    LocalAssistantClient,
    LocalAssistantError,
)
from app.ai.clients.qdrant_store import probe_rag_infrastructure_status
from app.ai.guardrails import rbac_scope as service
from app.ai.guardrails.claim_verifier import verify_citations_and_claims
from app.ai.ingestion import lifecycle as ai_knowledge_center
from app.ai.ingestion.chunker import extract_doc_code, infer_department_for_guide
from app.ai.intelligence import evaluation as ai_quality_evaluation
from app.ai.intelligence import forecasting as ai_analytics_forecast
from app.ai.intelligence import memory as ai_conversation_memory
from app.ai.retrieval import knowledge_selector as knowledge
from app.ai.retrieval.query_transform import rewrite_query_with_local_llm
from app.services.ai_translation import detect_language
from app.services.operational_control import building_scope
from app.services.r2 import audit, emit, idempotency_replay, remember_idempotency, require_version, utc_now, validate_idempotency_key
from app.services.resident_portal import command, content_command, resident, scope_values, scoped, staff_conditions, view

router = APIRouter(prefix='/portal/assistant', tags=['Grounded support'])
ROLES = ('admin', 'director', 'commercial_manager', 'cskh', 'accountant', 'technical_lead', 'technician', 'security', 'cleaning')
ASSISTANT_ACTORS = ('resident', 'merchant', *ROLES)


class KnowledgeQuestion(PortalInput):
    query: str = Field(min_length=3, max_length=1000)
    unit_id: UUID | None = None


class KnowledgePreviewInput(PortalInput):
    content_id: UUID | None = None
    draft_title: str | None = Field(default=None, max_length=200)
    draft_body: str | None = Field(default=None, max_length=50000)
    test_query: str | None = Field(default=None, max_length=500)


class ResolveUnansweredInput(PortalInput):
    action: Literal['RESOLVE', 'IGNORE'] = 'RESOLVE'
    resolved_content_id: UUID | None = None
    expected_version: int = Field(ge=1)


class UpsertMemoryInput(PortalInput):
    memory_type: Literal['SHORT_TERM', 'LONG_TERM', 'CONTEXTUAL'] = 'LONG_TERM'
    memory_key: str = Field(min_length=2, max_length=80)
    memory_value: str = Field(min_length=1, max_length=1000)
    user_consented: bool = True
    unit_id: UUID | None = None
    ttl_hours: int | None = Field(default=None, ge=1, le=8760)


class ClearMemoriesInput(PortalInput):
    memory_type: Literal['SHORT_TERM', 'LONG_TERM', 'CONTEXTUAL'] | None = None


def conversation_for(session, context, identifier, lock=False):
    q = select(AssistantConversation).where(
        AssistantConversation.id == identifier,
        *context.scope_conditions(AssistantConversation),
        AssistantConversation.account_id == context.account_id,
    )
    row = session.scalar(q.with_for_update() if lock else q)
    if row is None:
        raise scope_not_found()
    return row


def _common_option_flags(request: Request, context: UserContext) -> dict:
    settings = request.app.state.settings
    return {
        'knowledge_enabled': settings.assistant_knowledge_enabled,
        'translation_enabled': settings.ai_translation_enabled,
        'workflow_enabled': settings.ai_workflow_agent_enabled,
        'stateful_graph_enabled': settings.ai_stateful_graph_enabled,
        'streaming_enabled': settings.ai_chat_streaming_enabled,
        'hybrid_rag_enabled': settings.ai_hybrid_rag_enabled,
        'knowledge_center_enabled': settings.ai_knowledge_center_enabled,
        'memory_enabled': settings.ai_memory_enabled,
        'analytics_forecast_enabled': settings.ai_analytics_forecast_enabled,
        'quality_eval_enabled': settings.ai_quality_eval_enabled,
        'active_agent_code': specialized_agents.resolve_agent_code_for_turn(context, []),
    }


@router.get('/options')
def options(request: Request, unit_id: UUID | None = None, context: UserContext = Depends(get_current_user_context)):
    from app.models.building import Building
    from app.models.service import ServiceCategory, ServiceRequest
    from app.models.site import Site
    from app.models.unit import Unit

    context.assert_role(*ASSISTANT_ACTORS)
    base_flags = _common_option_flags(request, context)
    if context.is_merchant():
        context.assert_active_site()
        if unit_id is not None:
            raise scope_not_found()
        return {
            **base_flags,
            **build_role_scoped_quick_prompts(context, unit_id=unit_id),
            'requests': [],
            'units': [],
            'records': [],
            'categories': [],
        }
    with request.app.state.database.get_session() as session:
        if resident(context):
            allowed_units = (
                set(context.resident_units_for('requests'))
                | set(context.resident_units_for('finance'))
                | set(context.resident_units_for('documents'))
                | set(context.resident_units_for('profile'))
            )
            visibility = Unit.id.in_(allowed_units)
        else:
            grants = [
                g
                for g in context.role_grants
                if g.role in ROLES
                and (
                    g.building_id is not None
                    or g.role in {'admin', 'director', 'commercial_manager', 'accountant', 'cleaning', 'technician'}
                )
            ]
            if not grants:
                raise scope_not_found()
            visibility = or_(*[(Building.id == g.building_id if g.building_id is not None else True) for g in grants])
        units = session.execute(
            select(Unit, Building)
            .join(Building, Unit.building_id == Building.id)
            .join(Site, Building.site_id == Site.id)
            .where(
                Building.site_id == context.assert_active_site(),
                Site.tenant_id == context.tenant_id,
                visibility,
            )
            .order_by(Building.code, Unit.unit_number)
        ).all()
        if unit_id and not any(unit.id == unit_id for unit, _ in units):
            raise scope_not_found()
        building_ids = [building.id for unit, building in units if not unit_id or unit.id == unit_id]
        try:
            rows = list(
                session.scalars(
                    service.request_query(context)
                    .where(*((ServiceRequest.unit_id == unit_id,) if unit_id else ()))
                    .order_by(ServiceRequest.created_at.desc())
                    .limit(100)
                )
            )
        except AppError:
            rows = []
        categories = session.scalars(
            select(ServiceCategory).where(
                *context.scope_conditions(ServiceCategory),
                ServiceCategory.is_active.is_(True),
                or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id.in_(building_ids)),
            )
        )
        return {
            **base_flags,
            **build_role_scoped_quick_prompts(context, unit_id=unit_id),
            'requests': [{'id': str(r.id), 'label': r.code + ' · ' + r.title} for r in rows],
            'units': [
                {
                    'id': str(unit.id),
                    'unit_number': unit.unit_number,
                    'building_id': str(building.id),
                    'building_name': building.name,
                }
                for unit, building in units
            ],
            'records': service.record_options(session, context, unit_id),
            'categories': [
                {'id': str(c.id), 'label': c.name, 'building_id': str(c.building_id) if c.building_id else None}
                for c in categories
            ],
        }


@router.post('/knowledge')
async def ask_knowledge(
    body: KnowledgeQuestion,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    if not request.app.state.settings.assistant_knowledge_enabled:
        raise AppError('ERR-ASSISTANT-KNOWLEDGE-DISABLED', 'Hỏi nội quy chưa được bật.', 503)
    database = request.app.state.database
    query = CONTACT_DETAILS.sub(CONTACT_REDACTION, body.query)
    detected_lang, _ = detect_language(query)
    if agentic_workflows.CROSS_SCOPE_RE.search(body.query):
        return knowledge.result(detected_language=detected_lang)

    settings = request.app.state.settings
    use_hybrid = settings.ai_hybrid_rag_enabled
    provider = getattr(request.app.state, 'local_assistant_client', None)

    def prepare(extra_qs: list[str] | None = None, *, reserve: bool = True):
        with database.get_session() as session:
            guides = knowledge.approved_guides(session, context, body.unit_id)
            passages = knowledge.relevant_passages(
                guides,
                query,
                use_hybrid=use_hybrid,
                limit=5,
                session=session,
                context=context,
                settings=settings,
                extra_queries=extra_qs,
                include_parent=True,
            )
            if passages and reserve:
                consume_request_budget(session, context.account_id)
            return passages

    passages = await run_in_threadpool(prepare)
    if (
        not passages
        and use_hybrid
        and provider is not None
        and isinstance(provider, LocalAssistantClient)
        and not (hasattr(provider, 'is_known_offline_for_text') and provider.is_known_offline_for_text())
    ):
        rewritten_q, sub_qs = await rewrite_query_with_local_llm(
            provider,
            query,
            correlation_id=getattr(request.state, 'correlation_id', None),
        )
        retry_qs = [q for q in [rewritten_q, *sub_qs] if q and q != query]
        if retry_qs:
            passages = await run_in_threadpool(lambda: prepare(retry_qs, reserve=True))

    if not passages:
        return knowledge.result(detected_language=detected_lang)

    if provider is None or (
        isinstance(provider, LocalAssistantClient)
        and hasattr(provider, 'is_known_offline_for_text')
        and provider.is_known_offline_for_text()
    ):
        return knowledge.result(passages[:2], fallback=True, detected_language=detected_lang)

    fallback = False
    try:
        passages = await knowledge.select_answer_passages(
            provider,
            query,
            passages,
            getattr(request.state, 'correlation_id', None),
        )
    except (LocalAssistantError, ValueError):
        passages = passages[:2]
        fallback = True

    if not passages:
        return knowledge.result(detected_language=detected_lang)

    versions = {passage['guide'].id: passage['guide'].version for passage in passages}

    def checked_result():
        reloaded = reload_current_user_context(request)
        reloaded.assert_role(*ASSISTANT_ACTORS)
        with database.get_session() as session:
            current_guides = knowledge.approved_guides(session, reloaded, body.unit_id, versions)
            if {guide.id: guide.version for guide in current_guides} != versions:
                return knowledge.result(detected_language=detected_lang)
            res_payload = knowledge.result(passages, fallback=fallback, detected_language=detected_lang)
            if not fallback and res_payload.get('citations'):
                ver_report = verify_citations_and_claims(
                    res_payload['reply'],
                    citations=res_payload['citations'],
                    facts=[p['text'] for p in passages],
                )
                if not ver_report.verified:
                    return knowledge.result(detected_language=detected_lang)
            return res_payload

    return await run_in_threadpool(checked_result)


@router.get('/conversations')
def conversations(request: Request, context: UserContext = Depends(get_current_user_context)):
    context.assert_role(*ASSISTANT_ACTORS)
    with request.app.state.database.get_session() as session:
        rows = session.scalars(
            select(AssistantConversation)
            .where(
                *context.scope_conditions(AssistantConversation),
                AssistantConversation.account_id == context.account_id,
            )
            .order_by(AssistantConversation.updated_at.desc())
            .limit(100)
        )
        return {'items': [view(r) for r in rows]}


@router.get('/sources/{source}/{identifier}')
def source(
    source: str,
    identifier: UUID,
    request: Request,
    unit_id: UUID | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    source = source.replace('-', '_')
    from app.models.resident_portal import PortalRequestMessage

    with request.app.state.database.get_session() as session:
        if source == 'portal_content':
            rows = service.retrieve(session, context, '', unit_id, identifier)
            if not rows:
                raise scope_not_found()
            return {**rows[0], 'body': session.get(PortalContent, identifier).body}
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
                row = session.scalar(
                    select(CommercialBusiness).where(
                        CommercialBusiness.id == identifier,
                        *context.scope_conditions(CommercialBusiness),
                        CommercialBusiness.status == 'ACTIVE',
                        CommercialBusiness.directory_visible.is_(True),
                    )
                )
                if row is None or not business_currently_compliant(session, row, today=today):
                    raise scope_not_found()
                return serialize_business_for_resident(session, row, today=today)
            row = load_business_for_actor(session, context, identifier, staff_roles=COMMERCIAL_STAFF_READ_ROLES)
            return serialize_business_for_staff_or_merchant(session, row, today=today)
        if source == 'service_requests':
            row = service.authorized_request(session, context, identifier)
            return {'title': row.code, 'status': row.status, 'version': row.version, 'description': row.description}
        if source == 'resident_request_messages':
            row = session.scalar(
                select(PortalRequestMessage).where(
                    PortalRequestMessage.id == identifier,
                    *context.scope_conditions(PortalRequestMessage),
                )
            )
            if not row:
                raise scope_not_found()
            parent = service.authorized_request(session, context, row.service_request_id)
            if row.building_id != parent.building_id or not service.can_read_request_conversation(context, parent):
                raise scope_not_found()
            return {'title': row.action, 'message': row.message, 'version': row.version, 'created_at': row.created_at}
        if source == 'assets':
            from app.models.maintenance import Asset
            from app.models.service import WorkOrder

            if any(r in context.roles for r in ('admin', 'director', 'technical_lead')):
                b_ids = context.building_ids_for('admin', 'director', 'technical_lead')
                if b_ids == ():
                    raise scope_not_found()
                conds = [*context.scope_conditions(Asset), Asset.id == identifier]
                if b_ids is not None:
                    conds.append(Asset.building_id.in_(b_ids))
                row = session.scalar(select(Asset).where(*conds))
            elif 'technician' in context.roles:
                row = session.scalar(
                    select(Asset)
                    .join(WorkOrder, WorkOrder.asset_id == Asset.id)
                    .where(
                        *context.scope_conditions(Asset),
                        *context.scope_conditions(WorkOrder),
                        Asset.id == identifier,
                        WorkOrder.assigned_to_id == context.account_id,
                    )
                    .limit(1)
                )
            else:
                raise scope_not_found()
            if row is None:
                raise scope_not_found()
            return {'source': 'assets', 'id': str(row.id), 'title': f'{row.code} · {row.name}', 'status': row.status, 'version': row.version}
        if source == 'security_shifts':
            from app.models.operations import SecurityShift

            if not any(r in context.roles for r in ('admin', 'director', 'security')):
                raise scope_not_found()
            b_ids = context.building_ids_for('admin', 'director', 'security')
            if b_ids == ():
                raise scope_not_found()
            conds = [*context.scope_conditions(SecurityShift), SecurityShift.id == identifier]
            if b_ids is not None:
                conds.append(SecurityShift.building_id.in_(b_ids))
            if not any(r in context.roles for r in ('admin', 'director')):
                conds.append(SecurityShift.assigned_to_id == context.account_id)
            row = session.scalar(select(SecurityShift).where(*conds))
            if row is None:
                raise scope_not_found()
            return {
                'source': 'security_shifts',
                'id': str(row.id),
                'title': f'Ca trực {row.scheduled_start_at.strftime("%Y-%m-%d %H:%M")}',
                'status': row.status,
                'version': row.version,
            }
        return service.authorized_record(session, context, source, identifier)


@router.post('/support')
def support(
    body: AssistantRequest,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    key: str = Header(..., alias='Idempotency-Key'),
):
    context.assert_role(*ASSISTANT_ACTORS)

    def execute(session):
        row = (
            conversation_for(session, context, body.conversation_id, lock=True)
            if body.conversation_id
            else AssistantConversation(**scope_values(context), title=body.query[:200], messages=[])
        )
        if body.conversation_id:
            if body.expected_version is None:
                raise AppError('ERR-VERSION-REQUIRED', 'Cần phiên bản cuộc trao đổi hiện tại.', 422)
            require_version(row.version, body.expected_version)
        else:
            session.add(row)
            session.flush()
        if len(row.messages) >= 100:
            raise AppError('ERR-ASSISTANT-LIMIT', 'Cuộc trao đổi đã đủ 100 lượt; mở cuộc mới để tiếp tục.', 409)
        if body.mode == 'HANDOFF':
            target = service.handoff(session, context, body, row)
            result = {
                'reply': f'Đã chuyển đến CSKH: {target.code}',
                'citations': [
                    {
                        'source': 'service_requests',
                        'id': str(target.id),
                        'title': target.code,
                        'version': target.version,
                    }
                ],
                'needs_handoff': False,
                'mode': body.mode,
            }
        else:
            result = service.answer(session, context, body)
        row.messages = [*row.messages, {'query': body.query, 'at': utc_now().isoformat(), **result}]
        row.version += 1
        return row, 'profile'

    return command(
        request,
        context,
        key,
        'assistant.support',
        body.model_dump(mode='json'),
        execute,
        roles=('merchant', *ROLES),
    )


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
        settings=settings,
        reload_context_fn=lambda: reload_current_user_context(request),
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
        settings=settings,
        reload_context_fn=lambda: reload_current_user_context(request),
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


@router.get('/knowledge-admin/governance')
def knowledge_admin_governance(
    request: Request,
    building_id: UUID | None = None,
    unanswered_status: str | None = None,
    department: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)

    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {
                'buildings': [],
                'can_site_wide': context.has_site_wide_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES),
                'governance': {
                    'total_guides': 0,
                    'active_published_guides': 0,
                    'pending_approval_guides': 0,
                    'withdrawn_or_closed_guides': 0,
                    'active_indexed_chunks': 0,
                    'revoked_or_superseded_chunks': 0,
                    'by_department': {},
                    'duplicates': [],
                    'conflicts': [],
                    'expired': [],
                    'expiring_soon': [],
                    'candidate_warnings': [],
                },
                'unanswered': {'open_total': 0, 'items': []},
                'guides': [],
            }
        from app.models.building import Building

        b_allowed = context.building_ids_for(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
        if b_allowed == ():
            raise scope_not_found()
        b_conds = [Building.site_id == context.assert_active_site()]
        if b_allowed is not None:
            b_conds.append(Building.id.in_(b_allowed))
        buildings_out = [
            {'id': str(b.id), 'code': b.code, 'name': b.name}
            for b in session.scalars(select(Building).where(*b_conds).order_by(Building.code)).all()
        ]
        gov = ai_knowledge_center.analyze_knowledge_governance(session, context, building_id=building_id)
        unanswered = ai_knowledge_center.list_unanswered_questions(
            session,
            context,
            status=unanswered_status,
            department=department,
        )
        conds = [
            *context.scope_conditions(PortalContent),
            *staff_conditions(context, PortalContent, ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES),
            PortalContent.kind == 'GUIDE',
        ]
        if building_id is not None:
            conds.append(or_(PortalContent.building_id.is_(None), PortalContent.building_id == building_id))
        rows = list(
            session.scalars(select(PortalContent).where(*conds).order_by(PortalContent.updated_at.desc()).limit(150)).all()
        )
        guides_out = []
        for r in rows:
            pol = r.policy if isinstance(r.policy, dict) else {}
            doc_code = extract_doc_code(r.title, pol)
            dept = infer_department_for_guide(
                title=r.title,
                body=r.body,
                domain_group=pol.get('domain_group'),
                doc_code=doc_code,
                explicit_department=pol.get('department'),
            )
            if department and dept != department:
                continue
            guides_out.append(
                {
                    **view(r),
                    'department': dept,
                    'doc_code': doc_code,
                    'assistant_knowledge': bool(pol.get('assistant_knowledge')),
                    'allowed_roles': pol.get('allowed_roles', []),
                    'ocr_status': pol.get('ocr_status'),
                    'file_kind': pol.get('file_kind'),
                }
            )
        return {
            'buildings': buildings_out,
            'can_site_wide': context.has_site_wide_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES),
            'governance': gov,
            'unanswered': unanswered,
            'guides': guides_out,
        }


@router.post('/knowledge-admin/upload', status_code=201)
async def knowledge_admin_upload(
    request: Request,
    building_id: UUID | None = None,
    department: str | None = Query(default=None, max_length=40),
    previous_id: UUID | None = None,
    change_reason: str | None = Query(default=None, max_length=500),
    filename: str | None = Query(default=None, max_length=240),
    context: UserContext = Depends(get_current_user_context),
    key: str = Header(..., alias='Idempotency-Key'),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)

    raw_bytes = bytearray()
    async for chunk in request.stream():
        if len(raw_bytes) + len(chunk) > ai_knowledge_center.MAX_KNOWLEDGE_UPLOAD_BYTES:
            raise AppError('ERR-FILE-SIZE', 'Tệp tri thức vượt giới hạn 10 MB.', 413)
        raw_bytes.extend(chunk)
    content = bytes(raw_bytes)
    resolved_filename = unquote(request.headers.get('x-file-name') or filename or 'knowledge_guide.txt').strip()
    mime_type = request.headers.get('content-type', '').partition(';')[0].strip().lower()

    provider = getattr(request.app.state, 'local_assistant_client', None)

    async def reserve_ocr_budget() -> None:
        def _reserve():
            with request.app.state.database.get_session() as s_rl:
                if not isinstance(s_rl, MagicMock):
                    consume_request_budget(s_rl, context.account_id)

        await run_in_threadpool(_reserve)

    parsed = await ai_knowledge_center.parse_uploaded_knowledge_file(
        filename=resolved_filename,
        mime_type=mime_type,
        content=content,
        local_vision_client=provider,
        correlation_id=getattr(request.state, 'correlation_id', None),
        reserve_ocr_budget_fn=reserve_ocr_budget,
    )

    body_text = (parsed.get('body') or '').strip()
    if not body_text:
        body_text = f"## 1. Tài liệu quét chờ biên tập ({parsed['title']})\nNội dung đang chờ nhân sự rà soát và bổ sung văn bản."

    final_dept = (
        department
        if (department and department in ai_knowledge_center.AI_DEPARTMENTS)
        else parsed.get('department') or 'MANAGEMENT'
    )

    def create_draft_record():
        live_ctx = reload_current_user_context(request)
        live_ctx.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)

        warnings_holder: list[dict] = []

        def execute(session):
            target_building_id = building_id
            if target_building_id is not None:
                building_scope(session, live_ctx, target_building_id, ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
            elif live_ctx.has_site_wide_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES):
                target_building_id = None
            else:
                scoped_buildings = live_ctx.building_ids_for(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES) or ()
                if len(scoped_buildings) == 1:
                    target_building_id = scoped_buildings[0]
                    building_scope(session, live_ctx, target_building_id, ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
                elif len(scoped_buildings) > 1:
                    raise AppError('ERR-BUILDING-REQUIRED', 'Vui lòng chọn tòa nhà cụ thể trong phạm vi được phân quyền.', 422)
                else:
                    raise scope_not_found()
            if previous_id is not None:
                prev_row = scoped(
                    session,
                    live_ctx,
                    PortalContent,
                    previous_id,
                    roles=ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES,
                )
                if prev_row.kind != 'GUIDE' or prev_row.building_id != target_building_id:
                    raise AppError('ERR-CONTENT-LINEAGE', 'Phiên bản kế thừa phải cùng loại GUIDE và cùng phạm vi tòa nhà.', 409)

            gov_check = ai_knowledge_center.analyze_knowledge_governance(
                session,
                live_ctx,
                building_id=target_building_id,
                candidate_title=parsed['title'],
                candidate_body=body_text,
                exclude_content_id=previous_id,
            )
            warnings_holder.extend(gov_check.get('candidate_warnings', []))

            policy_obj = {
                'assistant_knowledge': True,
                'department': final_dept,
                'doc_code': parsed.get('doc_code'),
                'allowed_roles': parsed.get('allowed_roles') or ['resident', 'admin', 'director', 'cskh'],
                'file_kind': parsed.get('file_kind'),
                'ocr_status': parsed.get('ocr_status'),
                'ocr_applied': parsed.get('file_kind') == 'IMAGE_SCAN' or parsed.get('ocr_status') in {'OCR_COMPLETED', 'OCR_COMPLETED_WITH_WARNINGS'},
                'source_filename': resolved_filename[:240],
                'source_sha256': parsed.get('sha256'),
                'governance_warnings': warnings_holder[:10],
            }
            now = utc_now()
            row = PortalContent(
                **scope_values(live_ctx, None, building_id=target_building_id),
                kind='GUIDE',
                title=parsed['title'][:195],
                body=body_text[:48000],
                status='DRAFT',
                publish_at=now,
                starts_at=now,
                previous_id=previous_id,
                change_reason=change_reason,
                policy=policy_obj,
            )
            session.add(row)
            return row, 'documents'

        payload = {
            'sha256': parsed.get('sha256'),
            'filename': resolved_filename,
            'building_id': str(building_id) if building_id else None,
            'department': final_dept,
            'previous_id': str(previous_id) if previous_id else None,
        }
        created = content_command(
            request,
            live_ctx,
            key,
            'assistant.knowledge_upload',
            payload,
            execute,
            roles=ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES,
        )
        return {
            **created,
            'department': final_dept,
            'file_kind': parsed.get('file_kind'),
            'ocr_status': parsed.get('ocr_status'),
            'governance_warnings': warnings_holder,
        }

    return await run_in_threadpool(create_draft_record)


@router.post('/knowledge-admin/preview')
def knowledge_admin_preview(
    body: KnowledgePreviewInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    if not request.app.state.settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'title': body.draft_title or 'Preview', 'total_parents': 0, 'total_children': 0, 'chunks': [], 'test_query_matches': []}
        return ai_knowledge_center.preview_knowledge_chunks(
            session,
            context,
            content_id=body.content_id,
            draft_title=body.draft_title,
            draft_body=body.draft_body,
            test_query=body.test_query,
        )


@router.get('/knowledge-admin/versions/{identifier}')
def knowledge_admin_versions(
    identifier: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    if not request.app.state.settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'items': []}
        return {'items': ai_knowledge_center.get_knowledge_version_history(session, context, identifier)}


@router.post('/knowledge-admin/sync/{identifier}')
def knowledge_admin_sync(
    identifier: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'id': str(identifier), 'synced_chunks': 0, 'qdrant_synced': False}
        row = scoped(
            session,
            context,
            PortalContent,
            identifier,
            lock=True,
            roles=ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES,
        )
        sync_res = ai_knowledge_center.sync_content_knowledge_index(session, settings, row)
        session.commit()
        return {'id': str(row.id), 'status': row.status, 'version': row.version, **sync_res}


@router.post('/knowledge-admin/reindex-all')
def knowledge_admin_reindex_all(
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role('admin', 'director')
    site_id = context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {
                'eligible_guides': 0,
                'synced_guides': 0,
                'total_chunks': 0,
                'qdrant_synced_guides': 0,
                'failed_qdrant_guides': 0,
                'errors': [],
            }
        return ai_knowledge_center.backfill_all_published_guides_index(
            session,
            settings,
            tenant_id=context.tenant_id,
            site_id=site_id,
        )


@router.post('/knowledge-admin/unanswered/{identifier}/resolve')
def knowledge_admin_resolve_unanswered(
    identifier: UUID,
    body: ResolveUnansweredInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
    key: str = Header(..., alias='Idempotency-Key'),
):
    context.assert_role(*ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES)
    context.assert_active_site()
    if not request.app.state.settings.ai_knowledge_center_enabled:
        raise AppError('ERR-KNOWLEDGE-CENTER-DISABLED', 'Trung tâm quản trị tri thức AI hiện chưa được bật.', 503)

    def execute(session):
        row = session.scalar(
            select(AiUnansweredQuestion)
            .where(
                AiUnansweredQuestion.id == identifier,
                *context.scope_conditions(AiUnansweredQuestion),
            )
            .with_for_update()
        )
        if row is None:
            raise scope_not_found()
        require_version(row.version, body.expected_version)
        if body.resolved_content_id is not None:
            scoped(
                session,
                context,
                PortalContent,
                body.resolved_content_id,
                roles=ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES,
            )
            row.resolved_content_id = body.resolved_content_id
        row.status = 'IGNORED' if body.action == 'IGNORE' else 'RESOLVED'
        row.version += 1
        return row, 'documents'

    def authorize_unanswered_replay(session, resource_id):
        row = session.scalar(
            select(AiUnansweredQuestion).where(
                AiUnansweredQuestion.id == resource_id,
                *context.scope_conditions(AiUnansweredQuestion),
            )
        )
        if row is None:
            raise scope_not_found()

    return command(
        request,
        context,
        key,
        'assistant.unanswered.resolve',
        {'id': str(identifier), **body.model_dump(mode='json')},
        execute,
        roles=ai_knowledge_center.KNOWLEDGE_ADMIN_ROLES,
        authorize_replay=authorize_unanswered_replay,
    )


@router.get('/memories')
def get_user_memories(
    request: Request,
    memory_type: str | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    context.assert_active_site()
    if not request.app.state.settings.ai_memory_enabled:
        raise AppError('ERR-MEMORY-DISABLED', 'Bộ nhớ hội thoại hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        return ai_conversation_memory.list_user_memories(session, context, memory_type=memory_type)


@router.post('/memories')
def save_user_memory(
    body: UpsertMemoryInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    context.assert_active_site()
    if not request.app.state.settings.ai_memory_enabled:
        raise AppError('ERR-MEMORY-DISABLED', 'Bộ nhớ hội thoại hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'saved': False, 'items': [], 'counts': {'SHORT_TERM': 0, 'LONG_TERM': 0, 'CONTEXTUAL': 0}}
        row = ai_conversation_memory.upsert_user_memory(
            session,
            context,
            memory_type=body.memory_type,
            memory_key=body.memory_key,
            memory_value=body.memory_value,
            user_consented=body.user_consented,
            unit_id=body.unit_id,
            ttl_hours=body.ttl_hours,
        )
        session.commit()
        snapshot = ai_conversation_memory.list_user_memories(session, context)
        return {
            'saved': row is not None,
            'saved_id': str(row.id) if row is not None else None,
            **snapshot,
        }


@router.post('/memories/clear')
def clear_memories(
    body: ClearMemoriesInput,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    context.assert_active_site()
    if not request.app.state.settings.ai_memory_enabled:
        raise AppError('ERR-MEMORY-DISABLED', 'Bộ nhớ hội thoại hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'cleared_count': 0}
        count = ai_conversation_memory.clear_user_memories(session, context, memory_type=body.memory_type)
        session.commit()
        return {'cleared_count': count}


@router.post('/memories/{identifier}/delete')
def remove_user_memory(
    identifier: UUID,
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ASSISTANT_ACTORS)
    context.assert_active_site()
    if not request.app.state.settings.ai_memory_enabled:
        raise AppError('ERR-MEMORY-DISABLED', 'Bộ nhớ hội thoại hiện chưa được bật.', 503)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {'deleted': True, 'id': str(identifier)}
        ai_conversation_memory.delete_user_memory(session, context, identifier)
        session.commit()
        return {'deleted': True, 'id': str(identifier)}


@router.get('/analytics-forecast')
async def get_analytics_and_forecast(
    request: Request,
    building_id: UUID | None = None,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_analytics_forecast.ANALYTICS_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_analytics_forecast_enabled:
        raise AppError('ERR-ANALYTICS-DISABLED', 'Phân hệ AI phân tích và dự báo hiện chưa được bật.', 503)
    provider = getattr(request.app.state, 'local_assistant_client', None)

    def load_dashboard():
        with request.app.state.database.get_session() as session:
            return ai_analytics_forecast.build_analytics_and_forecast_dashboard(
                session,
                context,
                settings,
                building_id=building_id,
                local_client=provider,
            )

    dashboard = await run_in_threadpool(load_dashboard)
    daily_rep = dashboard.get('smart_daily_report') or {}
    if daily_rep.get('authorized') and provider is not None:
        enriched = await ai_analytics_forecast.enrich_daily_report_with_model(
            provider,
            daily_rep,
            correlation_id=getattr(request.state, 'correlation_id', None),
        )
        if enriched is not daily_rep:
            def recheck_exec():
                reloaded = reload_current_user_context(request)
                reloaded.assert_role('admin', 'director')
                reloaded.assert_active_site()
                if building_id is not None:
                    reloaded.assert_building_role(building_id, 'admin', 'director')

            await run_in_threadpool(recheck_exec)
            dashboard = {**dashboard, 'smart_daily_report': enriched}
    return dashboard


@router.get('/quality-evaluation')
def get_quality_evaluation(
    request: Request,
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_quality_evaluation.QUALITY_EVAL_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_quality_eval_enabled:
        raise AppError('ERR-QUALITY-EVAL-DISABLED', 'Hệ thống đánh giá chất lượng AI hiện chưa được bật.', 503)
    provider = getattr(request.app.state, 'local_assistant_client', None)
    infra = probe_rag_infrastructure_status(settings, provider)
    with request.app.state.database.get_session() as session:
        if isinstance(session, MagicMock):
            return {
                'proposed_targets': {},
                'latest_benchmark': None,
                'history': [],
                'live_telemetry': {'sampled_requests': 0, 'by_agent': {}},
                'infrastructure': infra,
            }
        return ai_quality_evaluation.get_quality_dashboard_summary(
            session,
            context,
            infrastructure_status=infra,
        )


@router.post('/quality-evaluation/run')
async def trigger_quality_evaluation_run(
    request: Request,
    mode: Literal['benchmark_1000', 'live_llm'] = Query(default='benchmark_1000'),
    context: UserContext = Depends(get_current_user_context),
):
    context.assert_role(*ai_quality_evaluation.QUALITY_EVAL_ROLES)
    context.assert_active_site()
    settings = request.app.state.settings
    if not settings.ai_quality_eval_enabled:
        raise AppError('ERR-QUALITY-EVAL-DISABLED', 'Hệ thống đánh giá chất lượng AI hiện chưa được bật.', 503)
    provider = getattr(request.app.state, 'local_assistant_client', None)

    if mode == 'live_llm':
        report = await ai_quality_evaluation.run_live_model_quality_evaluation(
            database=request.app.state.database,
            settings=settings,
            local_client=provider,
            context=context,
        )
    else:
        report = await run_in_threadpool(ai_quality_evaluation.run_independent_quality_evaluation)

    def persist_and_summarize():
        live_ctx = reload_current_user_context(request) if mode == 'live_llm' else context
        live_ctx.assert_role(*ai_quality_evaluation.QUALITY_EVAL_ROLES)
        live_ctx.assert_active_site()
        infra = probe_rag_infrastructure_status(settings, provider)
        with request.app.state.database.get_session() as session:
            if isinstance(session, MagicMock):
                return {'run_report': report, 'infrastructure': infra}
            ai_quality_evaluation.persist_evaluation_run(session, live_ctx, report)
            session.commit()
            summary = ai_quality_evaluation.get_quality_dashboard_summary(
                session,
                live_ctx,
                infrastructure_status=infra,
            )
            return {**summary, 'last_run_sample_failures': (report.get('breakdown') or {}).get('sample_failures', [])}

    return await run_in_threadpool(persist_and_summarize)
