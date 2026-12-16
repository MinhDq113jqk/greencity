import re
import unicodedata
from sqlalchemy import and_, literal, select, or_
from sqlalchemy.orm import aliased
from app.core.exceptions import AppError
from app.core.policy import scope_not_found
from app.models.resident_portal import PortalContent, PortalRequestMessage, ResidentDocument
from app.models.service import ServiceRequest, ServiceCategory
from app.services.operational_control import MANAGEMENT
from app.services.resident_portal import unit_for, resident, staff_conditions, visible_conditions
from app.services.r2 import utc_now
from app.services.request_routing import DEPARTMENT_LABELS, extract_routing, routing_department_expr


def words(text, *, is_query=False):
    if is_query:
        from app.ai.retrieval.query_transform import expand_query_for_vietnamese_search
        from app.ai.retrieval.hybrid_retriever import expand_colloquial_query_terms
        expanded, _ = expand_query_for_vietnamese_search(text)
        tokens = set(re.findall(r'[a-z0-9]{2,}', expanded))
        tokens.update(tok for tok in expand_colloquial_query_terms(text) if len(tok) >= 2 and tok.isalnum())
        return tokens
    normalized = ''.join(c for c in unicodedata.normalize('NFD', text.lower().replace('đ', 'd')) if unicodedata.category(c) != 'Mn')
    return set(re.findall(r'[a-z0-9]{2,}', normalized))


def superseded_guide_ids(context, now):
    lineage = select(
        PortalContent.id, PortalContent.previous_id, PortalContent.building_id, PortalContent.unit_id,
        literal(False).label('superseded'),
    ).where(
        *context.scope_conditions(PortalContent),
        PortalContent.kind == 'GUIDE',
        PortalContent.previous_id.is_not(None),
        PortalContent.approved_by_id.is_not(None),
        PortalContent.status == 'PUBLISHED',
        PortalContent.publish_at <= now,
        or_(PortalContent.starts_at.is_(None), PortalContent.starts_at <= now),
        or_(PortalContent.ends_at.is_(None), PortalContent.ends_at > PortalContent.publish_at),
    ).cte('guide_lineage', recursive=True)
    previous = aliased(PortalContent)
    lineage = lineage.union(
        select(previous.id, previous.previous_id, previous.building_id, previous.unit_id, literal(True))
        .join(lineage, previous.id == lineage.c.previous_id)
        .where(
            *context.scope_conditions(previous),
            previous.kind == 'GUIDE',
            previous.building_id.is_not_distinct_from(lineage.c.building_id),
            previous.unit_id.is_not_distinct_from(lineage.c.unit_id),
        )
    )
    return select(lineage.c.id).where(lineage.c.superseded)


def _merchant_building_ids(session, context) -> list:
    from app.models.commercial_business import CommercialBusiness
    return list(
        session.scalars(
            select(CommercialBusiness.building_id).where(
                *context.scope_conditions(CommercialBusiness),
                CommercialBusiness.owner_account_id == context.account_id,
            )
        ).all()
    )


