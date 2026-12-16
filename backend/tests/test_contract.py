"""Foundation contract tests, not authentication or business-scope acceptance."""
import logging
import secrets
from unittest.mock import Mock
from uuid import UUID, uuid4

import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from app.core.config import Settings
from app.core.database import Database
from app.core.exceptions import AppError
from app.main import create_app
from app.schemas.errors import ErrorEnvelope


class Payload(BaseModel):
    count: int


@pytest.fixture
def contract_client():
    config = Settings(_env_file=None, app_env="test",
                      database_url="postgresql://fixture@db.invalid/fixture", secret_key=secrets.token_urlsafe(32))
    database = Mock(spec=Database)
    app = create_app(config, database)

    # Test-only probes exercise shared handlers; these are NOT production routes.
    @app.post("/api/v1/contract-probe")
    def probe(payload: Payload):
        return payload

    @app.get("/api/v1/error-probe/{status}")
    def error_probe(status: int):
        if status == 404:
            raise AppError("ERR-SCOPE-NOTFOUND", "Không tìm thấy dữ liệu.", 404)
        raise HTTPException(status, detail="private-marker", headers={
            "WWW-Authenticate": "Bearer",
        } if status == 401 else None)

    with TestClient(app) as http:
        yield http, database


def assert_error(response, code):
    body = response.json()
    ErrorEnvelope.model_validate(body)
    assert set(body) == {"error"}
    assert set(body["error"]) == {"code", "message", "correlation_id"}
    assert body["error"]["code"] == code
    assert body["error"]["correlation_id"] == response.headers["x-correlation-id"]
    UUID(body["error"]["correlation_id"])
    assert "private-marker" not in response.text


def test_versioned_health_and_legacy_alias(contract_client):
    http, database = contract_client
    for path in ("/api/v1/health", "/health"):
        response = http.get(path)
        assert response.status_code == 200
        assert response.json() == {"status": "ok", "database": "connected"}
        UUID(response.headers["x-correlation-id"])
    assert database.ping.call_count == 2


def test_production_openapi_only_publishes_versioned_health(contract_client):
    http, _ = contract_client
    paths = http.get("/openapi.json").json()["paths"]
    assert "/api/v1/health" in paths
    assert "/health" not in paths


