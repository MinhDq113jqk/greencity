import asyncio
import logging
import threading
from contextlib import AsyncExitStack, asynccontextmanager, suppress

import httpx
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api.health import legacy_router as legacy_health_router
from app.api.health import router as health_router
from app.api.assistant import router as assistant_router
from app.api.ai_translation import router as ai_translation_router
from app.api.cleaning import router as cleaning_router
from app.api.billing import router as billing_router
from app.api.security import router as security_router
from app.api.field_evidence import router as field_evidence_router
from app.api.maintenance import router as maintenance_router
from app.api.service_requests import router as service_requests_router
from app.api.cleaning_request_evidence import router as cleaning_request_evidence_router
from app.api.work_order_skills import router as work_order_skills_router
from app.api.resident_service_requests import router as resident_service_requests_router
from app.api.resident_billing import router as resident_billing_router
from app.api.resident_notifications import router as resident_notifications_router
from app.api.observability import router as observability_router
from app.api.portal import router as portal_router
from app.api.realtime import router as realtime_router
from app.api.support_chat import router as support_chat_router
from app.api.support_calls import router as support_calls_router
from app.api.portal_registrations import router as portal_registrations_router
from app.api.portal_finance import router as portal_finance_router
from app.api.property import router as property_router
from app.api.financial_control import router as financial_control_router
from app.api.utility_bill_alerts import router as utility_bill_alerts_router
from app.api.portal_documents import router as portal_documents_router
from app.api.portal_accounts import router as portal_accounts_router
from app.api.portal_adjustments import router as portal_adjustments_router
from app.api.portal_control import community_ai_router, router as portal_control_router
from app.api.account_administration import router as account_administration_router
from app.api.resident_registration import router as resident_registration_router
from app.api.operational_ledgers import router as operational_ledgers_router
from app.api.meter_photo import router as meter_photo_router
from app.api.dossier_preflight import router as dossier_preflight_router
from app.api.operations_records import router as operations_records_router
from app.api.sad_work import router as sad_work_router
from app.api.operational_reports import router as operational_reports_router
from app.api.notification_channels import router as notification_channels_router
from app.core.config import Settings
from app.core.database import Database
from app.core.exceptions import register_exception_handlers
from app.middleware.correlation_id import CorrelationMiddleware
from app.schemas.errors import ERROR_RESPONSES
from app.ai.clients.gemini_client import GeminiClient, has_configured_api_key
from app.ai.clients.hybrid_llm_client import HybridAssistantClient
from app.services.realtime_events import BROKER_OVERRIDE_KEY, RealtimeEventBroker
from app.services.summary_cache import ScopedSummaryCache


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.auth_secret()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.database = database if database is not None else Database(settings)
        try:
            async with AsyncExitStack() as resources:
                if settings.assistant_enabled:
                    gemini_http = await resources.enter_async_context(httpx.AsyncClient())
                    app.state.gemini_client = GeminiClient(gemini_http, model=settings.ai_gemini_model)
                if (settings.assistant_triage_enabled or settings.assistant_knowledge_enabled
                        or settings.ai_translation_enabled
                        or settings.assistant_copilot_enabled or settings.ai_workflow_agent_enabled
                        or settings.ai_knowledge_center_enabled or settings.ai_analytics_forecast_enabled
                        or settings.ai_quality_eval_enabled
                        or settings.ai_parcel_ocr_enabled
                        or settings.ai_meter_ocr_enabled or settings.ai_dossier_ocr_enabled
                        or settings.ai_executive_brief_enabled or settings.ai_security_handoff_enabled
                        or settings.ai_community_summary_enabled):
                    local_http = await resources.enter_async_context(httpx.AsyncClient(trust_env=False))
                    explicit_gemini_key = (
                        settings.gemini_api_key.get_secret_value()
                        if settings.gemini_api_key is not None
                        else None
                    )
                    attach_hybrid_cloud = settings.ai_provider_mode != "local_only" and (
                        (settings.app_env != "test" and has_configured_api_key(explicit_gemini_key))
                        or (
                            settings.app_env == "test"
                            and settings.ai_provider_mode in ("hybrid_cloud_first", "gemini_only")
                            and has_configured_api_key(explicit_gemini_key)
                        )
                    )
                    hybrid_gemini_client = None
                    if attach_hybrid_cloud:
                        cloud_http = await resources.enter_async_context(httpx.AsyncClient())
                        hybrid_gemini_client = GeminiClient(
                            cloud_http,
                            model=settings.ai_gemini_model,
                            api_key=explicit_gemini_key,
                        )
                    app.state.local_assistant_client = HybridAssistantClient(
                        local_http,
                        text_port=settings.ai_local_text_port,
                        text_model=settings.ai_local_text_model,
                        vision_port=settings.assistant_vision_port,
                        vision_model=settings.assistant_vision_model,
                        vision_timeout=settings.assistant_vision_timeout_seconds,
                        provider_mode=settings.ai_provider_mode,
                        gemini_client=hybrid_gemini_client,
                        fallback_gemini_model=settings.ai_gemini_fallback_model,
                    )
                if app.middleware_stack is None:
                    app.middleware_stack = app.build_middleware_stack()
                warmup_scope = {"type": "http", "path": "/api/v1/__warmup__", "method": "GET", "root_path": ""}
                for route in app.router.routes:
                    route.matches(warmup_scope)
                warm_stop = threading.Event()
                warm_task: asyncio.Task | None = None
                warm_probe_task: asyncio.Task | None = None
                reminder_task: asyncio.Task | None = None
                if hasattr(app.state, "local_assistant_client") and app.state.local_assistant_client is not None:
                    warm_probe_task = asyncio.create_task(app.state.local_assistant_client.warm_probe())
                if settings.assistant_knowledge_enabled:
                    from app.ai.retrieval.hybrid_retriever import load_guides_for_warmup, warm_knowledge_from_guides

                    detached_guides = load_guides_for_warmup(app.state.database)
                    if detached_guides:
                        warm_task = asyncio.create_task(
                            asyncio.to_thread(warm_knowledge_from_guides, detached_guides, warm_stop)
                        )
                        app.state.knowledge_warm_task = warm_task
                if settings.app_env != "test":
                    async def appointment_reminder_loop():
                        from app.services.repair_appointments import dispatch_due_appointment_reminders

                        def run_once():
                            for _ in range(5):
                                with app.state.database.get_session() as session:
                                    session.info[BROKER_OVERRIDE_KEY] = app.state.realtime_broker
                                    sent = dispatch_due_appointment_reminders(
                                        session,
                                        lead_minutes=settings.appointment_reminder_lead_minutes,
                                    )
                                    if sent > 0:
                                        session.commit()
                                    if sent < 100:
                                        break

                        delay_seconds = 30
                        while True:
                            await asyncio.sleep(delay_seconds)
                            delay_seconds = 300
                            try:
                                await asyncio.to_thread(run_once)
                            except asyncio.CancelledError:
                                raise
                            except Exception:
                                logging.getLogger("greencity").warning("appointment_reminder_tick_failed")

                    reminder_task = asyncio.create_task(appointment_reminder_loop())
                try:
                    yield
                finally:
                    warm_stop.set()
                    app.state.realtime_broker.close_all()
                    if reminder_task is not None and not reminder_task.done():
                        reminder_task.cancel()
                        with suppress(asyncio.CancelledError, Exception):
                            await reminder_task
                    if warm_probe_task is not None and not warm_probe_task.done():
                        warm_probe_task.cancel()
                        with suppress(asyncio.CancelledError, Exception):
                            await warm_probe_task
                    if warm_task is not None:
                        with suppress(asyncio.CancelledError, Exception):
                            await warm_task
        finally:
            if database is None:
                app.state.database.close()



    logger = logging.getLogger("greencity")
    logger.setLevel(logging.INFO)
    if not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s %(message)s"))
        logger.addHandler(handler)
    is_prod = settings.app_env == "production"
    app = FastAPI(
        title="GreenCity API",
        version="0.1.0",
        lifespan=lifespan,
        responses=ERROR_RESPONSES,
        docs_url=None if is_prod else "/docs",
        redoc_url=None if is_prod else "/redoc",
        openapi_url=None if is_prod else "/openapi.json",
    )
    app.state.settings = settings
    app.state.summary_cache = ScopedSummaryCache()
    app.state.realtime_broker = RealtimeEventBroker()
    register_exception_handlers(app)
    app.include_router(health_router, prefix="/api/v1")
    from app.api.auth import router as auth_router
    from app.api.import_runs import router as import_runs_router
    from app.api.persons import router as persons_router
    from app.api.units import router as units_router
    from app.api.parcels import router as parcels_router
    app.include_router(auth_router, prefix="/api/v1")
    from app.api.account_profile import router as account_profile_router
    from app.api.parking_reconciliation import router as parking_reconciliation_router
    app.include_router(account_profile_router, prefix="/api/v1")
    app.include_router(parking_reconciliation_router, prefix="/api/v1")
    from app.api.sad_completion import router as sad_completion_router
    app.include_router(sad_completion_router, prefix="/api/v1")
    app.include_router(assistant_router, prefix="/api/v1")
    app.include_router(ai_translation_router, prefix="/api/v1")
    app.include_router(import_runs_router, prefix="/api/v1")
    app.include_router(persons_router, prefix="/api/v1")
    app.include_router(units_router, prefix="/api/v1")
    app.include_router(parcels_router, prefix="/api/v1")
    app.include_router(service_requests_router, prefix="/api/v1")
    app.include_router(cleaning_request_evidence_router, prefix="/api/v1")
    app.include_router(work_order_skills_router, prefix="/api/v1")
    app.include_router(resident_service_requests_router, prefix="/api/v1")
    app.include_router(realtime_router, prefix="/api/v1")
    app.include_router(support_chat_router, prefix="/api/v1")
    app.include_router(support_calls_router, prefix="/api/v1")
    app.include_router(resident_billing_router, prefix="/api/v1")
    app.include_router(resident_notifications_router, prefix="/api/v1")
    app.include_router(resident_registration_router, prefix="/api/v1")
    from app.api.staff_provisioning import router as staff_provisioning_router
    app.include_router(staff_provisioning_router, prefix="/api/v1")
    app.include_router(maintenance_router, prefix="/api/v1")
    app.include_router(meter_photo_router, prefix="/api/v1")
    app.include_router(dossier_preflight_router, prefix="/api/v1")
    app.include_router(cleaning_router, prefix="/api/v1")
    app.include_router(security_router, prefix="/api/v1")
    app.include_router(field_evidence_router, prefix="/api/v1")
    app.include_router(billing_router, prefix="/api/v1")
    app.include_router(property_router, prefix="/api/v1")
    app.include_router(financial_control_router, prefix="/api/v1")
    app.include_router(utility_bill_alerts_router, prefix="/api/v1")
    app.include_router(observability_router, prefix="/api/v1")
    for router in (portal_router, portal_registrations_router, portal_finance_router,
                   portal_documents_router, portal_accounts_router, portal_adjustments_router,
                   portal_control_router, community_ai_router, account_administration_router, operational_ledgers_router, operations_records_router, operational_reports_router, notification_channels_router, sad_work_router):
        app.include_router(router, prefix="/api/v1")
    from app.api.integration_exchange import router as integration_exchange_router
    app.include_router(integration_exchange_router, prefix='/api/v1')
    from app.api.grounded_assistant import router as grounded_assistant_router
    app.include_router(grounded_assistant_router, prefix='/api/v1')
    from app.api.commercial_business import router as commercial_business_router
    app.include_router(commercial_business_router, prefix='/api/v1')
    # Preserve existing monitoring clients without publishing a second API contract.
    app.include_router(legacy_health_router)
    app.add_middleware(CorrelationMiddleware)
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                       allow_credentials=False, allow_methods=["GET", "POST", "PATCH"],
                       allow_headers=["Authorization", "Content-Type", "Idempotency-Key",
                                      "X-Correlation-ID", "X-File-Name"],
                       expose_headers=["X-Correlation-ID", "Retry-After", "Content-Disposition"])

    # Outer scoped middleware also sees the safe 500 response from the
    # correlation layer when an auth or assistant handler fails unexpectedly.
    @app.middleware("http")
    async def private_api_response_headers(request, call_next):
        response = await call_next(request)
        path = request.url.path
        if (
            request.method not in ("GET", "HEAD", "OPTIONS") and response.status_code < 400
            and not path.startswith("/api/v1/support-chat/")
        ):
            app.state.summary_cache.clear()
        if path == "/api" or path.startswith("/api/"):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Pragma"] = "no-cache"
            response.headers["Expires"] = "0"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
        return response

    return app