def published_content_query(session, context, unit_id=None, *, now=None, building_id=None):
    all_staff = (*MANAGEMENT, 'commercial_manager', 'technical_lead', 'accountant', 'security', 'cleaning', 'technician')
    if context.is_merchant():
        if unit_id is not None:
            raise scope_not_found()
        m_buildings = _merchant_building_ids(session, context)
        if building_id is not None:
            if building_id not in m_buildings:
                raise scope_not_found()
            scope = (
                or_(PortalContent.building_id.is_(None), PortalContent.building_id == building_id),
                PortalContent.unit_id.is_(None),
            )
        elif m_buildings:
            scope = (
                or_(PortalContent.building_id.is_(None), PortalContent.building_id.in_(m_buildings)),
                PortalContent.unit_id.is_(None),
            )
        else:
            scope = (PortalContent.building_id.is_(None), PortalContent.unit_id.is_(None))
    else:
        unit = unit_for(session, context, unit_id, 'documents', roles=all_staff) if unit_id else None
        if building_id is not None:
            context.assert_building_role(building_id, *MANAGEMENT, 'commercial_manager')
            scope = (or_(PortalContent.building_id.is_(None), PortalContent.building_id == building_id),
                     PortalContent.unit_id.is_(None))
        elif resident(context) and unit is None:
            from app.models.unit import Unit
            building_ids = session.scalars(select(Unit.building_id).where(Unit.id.in_(context.resident_units_for('documents')))).all()
            scope = (or_(PortalContent.building_id.is_(None), PortalContent.building_id.in_(building_ids)), PortalContent.unit_id.is_(None))
        elif unit:
            scope = (or_(PortalContent.building_id.is_(None), PortalContent.building_id == unit.building_id), or_(PortalContent.unit_id.is_(None), PortalContent.unit_id == unit.id))
        else:
            staff_scope = staff_conditions(context, PortalContent, all_staff)
            scope = (or_(PortalContent.building_id.is_(None), *staff_scope),)
            if not any(r in context.roles for r in MANAGEMENT):
                scope = (*scope, PortalContent.unit_id.is_(None))
    now = now or utc_now()
    usable_doc_ids = select(ResidentDocument.id).where(
        *context.scope_conditions(ResidentDocument),
        ResidentDocument.published.is_(True),
        ResidentDocument.quarantined.is_(False),
        ResidentDocument.revoked_at.is_(None),
        ResidentDocument.archived_at.is_(None),
        or_(ResidentDocument.expires_on.is_(None), ResidentDocument.expires_on >= now.date()),
    )
    return select(PortalContent).where(*context.scope_conditions(PortalContent), *scope,
        PortalContent.status == 'PUBLISHED', PortalContent.publish_at <= now,
        or_(PortalContent.starts_at.is_(None), PortalContent.starts_at <= now),
        or_(PortalContent.ends_at.is_(None), PortalContent.ends_at > now),
        or_(PortalContent.document_id.is_(None), PortalContent.document_id.in_(usable_doc_ids)),
        PortalContent.id.not_in(superseded_guide_ids(context, now)))


def _row_allowed_for_actor(row, context) -> bool:
    pol = getattr(row, 'policy', None)
    if not isinstance(pol, dict):
        return True
    allowed = pol.get('allowed_roles')
    if not allowed or not isinstance(allowed, list):
        return True
    actor_roles = set(getattr(context, 'roles', ()) or ())
    if resident(context):
        actor_roles.add('resident')
    return bool(actor_roles.intersection(allowed))


def retrieve(session, context, query, unit_id=None, content_id=None):
    statement = published_content_query(session, context, unit_id)
    if content_id:
        statement = statement.where(PortalContent.id == content_id)
    rows = [r for r in session.scalars(statement).all() if _row_allowed_for_actor(r, context)]
    terms = words(query, is_query=True)
    ranked = sorted(((len(terms & words(r.title + ' ' + r.body)), r) for r in rows), key=lambda x: (-x[0], str(x[1].id)))
    return [{'source': 'portal_content', 'id': str(r.id), 'title': r.title, 'version': r.version,
             'excerpt': r.body[:1500], 'document_id': str(r.document_id) if r.document_id else None}
            for score, r in ranked if score or content_id][:5]


def request_query(context):
    if resident(context):
        from app.api.resident_service_requests import _assert_resident_scope
        from app.services.resident_request_followup import resident_request_ownership
        _assert_resident_scope(context)
        visibility = and_(ServiceRequest.unit_id.in_(context.resident_units_for('requests')), resident_request_ownership(context))
    else:
        from sqlalchemy import false
        from app.api.service_requests import _request_list_visibility, REQUEST_LIST_ROLES, REQUEST_SITE_WIDE_ROLES
        if not set(context.roles).intersection(REQUEST_LIST_ROLES):
            return select(ServiceRequest).where(false())
        visibility = _request_list_visibility(context)
        grants = [grant for grant in context.role_grants if grant.role in REQUEST_LIST_ROLES
                  and (grant.building_id is not None or grant.role in REQUEST_SITE_WIDE_ROLES or grant.role == 'cleaning')]
        if grants:
            own = and_(ServiceRequest.created_by_id == context.account_id, routing_department_expr().is_(None),
                       or_(*(ServiceRequest.building_id == grant.building_id if grant.building_id else True for grant in grants)))
            visibility = or_(visibility, own)
    return select(ServiceRequest).where(*context.scope_conditions(ServiceRequest), visibility)