PORTAL_METHODS = {
    '/api/v1/portal/operations/commercial-ledgers': {'get'},
    '/api/v1/portal/control/integrations/contract': {'get'},
    '/api/v1/portal/control/integrations/{identifier}/configure': {'post'},
    '/api/v1/portal/control/integrations/{identifier}/sources': {'post'},
    '/api/v1/portal/control/integrations/{identifier}/received': {'get'},
    '/api/v1/portal/control/integrations/{identifier}/readings': {'post'},
    '/api/v1/portal/control/integrations/{identifier}/bank-transactions': {'post'},
    '/api/v1/portal/control/integrations/{identifier}/parking-events': {'post'},
    '/api/v1/portal/control/deliveries/{identifier}/package': {'get'},
    '/api/v1/portal/assistant/options': {'get'},
    '/api/v1/portal/assistant/conversations': {'get'},
    '/api/v1/portal/assistant/support': {'post'},
    '/api/v1/portal/assistant/knowledge': {'post'},
    '/api/v1/portal/assistant/workflow': {'post'},
    '/api/v1/portal/assistant/workflow/stream': {'post'},
    '/api/v1/portal/assistant/workflow/resume': {'post'},
    '/api/v1/portal/assistant/sources/{source}/{identifier}': {'get'},
    '/api/v1/portal/assistant/knowledge-admin/governance': {'get'},
    '/api/v1/portal/assistant/knowledge-admin/upload': {'post'},
    '/api/v1/portal/assistant/knowledge-admin/preview': {'post'},
    '/api/v1/portal/assistant/knowledge-admin/versions/{identifier}': {'get'},
    '/api/v1/portal/assistant/knowledge-admin/sync/{identifier}': {'post'},
    '/api/v1/portal/assistant/knowledge-admin/reindex-all': {'post'},
    '/api/v1/portal/assistant/knowledge-admin/unanswered/{identifier}/resolve': {'post'},
    '/api/v1/portal/assistant/memories': {'get', 'post'},
    '/api/v1/portal/assistant/memories/clear': {'post'},
    '/api/v1/portal/assistant/memories/{identifier}/delete': {'post'},
    '/api/v1/portal/assistant/analytics-forecast': {'get'},
    '/api/v1/portal/assistant/quality-evaluation': {'get'},
    '/api/v1/portal/assistant/quality-evaluation/run': {'post'},
    '/api/v1/portal/control/job-runs/{identifier}/actions': {'post'},
    '/api/v1/portal/completion-options': {'get'},
    '/api/v1/portal/content/{identifier}/revision': {'post'},
    '/api/v1/portal/content/{identifier}/chain': {'get'},
    '/api/v1/portal/content/{identifier}/minutes': {'post'},
    '/api/v1/portal/community-tasks': {'get'},
    '/api/v1/portal/community-tasks/{identifier}/actions': {'post'},
    '/api/v1/portal/sla-policies': {'post', 'get'},
    '/api/v1/portal/sla-policies/{identifier}/actions': {'post'},
    '/api/v1/portal/requests/{identifier}/control': {'post', 'get'},
    '/api/v1/portal/service-quality': {'get'},
    '/api/v1/portal/init-datasets': {'post', 'get'},
    '/api/v1/portal/init-datasets/{identifier}': {'get'},
    '/api/v1/portal/init-datasets/{identifier}/actions': {'post'},
    '/api/v1/portal/sources/{source}/{identifier}': {'get'},
    '/api/v1/portal/capabilities': {'get'},
    '/api/v1/portal/control/reports/{identifier}/sources/{source}/{source_id}': {'get'},
    '/api/v1/portal/account-profile': {'get', 'post'},
    '/api/v1/portal/account-profile/language': {'post'},
    '/api/v1/portal/account-profile/email/request': {'post'},
    '/api/v1/portal/account-profile/email/confirm': {'post'},
    '/api/v1/portal/control/permission-catalog': {'get'},
    '/api/v1/portal/control/access-reviews': {'get', 'post'},
    '/api/v1/portal/control/access-reviews/{identifier}/resolve': {'post'},
    '/api/v1/portal/control/parking-usage': {'get', 'post'},
    '/api/v1/portal/control/parking-reconciliations': {'get', 'post'},
    '/api/v1/portal/control/parking-reconciliations/{identifier}': {'get'},
    '/api/v1/portal/control/parking-discrepancies/{identifier}/resolve': {'post'},
    '/api/v1/portal/property/buildings': {'get'},
    '/api/v1/portal/operations/eligible-workers': {'get'},
    '/api/v1/portal/operations/meter-assignments': {'get', 'post'},
    '/api/v1/portal/operations/meter-assignments/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/master-data': {'get'},
    '/api/v1/portal/operations/treasury/{identifier}/comparison': {'get'},
    '/api/v1/portal/operations/my-work': {'get'},
    '/api/v1/portal/operations/my-work/{identifier}/acknowledge': {'post'},
    '/api/v1/portal/operations/work-order-skills': {'get'},
    '/api/v1/portal/operations/work-order-skills/{building_id}/categories/{category_id}': {'post'},
    '/api/v1/portal/operations/work-order-skills/{building_id}/asset-types': {'post'},
    '/api/v1/portal/operations/work-order-skills/assets/{asset_id}/type': {'post'},
    '/api/v1/portal/operations/work-order-skills/staff/{profile_id}': {'post'},
    '/api/v1/portal/operations/my-schedule': {'get'},
    '/api/v1/portal/operations/my-schedule/entries': {'post'},
    '/api/v1/portal/operations/my-schedule/entries/{identifier}/edit': {'post'},
    '/api/v1/portal/operations/my-schedule/entries/{identifier}/cancel': {'post'},
    '/api/v1/portal/operations/records/{identifier}/contract-progress': {'get'},
    '/api/v1/portal/operations/assets/{identifier}/summary': {'get'},
    '/api/v1/portal/control/access-cards': {'get', 'post'},
    '/api/v1/portal/control/access-cards/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/records/{identifier}/progress': {'get'},
    '/api/v1/portal/operations/readings/{identifier}/billing': {'post'},
    '/api/v1/portal/control/accounts': {'get'},
    '/api/v1/portal/control/accounts/{identifier}/actions': {'post'},
    '/api/v1/portal/control/accounts/{identifier}/sessions': {'get'},
    '/api/v1/portal/control/card-blanks': {'get', 'post'},
    '/api/v1/portal/control/card-blanks/{identifier}/actions': {'post'},
    '/api/v1/portal/control/catalog': {'get'},
    '/api/v1/portal/control/content/{identifier}/responses': {'get', 'post'},
    '/api/v1/portal/control/credentials/{identifier}/scope': {'post'},
    '/api/v1/portal/control/deliveries': {'get'},
    '/api/v1/portal/control/deliveries/{identifier}/actions': {'post'},
    '/api/v1/portal/control/documents/bundle': {'post'},
    '/api/v1/portal/control/history/{parent_type}/{identifier}': {'get'},
    '/api/v1/portal/control/integrations': {'get', 'post'},
    '/api/v1/portal/control/integrations/{identifier}/queue': {'post'},
    '/api/v1/portal/control/invitations': {'get', 'post'},
    '/api/v1/portal/control/invitations/{identifier}/send': {'post'},
    '/api/v1/portal/control/job-runs': {'get'},
    '/api/v1/portal/control/jobs': {'get', 'post'},
    '/api/v1/portal/control/jobs/{identifier}/actions': {'post'},
    '/api/v1/portal/control/notification-deliveries': {'get'},
    '/api/v1/portal/control/notification-deliveries/{identifier}/actions': {'post'},
    '/api/v1/portal/control/notification-deliveries/{identifier}/send': {'post'},
    '/api/v1/portal/control/notifications/{identifier}/ack': {'post'},
    '/api/v1/portal/control/parking-slots': {'get', 'post'},
    '/api/v1/portal/control/parking-slots/{identifier}/actions': {'post'},
    '/api/v1/portal/control/preferences': {'get', 'post'},
    '/api/v1/portal/control/reports': {'get', 'post'},
    '/api/v1/portal/control/reports/{identifier}': {'get'},
    '/api/v1/portal/control/reports/{identifier}/download': {'get'},
    '/api/v1/portal/control/templates': {'get', 'post'},
    '/api/v1/portal/control/templates/{identifier}/send': {'post'},
    '/api/v1/portal/control/vehicles/{identifier}/change': {'post'},
    '/api/v1/portal/control/visitor-parking': {'get', 'post'},
    '/api/v1/portal/control/visitor-parking/{identifier}/actions': {'post'},
    '/api/v1/portal/invitations/{identifier}/accept': {'post'},
    '/api/v1/portal/operations/catalog': {'get'},
    '/api/v1/portal/operations/expenses': {'get', 'post'},
    '/api/v1/portal/operations/expenses/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/meters': {'get', 'post'},
    '/api/v1/portal/operations/meters/reading-options': {'get'},
    '/api/v1/portal/operations/meters/{identifier}/reconciliation': {'get'},
    '/api/v1/portal/operations/options': {'get'},
    '/api/v1/portal/operations/readings': {'get', 'post'},
    '/api/v1/portal/operations/readings/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/readings/{identifier}/consumption-assessment': {'get'},
    '/api/v1/portal/operations/records': {'get', 'post'},
    '/api/v1/portal/operations/records/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/resident-records': {'get'},
    '/api/v1/portal/operations/resident-records/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/stock': {'get', 'post'},
    '/api/v1/portal/operations/stock-movements': {'get', 'post'},
    '/api/v1/portal/operations/stock-movements/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/treasury': {'get', 'post'},
    '/api/v1/portal/operations/treasury-movements': {'get'},
    '/api/v1/portal/operations/treasury/{identifier}/actions': {'post'},
    '/api/v1/portal/operations/treasury/{identifier}/reconciliation': {'get'},
    '/api/v1/portal/property/persons': {'post', 'get'},
    '/api/v1/portal/property/persons/search': {'post'},
    '/api/v1/portal/property/duplicates': {'get'},
    '/api/v1/portal/property/units/{unit_id}/history': {'get'},
    '/api/v1/portal/property/leases': {'get'},
    '/api/v1/portal/property/nodes': {'post', 'get'},
    '/api/v1/portal/property/nodes/search': {'get'},
    '/api/v1/portal/property/nodes/{identifier}/actions': {'post'},
    '/api/v1/portal/property/units': {'post'},
    '/api/v1/portal/finance/reviews': {'get'},
    '/api/v1/portal/finance/commands': {'post', 'get'},
    '/api/v1/portal/finance/receipt-tracking': {'get'},
    '/api/v1/portal/finance/counter-lookup': {'get'},
    '/api/v1/portal/finance/records-lookup': {'get'},
    '/api/v1/portal/finance/debt-reductions/source/{identifier}': {'get'},
    '/api/v1/portal/finance/debt-reductions/{identifier}': {'get'},
    '/api/v1/portal/finance/receipt-refunds/source/{identifier}': {'get'},
    '/api/v1/portal/finance/receipt-refunds/{identifier}': {'get'},
    '/api/v1/portal/finance/receipt-refunds/{identifier}/preview': {'post'},
    '/api/v1/portal/finance/{resource}/{identifier}/history': {'get'},
    '/api/v1/portal/finance/reviews/{identifier}/actions': {'post'},
    '/api/v1/portal/finance/options': {'get'},
    '/api/v1/portal/finance/commands/preview': {'post'},
    '/api/v1/portal/finance/commands/{identifier}/actions': {'post'},
    '/api/v1/portal/finance/ar': {'post', 'get'},
    '/api/v1/portal/finance/ar/export': {'get'},
    '/api/v1/portal/finance/ar/batch-reminders': {'post'},
    '/api/v1/portal/finance/ar/{identifier}/actions': {'post'},
    '/api/v1/portal/finance/policies': {'post', 'get'},
    '/api/v1/portal/finance/policies/{identifier}/actions': {'post'},
    '/api/v1/portal/finance/delegations': {'post', 'get'},
    '/api/v1/portal/finance/delegations/{identifier}/actions': {'post'},
    '/api/v1/portal/finance/periods/{identifier}/delta': {'get'},
    '/api/v1/portal/finance/utility-bill-alerts': {'get'},
    '/api/v1/portal/finance/utility-bill-alerts/{identifier}': {'get'},
    '/api/v1/portal/finance/utility-bill-alerts/settings/{building_id}': {'get', 'post'},

    '/api/v1/auth/recovery/request': {'post'},
    '/api/v1/auth/recovery/complete': {'post'},
    '/api/v1/portal/jobs/tick': {'post'},
    '/api/v1/portal/options': {'get'},
    '/api/v1/portal/profile': {'get'},
    '/api/v1/portal/dossiers': {'get', 'post'},
    '/api/v1/portal/dossiers/{identifier}': {'get'},
    '/api/v1/portal/dossiers/{identifier}/actions': {'post'},
    '/api/v1/portal/dossiers/{identifier}/deposit': {'post'},
    '/api/v1/portal/resources': {'get', 'post'},
    '/api/v1/portal/resources/{identifier}/actions': {'post'},
    '/api/v1/portal/resources/{identifier}/availability': {'get'},
    '/api/v1/portal/resources/{identifier}/closures': {'get', 'post'},
    '/api/v1/portal/closures/{identifier}/actions': {'post'},
    '/api/v1/portal/deposits': {'get'},
    '/api/v1/portal/deposits/{identifier}/actions': {'post'},
    '/api/v1/portal/requests/{identifier}/messages': {'get', 'post'},
    '/api/v1/portal/vehicles': {'get', 'post'},
    '/api/v1/portal/vehicles/{identifier}/actions': {'post'},
    '/api/v1/portal/vehicles/{identifier}/credential': {'post'},
    '/api/v1/portal/credentials': {'get'},
    '/api/v1/portal/credentials/{identifier}/actions': {'post'},
    '/api/v1/portal/bookings': {'get', 'post'},
    '/api/v1/portal/bookings/{identifier}/actions': {'post'},
    '/api/v1/portal/enrollments': {'get', 'post'},
    '/api/v1/portal/enrollments/{identifier}/actions': {'post'},
    '/api/v1/portal/fee-sources': {'get'},
    '/api/v1/portal/fee-sources/{identifier}/preview': {'get'},
    '/api/v1/portal/fee-sources/{identifier}/post': {'post'},
    '/api/v1/portal/invoices': {'get'},
    '/api/v1/portal/invoices/{invoice_id}/download': {'get'},
    '/api/v1/portal/payment-demo/{invoice_id}': {'get'},
    '/api/v1/portal/payment-intents': {'get', 'post'},
    '/api/v1/portal/payment-intents/{identifier}': {'get'},
    '/api/v1/portal/payable-invoices': {'get'},
    '/api/v1/portal/payment-reminders': {'get'},
    '/api/v1/portal/payment-intents/{identifier}/query': {'post'},
    '/api/v1/portal/payment-intents/{identifier}/reconcile': {'post'},
    '/api/v1/portal/payments/vnpay/ipn': {'get'},
    '/api/v1/portal/payments/vietqr/api/token_generate': {'post'},
    '/api/v1/portal/payments/vietqr/bank/api/transaction-sync': {'post'},
    '/api/v1/portal/payments/vnpay/return': {'get'},
    '/api/v1/portal/adjustments': {'get', 'post'},
    '/api/v1/portal/adjustments/{identifier}/actions': {'post'},
    '/api/v1/portal/adjustments/{identifier}/provider': {'post'},
    '/api/v1/portal/documents': {'get', 'post'},
    '/api/v1/portal/documents/{identifier}/signed-link': {'get'},
    '/api/v1/portal/documents/{identifier}/download': {'get'},
    '/api/v1/portal/documents/{identifier}/actions': {'post'},
    '/api/v1/portal/content': {'get', 'post'},
    '/api/v1/portal/content/{identifier}/actions': {'post'},
    '/api/v1/portal/content/{identifier}/image': {'get', 'post'},
    '/api/v1/portal/recovery-requests': {'get'},
    '/api/v1/portal/recovery-requests/{identifier}/verify': {'post'},
    '/api/v1/portal/resident-registrations': {'post'},
    '/api/v1/portal/resident-registrations/link': {'post'},
    '/api/v1/portal/resident-registrations/apartment-links/resolve': {'post'},
    '/api/v1/portal/resident-registrations/owner/apartment-links': {'post'},
    '/api/v1/portal/resident-registrations/{identifier}/status': {'post'},
    '/api/v1/portal/resident-registrations/{identifier}/supplement': {'post'},
    '/api/v1/portal/resident-registrations/{identifier}/activate': {'post'},
    '/api/v1/portal/resident-registrations/owner': {'get'},
    '/api/v1/portal/resident-registrations/owner/{identifier}/confirm': {'post'},
    '/api/v1/portal/resident-registrations/review': {'get'},
    '/api/v1/portal/resident-registrations/review/{identifier}/decision': {'post'},
    '/api/v1/portal/resident-registrations/review/{identifier}/activation': {'post'},
    '/api/v1/portal/staff-provisioning/options': {'get'},
    '/api/v1/portal/staff-provisioning/heads': {'get'},
    '/api/v1/portal/staff-provisioning/heads/{identifier}': {'post'},
    '/api/v1/portal/staff-provisioning/invitations': {'get'},
    '/api/v1/portal/staff-provisioning/invitations/{identifier}/onboarding': {'get', 'post'},
    '/api/v1/portal/staff-provisioning/invitations/{identifier}/onboarding/shift': {'post'},
    '/api/v1/portal/staff-provisioning/invitations/{identifier}/counter': {'post'},
    '/api/v1/portal/staff-provisioning/invitations/{identifier}/revoke': {'post'},
}