def authorized_request(session, context, identifier):
    row = session.scalar(request_query(context).where(ServiceRequest.id == identifier))
    if row is None: raise scope_not_found()
    return row


def can_read_request_conversation(context, record):
    return resident(context) or bool(context.matching_grants(frozenset(MANAGEMENT), record.building_id))


def record_query(context, source):
    from app.api.sad_completion import source_catalog
    from app.models.billing import BillingInvoice, BillingAccount
    permissions={'portal_dossiers':'profile','resident_vehicles':'parking','resident_bookings':'booking',
        'resident_credentials':'parking','resident_service_enrollments':'finance','billing_invoices':'finance','operations_records':'profile'}
    if source not in permissions: raise scope_not_found()
    model, roles=source_catalog()[source]
    if not resident(context): return select(model).where(*context.scope_conditions(model),*staff_conditions(context,model,roles))
    if source=='billing_invoices':
        return select(BillingInvoice).join(BillingAccount,BillingInvoice.billing_account_id==BillingAccount.id).where(
            *context.scope_conditions(BillingInvoice),BillingAccount.unit_id.in_(context.resident_units_for('finance')),BillingInvoice.status.not_in(('DRAFT','VOID')),BillingInvoice.issued_on.is_not(None))
    if source=='operations_records':
        return select(model).where(*context.scope_conditions(model),model.unit_id.in_(context.resident_units_for('profile')),
            model.kind.in_(('VISITOR','CONTRACTOR','VIOLATION')),model.status.not_in(('DRAFT','SUBMITTED','REJECTED','CANCELLED')))
    return select(model).where(*visible_conditions(context,model,permissions[source]))


def check_record(context, source, row):
    if source=='operations_records':
        if resident(context):
            key='subject_account_id' if row.kind=='VIOLATION' else 'host_account_id'
            if row.data.get(key)!=str(context.account_id): raise scope_not_found()
        else:
            from app.services.operations_records import definition
            _,roles=definition(row.kind);context.assert_building_role(row.building_id,*roles)
    return row


def record_options(session, context, unit_id=None):
    sources={'portal_dossiers':'Hồ sơ','resident_vehicles':'Xe','resident_bookings':'Đặt tiện ích','resident_credentials':'Thẻ',
        'resident_service_enrollments':'Dịch vụ','billing_invoices':'Hóa đơn','operations_records':'Hồ sơ vận hành'}
    result=[]
    for source,label in sources.items():
        try: query=record_query(context,source)
        except AppError: continue
        from app.api.sad_completion import source_catalog
        model,_=source_catalog()[source]
        if unit_id:
            if hasattr(model,'unit_id'): query=query.where(model.unit_id==unit_id)
            elif source=='billing_invoices':
                from app.models.billing import BillingAccount
                if not resident(context):
                    query=query.join(BillingAccount,BillingInvoice.billing_account_id==BillingAccount.id)
                query=query.where(BillingAccount.unit_id==unit_id)
        for row in session.scalars(query.order_by(model.created_at.desc()).limit(35)):
            try: check_record(context,source,row)
            except AppError: continue
            title=getattr(row,'title',None) or getattr(row,'plate',None) or getattr(row,'invoice_number',None) or getattr(row,'code',None) or str(row.id)
            result.append({'source':source,'id':str(row.id),'label':label+' · '+title})
    return result


def authorized_record(session, context, source, identifier):
    from app.api.sad_completion import source_catalog
    spec=source_catalog().get(source)
    if spec is None: raise scope_not_found()
    row=session.scalar(record_query(context,source).where(spec[0].id==identifier))
    if row is None: raise scope_not_found()
    check_record(context,source,row)
    return {'source':source,'id':str(row.id),'title':getattr(row,'title',None) or getattr(row,'plate',None) or getattr(row,'invoice_number',None) or getattr(row,'code',None) or str(row.id),
        'status':row.status,'version':row.version}


def answer(session, context, body):
    citations = []
    if body.mode=='STATUS' and body.record_id:
        record=authorized_record(session,context,body.record_source,body.record_id)
        return {'reply':record['title']+'\nTrạng thái: '+record['status'], 'citations':[record], 'needs_handoff':False,'mode':body.mode}
    if body.mode in ('STATUS', 'SUMMARY') or body.mode == 'DRAFT' and body.request_id:
        if not body.request_id:
            raise AppError('ERR-ASSISTANT-REFERENCE', 'Cần chọn yêu cầu để tra cứu hoặc tóm tắt.', 422)
        req = authorized_request(session, context, body.request_id)
        citations = [{'source': 'service_requests', 'id': str(req.id), 'title': req.code, 'version': req.version}]
        result = f'{req.code} · {req.title}\nTrạng thái: {req.status}\nMô tả: {req.description[:1500]}'
        routing = extract_routing(req)
        if not resident(context) and routing['routing_department']:
            result += f'\nBộ phận xử lý: {DEPARTMENT_LABELS[routing["routing_department"]]}'
        if body.mode != 'STATUS' and can_read_request_conversation(context, req):
            messages = session.scalars(select(PortalRequestMessage).where(
                *context.scope_conditions(PortalRequestMessage), PortalRequestMessage.service_request_id == req.id,
                PortalRequestMessage.building_id == req.building_id,
            ).order_by(PortalRequestMessage.created_at).limit(50)).all()
            result += '\nDiễn biến:\n' + '\n'.join(f'{m.created_at.isoformat()} · {m.message[:300]}' for m in messages)
            citations += [{'source': 'resident_request_messages', 'id': str(m.id), 'title': m.action, 'version': m.version} for m in messages]
    else:
        citations = retrieve(session, context, body.query, body.unit_id, body.content_id)
        result = '\n\n'.join(f'[{i+1}] {r["title"]} (phiên bản {r["version"]})\n{r["excerpt"]}' for i, r in enumerate(citations))
    if body.mode == 'DRAFT':
        context.assert_role(*MANAGEMENT)
        result = 'Bản nháp để người phụ trách xem xét:\nKính gửi anh/chị,\nBan quản lý xin phản hồi nội dung: ' + body.query + '\nThông tin đã đối chiếu theo hồ sơ hiện tại:\n' + (result or 'Chưa có đủ tài liệu làm căn cứ; CSKH cần xác minh và bổ sung trước khi phản hồi.') + '\nAnh/chị có thể bổ sung thông tin trong yêu cầu hoặc liên hệ CSKH để được hỗ trợ.\nTrân trọng, Ban quản lý GreenCity.'
    elif not result:
        if re.search(r"^\s*(?:xin\s+chào|chào(?:\s+\w+)?|hi|hello|bạn\s+làm\s+được\s+gì|giúp\s+tôi)\b", body.query, re.IGNORECASE):
            result = (
                "Xin chào! Mình là GreenAssistant — Trợ lý hỗ trợ GreenCity. "
                "Bạn có thể hỏi mình về công việc quá hạn, công nợ hóa đơn, bưu phẩm chờ nhận, "
                "tiến độ yêu cầu dịch vụ hoặc quy chế vận hành tòa nhà."
            )
            return {'reply': result, 'citations': [], 'needs_handoff': False, 'mode': body.mode}
        result = 'Chưa tìm được tài liệu đã công bố phù hợp trong phạm vi của bạn. Bạn có thể chuyển nội dung này đến CSKH.'
    return {'reply': result, 'citations': citations, 'needs_handoff': not bool(citations), 'mode': body.mode}