def test_production_app_has_no_test_probes():
    config = Settings(_env_file=None, app_env="test",
                      database_url="postgresql://fixture@db.invalid/fixture", secret_key=secrets.token_urlsafe(32))
    app = create_app(config, Mock(spec=Database))
    expected = {
        "/api/v1/assets",
        "/api/v1/assets/{asset_id}",
        "/api/v1/assets/{asset_id}/maintenance-history",
        "/api/v1/attachments/{attachment_id}/content",
        "/api/v1/attachments/{attachment_id}/signed-link",
        "/api/v1/health",
        "/api/v1/readiness",
        "/api/v1/auth/login",
        "/api/v1/auth/me",
        "/api/v1/auth/switch-site",
        "/api/v1/auth/logout",
        "/api/v1/auth/logout-all",
        "/api/v1/auth/change-password",
        "/api/v1/assistant/chat",
        "/api/v1/assistant/service-requests/{request_id}/triage-suggestion",
        "/api/v1/assistant/service-requests/{request_id}/cskh-copilot",
        "/api/v1/ai/finance/unmatched-payments/options",
        "/api/v1/ai/finance/unmatched-payments/{unmatched_payment_id}/suggest-matches",
        "/api/v1/billing/accounts",
        "/api/v1/billing/accounts/{billing_account_id}",
        "/api/v1/billing/fee-policies",
        "/api/v1/billing/fee-policies/{fee_policy_id}/versions",
        "/api/v1/billing/fee-policies/{fee_policy_id}/versions/{version_id}/edit",
        "/api/v1/billing/invoices",
        "/api/v1/billing/invoices/{billing_invoice_id}",
        "/api/v1/billing/invoices/{billing_invoice_id}/void",
        "/api/v1/billing/payments",
        "/api/v1/billing/payments/{payment_id}/allocate",
        "/api/v1/billing/periods",
        "/api/v1/billing/periods/{accounting_period_id}/transition",
        "/api/v1/billing/runs",
        "/api/v1/billing/runs/{billing_run_id}/retry",
        "/api/v1/billing/unmatched-payments",
        "/api/v1/billing/unmatched-payments/auto-match",
        "/api/v1/billing/unmatched-payments/{unmatched_payment_id}/match",
        "/api/v1/billing/overpayment-credits",
        "/api/v1/cleaning/assignees",
        "/api/v1/cleaning/routes",
        "/api/v1/cleaning/shifts",
        "/api/v1/cleaning/tasks",
        "/api/v1/cleaning/tasks/{task_id}",
        "/api/v1/cleaning/tasks/{task_id}/accept",
        "/api/v1/cleaning/tasks/{task_id}/assign",
        "/api/v1/cleaning/tasks/{task_id}/cancel",
        "/api/v1/cleaning/tasks/{task_id}/checklist/{item_id}",
        "/api/v1/cleaning/tasks/{task_id}/missed",
        "/api/v1/cleaning/tasks/{task_id}/start",
        "/api/v1/cleaning/tasks/{task_id}/submit",
        "/api/v1/import-runs",
        "/api/v1/import-runs/template",
        "/api/v1/import-runs/{run_id}",
        "/api/v1/import-runs/{run_id}/apply",
        "/api/v1/import-runs/{run_id}/error-file",
        "/api/v1/import-runs/{run_id}/error-file/signed-link",
        "/api/v1/import-runs/{run_id}/preview",
        "/api/v1/import-runs/{run_id}/rows",
        "/api/v1/maintenance-occurrences/{occurrence_id}/defer",
        "/api/v1/maintenance/assigned-work-orders",
        "/api/v1/maintenance/assets",
        "/api/v1/maintenance/assets/{asset_id}/plans",
        "/api/v1/maintenance/buildings",
        "/api/v1/maintenance/occurrences",
        "/api/v1/maintenance/occurrences/{occurrence_id}",
        "/api/v1/maintenance-plans",
        "/api/v1/maintenance-plans/{plan_id}",
        "/api/v1/maintenance/scheduler/run",
        "/api/v1/audit-events",
        "/api/v1/dashboard",
        "/api/v1/dashboard/drill-down/{metric}",
        "/api/v1/ai/reports/executive-briefing",
        "/api/v1/ai/security/shift-handoff-summary",
        "/api/v1/ai/community/{content_id}/summarize-responses",
        "/api/v1/notifications",
        "/api/v1/notifications/{notification_id}/read",
        "/api/v1/outbox/events",
        "/api/v1/outbox/events/{event_id}/retry",
        "/api/v1/parcels",
        "/api/v1/ai/parcels/extract-label",
        "/api/v1/ai/meters/{meter_id}/read-photo",
        "/api/v1/ai/dossiers/{dossier_id}/preflight-check",
        "/api/v1/parcels/{parcel_id}",
        "/api/v1/parcels/{parcel_id}/case",
        "/api/v1/parcels/{parcel_id}/incident",
        "/api/v1/parcels/{parcel_id}/incident-link",
        "/api/v1/parcels/{parcel_id}/timeline",
        "/api/v1/parcels/{parcel_id}/evidence",
        "/api/v1/parcels/{parcel_id}/evidence/{attachment_id}/signed-link",
        "/api/v1/parcels/{parcel_id}/evidence/{attachment_id}/content",
        "/api/v1/parcels/{parcel_id}/ready",
        "/api/v1/parcels/{parcel_id}/handover",
        "/api/v1/parcels/{parcel_id}/exception",
        "/api/v1/pending-charges/{charge_id}/decision",
        "/api/v1/pending-charges/{charge_id}/post",
         "/api/v1/persons/{person_id}/units",
         "/api/v1/resident/service-requests",
         "/api/v1/resident/service-request-options",
         "/api/v1/resident/service-requests/{request_id}",
         "/api/v1/resident/service-requests/{request_id}/recheck",
         "/api/v1/resident/service-requests/{request_id}/evidence",
         "/api/v1/resident/service-requests/{request_id}/evidence/{attachment_id}/content",
         "/api/v1/resident/service-requests/{request_id}/evidence/{attachment_id}/signed-link",
         "/api/v1/resident/service-requests/{request_id}/timeline",
         "/api/v1/resident/billing/summary",
         "/api/v1/resident/billing/invoices",
         "/api/v1/resident/billing/payments",
         "/api/v1/resident/notifications",
         "/api/v1/resident/notifications/{notification_id}/read",
         "/api/v1/service-request-form-options",
        "/api/v1/service-requests",
        "/api/v1/service-requests/sla/run",
        "/api/v1/service-requests/{request_id}",
        "/api/v1/service-requests/{request_id}/close",
        "/api/v1/service-requests/{request_id}/duplicate-link",
        "/api/v1/service-requests/{request_id}/duplicate-suggestions",
        "/api/v1/service-requests/{request_id}/recheck-photo/{attachment_id}",
        "/api/v1/service-requests/{request_id}/triage",
        "/api/v1/service-requests/{request_id}/work-orders",
        "/api/v1/service-requests/{request_id}/assignees",
        "/api/v1/security/assignees",
        "/api/v1/security/dashboard",
        "/api/v1/security/incidents",
        "/api/v1/security/incidents/{incident_id}/escalations/{escalation_id}/acknowledgements",
        "/api/v1/security/incidents/{incident_id}/evidence",
        "/api/v1/security/incidents/{incident_id}/transition",
        "/api/v1/security/patrol-points",
        "/api/v1/security/patrol-windows/{window_id}/complete",
        "/api/v1/security/patrol-windows/{window_id}/logs",
        "/api/v1/security/patrol-windows/{window_id}/missed",
        "/api/v1/security/shifts",
        "/api/v1/security/shifts/{shift_id}",
        "/api/v1/security/shifts/{shift_id}/handoffs",
        "/api/v1/security/shifts/{shift_id}/start",
        "/api/v1/staff/overview",
        "/api/v1/staff/overview/queues/{key}",
        "/api/v1/security/shifts/{shift_id}/visitors",
        "/api/v1/units/import",
        "/api/v1/units/export",
        "/api/v1/units/search",
        "/api/v1/units/{unit_id}/360",
        "/api/v1/work-orders/{work_order_id}",
        "/api/v1/work-orders/{work_order_id}/accept",
        "/api/v1/work-orders/{work_order_id}/assign",
        "/api/v1/work-orders/{work_order_id}/cancel",
        "/api/v1/work-orders/{work_order_id}/checklist/{item_id}",
        "/api/v1/work-orders/{work_order_id}/close",
        "/api/v1/work-orders/{work_order_id}/cost-lines",
        "/api/v1/work-orders/{work_order_id}/evidence",
        "/api/v1/work-orders/{work_order_id}/resident-recheck-photo",
        "/api/v1/work-orders/{work_order_id}/assignees",
        "/api/v1/work-orders/{work_order_id}/reopen",
        "/api/v1/work-orders/{work_order_id}/request-rework",
        "/api/v1/work-orders/{work_order_id}/offers/{assignment_id}",
        "/api/v1/work-orders/{work_order_id}/start",
        "/api/v1/work-orders/{work_order_id}/submit",
    }
    dispatch_methods = {
        "/api/v1/ai/translate/options": {"get"},
        "/api/v1/ai/translate/record": {"post"},
        "/api/v1/ai/translate/preview": {"post"},
        "/api/v1/ai/work-orders/{work_order_id}/recommend-assignees": {"post"},
        "/api/v1/ai/work-orders/dispatch-metrics": {"get"},
        "/api/v1/ai/staff/recommended-queue": {"get"},
        "/api/v1/ai/maintenance/risk-insights": {"get"},
        "/api/v1/ai/maintenance/risk-insights/{asset_id}/incidents": {"get"},
    }
    workflow_methods = {
        "/api/v1/cleaning/tasks/{task_id}/evidence": {"get", "post"},
        "/api/v1/cleaning/tasks/{task_id}/evidence/{attachment_id}/content": {"get"},
        "/api/v1/cleaning/tasks/{task_id}/evidence/{attachment_id}/quality": {"post"},
        "/api/v1/work-orders/{work_order_id}/evidence/quality": {"get"},
        "/api/v1/work-orders/{work_order_id}/evidence/{attachment_id}/quality": {"post"},
        "/api/v1/service-requests/{request_id}/department-action": {"post"},
        "/api/v1/service-requests/{request_id}/evidence": {"get"},
        "/api/v1/service-requests/{request_id}/evidence/{attachment_id}/content": {"get"},
        "/api/v1/service-requests/{request_id}/cleaning-evidence": {"get", "post"},
        "/api/v1/service-requests/{request_id}/cleaning-evidence/{attachment_id}/content": {"get"},
        "/api/v1/service-requests/{request_id}/cleaning-evidence/{attachment_id}/quality": {"post"},
    }
    commercial_methods = {
        "/api/v1/commercial/amenity-proposals": {"get"},
        "/api/v1/commercial/amenity-proposals/ai-summary": {"get"},
        "/api/v1/commercial/amenity-proposals/{proposal_id}/actions": {"post"},
        "/api/v1/commercial/businesses": {"get", "post"},
        "/api/v1/commercial/businesses/{business_id}": {"get", "patch"},
        "/api/v1/commercial/businesses/{business_id}/actions": {"post"},
        "/api/v1/commercial/businesses/{business_id}/ai-copilot": {"post"},
        "/api/v1/commercial/businesses/{business_id}/change-representative": {"post"},
        "/api/v1/commercial/businesses/{business_id}/documents": {"get", "post"},
        "/api/v1/commercial/businesses/{business_id}/fitouts": {"post"},
        "/api/v1/commercial/businesses/{business_id}/invitations": {"post"},
        "/api/v1/commercial/businesses/{business_id}/invitations/{invitation_id}/actions": {"post"},
        "/api/v1/commercial/businesses/{business_id}/lease-ledger": {"get"},
        "/api/v1/commercial/businesses/{business_id}/licenses": {"get", "post"},
        "/api/v1/commercial/businesses/{business_id}/staff-cards": {"post"},
        "/api/v1/commercial/compliance-tasks": {"get"},
        "/api/v1/commercial/compliance-tasks/{task_id}/actions": {"post"},
        "/api/v1/commercial/documents/{document_id}/actions": {"post"},
        "/api/v1/commercial/documents/{document_id}/download": {"get"},
        "/api/v1/commercial/documents/{document_id}/signed-link": {"get"},
        "/api/v1/commercial/fitouts": {"get"},
        "/api/v1/commercial/fitouts/{fitout_id}/actions": {"post"},
        "/api/v1/commercial/fitouts/{fitout_id}/ai-copilot": {"post"},
        "/api/v1/commercial/licenses/{license_id}/actions": {"post"},
        "/api/v1/commercial/licenses/{license_id}/preflight": {"post"},
        "/api/v1/commercial/options": {"get"},
        "/api/v1/commercial/policies": {"get", "post"},
        "/api/v1/commercial/policies/{policy_id}/actions": {"post"},
        "/api/v1/commercial/staff-cards": {"get"},
        "/api/v1/commercial/staff-cards/{card_id}/actions": {"post"},
        "/api/v1/resident/amenity-proposals": {"get", "post"},
        "/api/v1/resident/amenity-proposals/check-similar": {"post"},
        "/api/v1/resident/amenity-proposals/{proposal_id}/votes": {"post"},
        "/api/v1/resident/amenity-proposals/{proposal_id}/votes/withdraw": {"post"},
        "/api/v1/resident/businesses": {"get"},
        "/api/v1/resident/businesses/recommendations": {"get"},
        "/api/v1/resident/businesses/{business_id}": {"get"},
    }
    appointment_methods = {
        "/api/v1/service-requests/{request_id}/appointment-availability": {"get"},
        "/api/v1/service-requests/{request_id}/appointment": {"post"},
        "/api/v1/service-requests/{request_id}/appointment/cancel": {"post"},
        "/api/v1/resident/service-requests/{request_id}/appointment/confirm": {"post"},
        "/api/v1/resident/service-requests/{request_id}/appointment/reschedule": {"post"},
    }
    support_chat_methods = {
        "/api/v1/realtime/events": {"get"},
        "/api/v1/support-chat/resident/{unit_id}": {"get"},
        "/api/v1/support-chat/resident/messages": {"post"},
        "/api/v1/support-chat/resident/attachments": {"post"},
        "/api/v1/support-chat/resident/conversations/{chat_id}/csat": {"post"},
        "/api/v1/support-chat/staff/inbox": {"get"},
        "/api/v1/support-chat/staff/duty/{action}": {"post"},
        "/api/v1/support-chat/staff/claim": {"post"},
        "/api/v1/support-chat/staff/conversations/{chat_id}/release": {"post"},
        "/api/v1/support-chat/staff/conversations/{chat_id}/messages": {"post"},
        "/api/v1/support-chat/staff/conversations/{chat_id}/attachments": {"post"},
        "/api/v1/support-chat/staff/conversations/{chat_id}/link-service-request": {"post"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/messages": {"get"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/messages/{sequence}/attachment": {"get"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/read": {"post"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/close": {"post"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/call": {"get", "post"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/call/ice": {"get"},
        "/api/v1/support-chat/{side}/conversations/{chat_id}/call/{call_id}/actions": {"post"},
    }
    paths = app.openapi()["paths"]
    field_methods = {
        "/api/v1/security/incidents/{incident_id}/evidence/photo": {"post"},
        "/api/v1/security/incidents/{incident_id}/evidence/{evidence_id}/content": {"get"},
        "/api/v1/portal/operations/records/{identifier}/subjects": {"get"},
        "/api/v1/portal/operations/records/{identifier}/evidence": {"get", "post"},
        "/api/v1/portal/operations/records/{identifier}/evidence/{attachment_id}/content": {"get"},
        "/api/v1/portal/operations/records/{identifier}/evidence/{attachment_id}/actions": {"post"},
    }
    methods_by_path = PORTAL_METHODS | dispatch_methods | workflow_methods | commercial_methods | appointment_methods | support_chat_methods | field_methods
    assert set(paths) == expected | set(methods_by_path)
    for path, methods in methods_by_path.items():
        assert set(paths[path]) == methods
    assert set(paths["/api/v1/assistant/service-requests/{request_id}/triage-suggestion"]) == {"post"}
    assert set(paths["/api/v1/assistant/service-requests/{request_id}/cskh-copilot"]) == {"post"}
    assert set(paths["/api/v1/service-requests/{request_id}/duplicate-link"]) == {"put"}
    assert set(paths["/api/v1/service-requests/{request_id}/duplicate-suggestions"]) == {"get"}
    assert set(paths['/api/v1/billing/fee-policies/{fee_policy_id}/versions/{version_id}/edit']) == {'post'}
    assert set(paths['/api/v1/billing/unmatched-payments/auto-match']) == {'post'}


def test_r6_resident_openapi_surface_has_only_intended_methods(contract_client):
    """Release contract: resident endpoints do not grow unreviewed write methods."""
    http, _ = contract_client
    paths = http.get("/openapi.json").json()["paths"]
    expected_methods = {
        "/api/v1/resident/service-requests": {"get", "post"},
        "/api/v1/resident/service-request-options": {"get"},
        "/api/v1/resident/service-requests/{request_id}": {"get", "patch"},
        "/api/v1/resident/service-requests/{request_id}/appointment/confirm": {"post"},
        "/api/v1/resident/service-requests/{request_id}/appointment/reschedule": {"post"},
        "/api/v1/resident/service-requests/{request_id}/recheck": {"post"},
        "/api/v1/resident/service-requests/{request_id}/timeline": {"get"},
        "/api/v1/resident/service-requests/{request_id}/evidence": {"get", "post"},
        "/api/v1/resident/service-requests/{request_id}/evidence/{attachment_id}/content": {"get"},
        "/api/v1/resident/service-requests/{request_id}/evidence/{attachment_id}/signed-link": {"get"},
        "/api/v1/resident/billing/summary": {"get"},
        "/api/v1/resident/billing/invoices": {"get"},
        "/api/v1/resident/billing/payments": {"get"},
        "/api/v1/resident/notifications": {"get"},
        "/api/v1/resident/notifications/{notification_id}/read": {"post"},
        "/api/v1/resident/amenity-proposals": {"get", "post"},
        "/api/v1/resident/amenity-proposals/check-similar": {"post"},
        "/api/v1/resident/amenity-proposals/{proposal_id}/votes": {"post"},
        "/api/v1/resident/amenity-proposals/{proposal_id}/votes/withdraw": {"post"},
        "/api/v1/resident/businesses": {"get"},
        "/api/v1/resident/businesses/recommendations": {"get"},
        "/api/v1/resident/businesses/{business_id}": {"get"},
    }
    for path, methods in expected_methods.items():
        assert set(paths[path]) == methods


def test_readiness_requires_exact_schema_head(contract_client):
    from pathlib import Path
    from alembic.config import Config
    from alembic.script import ScriptDirectory
    from app.api.health import EXPECTED_SCHEMA_REVISION

    alembic_cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(Path(__file__).resolve().parents[1] / "alembic"))
    actual_head = ScriptDirectory.from_config(alembic_cfg).get_current_head()
    assert EXPECTED_SCHEMA_REVISION == actual_head

    http, database = contract_client
    database.current_revision.return_value = actual_head
    response = http.get("/api/v1/readiness")
    assert response.status_code == 200
    assert response.json() == {
        "status": "ready", "database": "connected", "schema_revision": actual_head,
    }
    database.current_revision.return_value = "0039"
    response = http.get("/api/v1/readiness")
    assert response.status_code == 503
    assert_error(response, "ERR-DATABASE-NOT-READY")


@pytest.mark.parametrize("status", [400, 401, 403, 404, 405, 409, 422, 500, 503])
def test_openapi_errors_use_shared_dto(contract_client, status):
    http, _ = contract_client
    spec = http.get("/openapi.json").json()
    # Includes a DTO route: default FastAPI HTTPValidationError must not reappear.
    for path, method in (("/api/v1/health", "get"), ("/api/v1/contract-probe", "post")):
        response = spec["paths"][path][method]["responses"][str(status)]
        assert response["content"]["application/json"]["schema"] == {
            "$ref": "#/components/schemas/ErrorEnvelope",
        }
        assert response["headers"]["X-Correlation-ID"]["schema"]["format"] == "uuid"
    assert "HTTPValidationError" not in spec["components"]["schemas"]


def test_validation_matches_documented_envelope(contract_client):
    http, _ = contract_client
    response = http.post("/api/v1/contract-probe", json={"count": "private-marker"})
    assert response.status_code == 422
    assert_error(response, "ERR-VALIDATION")


def test_malformed_json_uses_validation_envelope(contract_client):
    http, _ = contract_client
    response = http.post("/api/v1/contract-probe", content='{"private-marker":',
                         headers={"Content-Type": "application/json"})
    assert response.status_code == 422
    assert_error(response, "ERR-VALIDATION")


@pytest.mark.parametrize("status,code", [(401, "ERR-UNAUTHORIZED"),
                                        (403, "ERR-FORBIDDEN"),
                                        (404, "ERR-SCOPE-NOTFOUND")])
def test_error_handlers_preserve_contract_and_auth_challenge(contract_client, status, code):
    http, _ = contract_client
    response = http.get(f"/api/v1/error-probe/{status}")
    assert response.status_code == status
    assert_error(response, code)
    if status == 401:
        assert response.headers["www-authenticate"] == "Bearer"


def test_unknown_resource_does_not_echo_path_or_query(contract_client, caplog):
    http, _ = contract_client
    with caplog.at_level(logging.INFO, logger="greencity"):
        response = http.get("/api/v1/private-marker?token=private-marker")
    assert response.status_code == 404
    assert_error(response, "ERR-NOTFOUND")
    assert "private-marker" not in caplog.text


def test_method_not_allowed_keeps_allow_header(contract_client):
    http, _ = contract_client
    response = http.post("/api/v1/health")
    assert response.status_code == 405
    assert_error(response, "ERR-HTTP")
    assert "GET" in response.headers["allow"]


@pytest.mark.parametrize("failure,status,code", [
    (OperationalError("private-marker", {}, Exception("private-marker")),
     503, "ERR-DATABASE-UNAVAILABLE"),
    (RuntimeError("private-marker"), 500, "ERR-INTERNAL"),
])
def test_versioned_failures_preserve_correlation_and_redact(contract_client, caplog,
                                                          failure, status, code):
    http, database = contract_client
    database.ping.side_effect = failure
    correlation = str(uuid4())
    response = http.get("/api/v1/health", headers={"X-Correlation-ID": correlation})
    assert response.status_code == status
    assert_error(response, code)
    assert response.headers["x-correlation-id"] == correlation
    assert "private-marker" not in caplog.text