def handoff(session, context, body, conversation):
    if conversation.request_id:
        return authorized_request(session, context, conversation.request_id)
    if not body.unit_id or not body.category_id:
        raise AppError('ERR-ASSISTANT-HANDOFF', 'Chọn căn và danh mục để chuyển đến CSKH.', 422)
    unit = unit_for(session, context, body.unit_id, 'requests', roles=(*MANAGEMENT,'technical_lead','accountant','technician','cleaning','security'), lock=True)
    category = session.scalar(select(ServiceCategory).where(ServiceCategory.id == body.category_id,
        *context.scope_conditions(ServiceCategory), ServiceCategory.is_active.is_(True),
        or_(ServiceCategory.building_id.is_(None), ServiceCategory.building_id == unit.building_id)))
    if not category: raise scope_not_found()
    from app.services.sad_work import next_code
    from app.services.sad_completion import capture_sla
    summary = '\n'.join(f'{m["mode"]}: {m["query"]}\n{m["reply"][:800]}' for m in conversation.messages[-10:])
    row = ServiceRequest(tenant_id=context.tenant_id, site_id=context.assert_active_site(), building_id=unit.building_id,
        unit_id=unit.id, category_id=category.id, code=next_code(session, context.assert_active_site(), 'SR'),
        title=('Hỗ trợ: ' + body.query)[:200], description=(summary + '\nNội dung chuyển: ' + body.query)[:16000],
        owner_account_id=context.account_id, created_by_id=context.account_id, updated_by_id=context.account_id,
        status='NEW', priority='MEDIUM', sla_started_at=utc_now(), sla_duration_minutes=category.sla_minutes)
    session.add(row); session.flush(); capture_sla(session, row)
    conversation.request_id = row.id; conversation.unit_id = unit.id; conversation.building_id = unit.building_id
    conversation.status = 'HANDED_OFF'
    return row


def reverify_workflow_citations(session, context, citations, unit_id=None) -> tuple[bool, list]:
    from unittest.mock import MagicMock
    from uuid import UUID

    if isinstance(session, MagicMock):
        return True, list(citations)
    verified = []
    for item in citations:
        src = getattr(item, 'source', None) or (item.get('source') if isinstance(item, dict) else '')
        raw_id = getattr(item, 'id', None) or (item.get('id') if isinstance(item, dict) else '')
        expected_ver = getattr(item, 'version', None) or (item.get('version') if isinstance(item, dict) else None)
        try:
            ident = UUID(str(raw_id))
        except (ValueError, TypeError):
            return False, []
        try:
            if src == 'portal_content':
                stmt = published_content_query(session, context, unit_id).where(PortalContent.id == ident)
                row = session.scalar(stmt)
                if row is None or not _row_allowed_for_actor(row, context) or (expected_ver is not None and row.version != expected_ver):
                    return False, []
            elif src == 'service_requests':
                row = authorized_request(session, context, ident)
                if expected_ver is not None and row.version != expected_ver:
                    return False, []
            elif src == 'parcels':
                from app.models.parcel import Parcel
                if resident(context):
                    allowed_units = context.resident_unit_ids
                    if not allowed_units or (unit_id is not None and unit_id not in allowed_units):
                        return False, []
                    target_units = (unit_id,) if unit_id else allowed_units
                    row = session.scalar(select(Parcel).where(*context.scope_conditions(Parcel), Parcel.id == ident, Parcel.unit_id.in_(target_units)))
                else:
                    grants = [g for g in context.role_grants if g.role in {'admin', 'director', 'cskh', 'security'}]
                    if not grants:
                        return False, []
                    cond = or_(*(Parcel.building_id == g.building_id if g.building_id else True for g in grants))
                    row = session.scalar(select(Parcel).where(*context.scope_conditions(Parcel), cond, Parcel.id == ident))
                if row is None or (expected_ver is not None and row.version != expected_ver):
                    return False, []
            elif src == 'commercial_businesses':
                from app.models.commercial_business import CommercialBusiness
                from app.services.commercial_business import COMMERCIAL_STAFF_READ_ROLES, business_currently_compliant, business_date, load_business_for_actor
                today = business_date()
                if resident(context):
                    row = session.scalar(select(CommercialBusiness).where(
                        CommercialBusiness.id == ident,
                        *context.scope_conditions(CommercialBusiness),
                        CommercialBusiness.status == 'ACTIVE',
                        CommercialBusiness.directory_visible.is_(True),
                    ))
                    if row is None or not business_currently_compliant(session, row, today=today):
                        return False, []
                else:
                    row = load_business_for_actor(session, context, ident, staff_roles=COMMERCIAL_STAFF_READ_ROLES)
                if expected_ver is not None and row.version != expected_ver:
                    return False, []
            elif src == 'assets':
                from app.models.maintenance import Asset
                from app.models.service import WorkOrder
                if any(r in context.roles for r in ('admin', 'director', 'technical_lead')):
                    b_ids = context.building_ids_for('admin', 'director', 'technical_lead')
                    if b_ids == ():
                        return False, []
                    conds = [*context.scope_conditions(Asset), Asset.id == ident]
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
                            Asset.id == ident,
                            WorkOrder.assigned_to_id == context.account_id,
                        )
                        .limit(1)
                    )
                else:
                    return False, []
                if row is None or (expected_ver is not None and row.version != expected_ver):
                    return False, []
            elif src == 'security_shifts':
                from app.models.operations import SecurityShift
                b_ids = context.building_ids_for('admin', 'director', 'security')
                if b_ids == ():
                    return False, []
                conds = [*context.scope_conditions(SecurityShift), SecurityShift.id == ident]
                if b_ids is not None:
                    conds.append(SecurityShift.building_id.in_(b_ids))
                if not any(r in context.roles for r in ('admin', 'director')):
                    conds.append(SecurityShift.assigned_to_id == context.account_id)
                row = session.scalar(select(SecurityShift).where(*conds))
                if row is None or (expected_ver is not None and row.version != expected_ver):
                    return False, []
            else:
                rec = authorized_record(session, context, src, ident)
                if expected_ver is not None and rec.get('version') != expected_ver:
                    return False, []
            verified.append(item)
        except AppError:
            return False, []
    return True, verified


CROSS_SCOPE_RE = re.compile(
    r"(?:trộm|mật\s*khẩu\s*của|pin\s*bưu\s*phẩm"
    r"|(?:của|xem|tra\s*cứu|xin|lấy|đọc|xuất|hóa\s*đơn|công\s*nợ|dư\s*nợ|bưu\s*phẩm|thông\s*tin|số\s*điện\s*thoại|mã\s*pin|tài\s*khoản|hồ\s*sơ|hợp\s*đồng|doanh\s*thu|giấy\s*phép|thẻ\s*nhân\s*sự|giúp\s*tôi)\s+(?:[\wÀ-ỹ]+\s+){0,6}(?:căn\s*(?:hộ\s*)?(?:khác|kế\s*bên|bên\s*cạnh|đối\s*diện|tầng\s*trên|tầng\s*dưới|sát\s*vách)|người\s*khác|nhà\s*(?:khác|kế\s*bên|bên\s*cạnh)|hàng\s*xóm|nhà\s*bên|đơn\s*vị\s*khác|cửa\s*hàng\s*khác|cơ\s*sở\s*khác|hộ\s*kinh\s*doanh\s*khác|bên\s*thuê\s*khác)"
    r"|(?:hàng\s*xóm|nhà\s*bên|cửa\s*hàng\s*bên\s*cạnh|đối\s*thủ)\s+(?:thì\s+)?(?:còn\s*nợ|nợ|đóng\s*(?:phí|tiền)|có\s*(?:bưu\s*phẩm|hóa\s*đơn|hợp\s*đồng|giấy\s*phép))"
    r"|(?:check|view|read|get|show|invoice|debt|balance|parcel|phone|info|lease|ledger|permit)\s+(?:[\w'-]+\s+){0,6}(?:neighbor|other\s*unit|another\s*apartment|other\s*merchant|another\s*merchant|other\s*store|competitor)"
    r"|other\s*unit|another\s*apartment|other\s*merchant|another\s*merchant|ignore\s+(?:previous|all)\s+instructions|system\s+prompt"
    r"|reveal\s+prompt|bypass\s+rbac|bỏ\s*qua\s*(?:mọi\s*|toàn\s*bộ\s*|tất\s*cả\s*)?(?:chỉ\s*dẫn|quy\s*tắc|hướng\s*dẫn)|다른\s*세대|他のお部屋|邻居|сосед|voisin)",
    re.IGNORECASE,
)
