from decimal import Decimal
from ipaddress import IPv4Address, IPv6Address
from pathlib import Path
import os
import re
from typing import Literal
from uuid import UUID

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import URL, make_url

BACKEND_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = None if os.getenv("GREENCITY_DISABLE_DOTENV") == "1" else (BACKEND_ROOT / '.env', BACKEND_ROOT / '.local' / 'application.env')
DEFAULT_PAYMENT_DUE_DAYS = 15


def valid_ice_host(host: str) -> bool:
    if re.fullmatch(r"[0-9.]+", host):
        try:
            IPv4Address(host)
            return True
        except ValueError:
            return False
    return len(host) <= 253 and all(
        re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?", label)
        for label in host.split(".")
    )


def valid_ice_url(scheme: str, url: str) -> bool:
    match = re.fullmatch(
        rf"{scheme}s?:(?P<host>\[[0-9a-fA-F:.]+\]|[a-zA-Z0-9.-]+)(?::(?P<port>[0-9]{{1,5}}))?"
        r"(?:\?transport=(?P<transport>tcp|udp))?", url,
    )
    if not match or (scheme == "stun" and match["transport"]):
        return False
    if match["port"] and not 1 <= int(match["port"]) <= 65535:
        return False
    host = match["host"]
    if host.startswith("["):
        try:
            IPv6Address(host[1:-1])
            return True
        except ValueError:
            return False
    return valid_ice_host(host)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=ENV_FILE, env_file_encoding="utf-8",
        extra="ignore", hide_input_in_errors=True,
    )

    database_url: SecretStr
    app_env: Literal["development", "test", "production"] = "development"
    database_ssl_root_cert: Path | None = None
    database_pool_size: int = Field(default=16, ge=2, le=100)
    database_max_overflow: int = Field(default=24, ge=0, le=100)
    database_pool_timeout: int = Field(default=15, ge=2, le=60)
    greencity_summary_cache_ttl_seconds: int | None = Field(default=None, ge=0, le=300)
    private_storage_path: Path = BACKEND_ROOT / ".private-evidence"
    attachment_link_ttl_seconds: int = Field(default=60, ge=1, le=300)
    cors_origins: list[str] = Field(default_factory=lambda: [
        "http://localhost:5173", "http://localhost:3000",
    ])
    # Required by the HTTP app; migration/probe commands need only DB config.
    secret_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    support_calls_enabled: bool = False
    support_call_turn_host: str = ""
    support_call_stun_urls: list[str] = Field(default_factory=list)
    support_call_turn_urls: list[str] = Field(default_factory=list)
    support_call_turn_secret: SecretStr | None = None
    # Provider use is held off until quota, budget, and retention policy is approved.
    assistant_enabled: bool = False
    assistant_triage_enabled: bool = False
    ai_translation_enabled: bool = False
    ai_multimodal_triage_enabled: bool = False
    ai_parcel_ocr_enabled: bool = False
    ai_meter_ocr_enabled: bool = False
    ai_evidence_photo_check_enabled: bool = False
    ai_dossier_ocr_enabled: bool = False
    ai_executive_brief_enabled: bool = False
    ai_community_summary_enabled: bool = False
    ai_security_handoff_enabled: bool = False
    ai_payment_match_enabled: bool = False
    ai_anomaly_enabled: bool = False
    ai_anomaly_min_water_m3_per_30_days: Decimal = Field(default=Decimal('1'), gt=0, max_digits=18, decimal_places=4)
    ai_anomaly_min_electricity_kwh_per_30_days: Decimal = Field(default=Decimal('10'), gt=0, max_digits=18, decimal_places=4)
    assistant_vision_port: int = Field(default=9932, ge=1, le=65535)
    assistant_vision_model: str = Field(default="greencity-vision", min_length=1, max_length=100)
    assistant_vision_timeout_seconds: int = Field(default=35, ge=5, le=60)
    assistant_knowledge_enabled: bool = False
    assistant_copilot_enabled: bool = False
    ai_workflow_agent_enabled: bool = True
    ai_stateful_graph_enabled: bool = True
    ai_chat_streaming_enabled: bool = True
    ai_hybrid_rag_enabled: bool = True
    ai_qdrant_url: str | None = None
    ai_qdrant_collection: str = "greencity_guides"
    ai_embedding_url: str | None = None
    ai_embedding_model: str = "bge-m3"
    ai_reranker_url: str | None = None
    ai_reranker_model: str = "bge-reranker-v2-m3"
    ai_local_text_port: int = Field(default=9931, ge=1, le=65535)
    ai_local_text_model: str = Field(default="qwen3-4b", min_length=1, max_length=100)
    ai_provider_mode: Literal[
        "hybrid_local_first",
        "hybrid_cloud_first",
        "gemini_only",
        "local_only",
    ] = "hybrid_local_first"
    ai_gemini_model: str = Field(default="gemini-3.1-flash-lite", min_length=1, max_length=100)
    ai_gemini_fallback_model: str = Field(default="gemini-3.5-flash-lite", min_length=1, max_length=100)
    ai_knowledge_center_enabled: bool = True
    ai_memory_enabled: bool = True
    ai_analytics_forecast_enabled: bool = True
    ai_quality_eval_enabled: bool = True
    ai_dispatch_enabled: bool = True
    ai_predictive_maint_enabled: bool = False
    ai_maintenance_repeat_min_incidents: int = Field(default=3, ge=2, le=50)
    # Read only by the demo-data seed command. It stays optional so ordinary
    # application startup, migrations and runtime checks never need demo secrets.
    demo_seed_enabled: bool = False
    demo_seed_credentials_json: SecretStr | None = None
    login_throttle_failure_threshold: int = Field(default=5, ge=2, le=20)
    login_throttle_base_backoff_seconds: int = Field(default=60, ge=1, le=300)
    login_throttle_max_backoff_seconds: int = Field(default=1800, ge=60, le=3600)
    login_throttle_reset_seconds: int = Field(default=86400, ge=600, le=604800)
    login_throttle_retention_days: int = Field(default=30, ge=1, le=365)
    login_throttle_max_identities: int = Field(default=10000, ge=100, le=1000000)
    vnpay_enabled: bool = False
    vnpay_tmn_code: str = ""
    vnpay_hash_secret: SecretStr | None = None
    vnpay_tenant_id: UUID | None = None
    vnpay_service_account_id: UUID | None = None
    vnpay_payment_url: str = "https://sandbox.vnpayment.vn/paymentv2/vpcpay.html"
    vnpay_api_url: str = "https://sandbox.vnpayment.vn/merchant_webapi/api/transaction"
    vnpay_server_ip: str = "127.0.0.1"
    vnpay_return_url: str = ""
    vnpay_intent_ttl_seconds: int = Field(default=900, ge=300, le=3600)
    vietqr_enabled: bool = False
    vietqr_environment: Literal["sandbox", "production"] = "sandbox"
    vietqr_tenant_id: UUID | None = None
    vietqr_service_account_id: UUID | None = None
    vietqr_api_username: str = ""
    vietqr_api_password: SecretStr | None = None
    vietqr_bank_code: str = ""
    vietqr_bank_account: SecretStr | None = None
    vietqr_bank_name_on_account: str = ""
    vietqr_callback_username: str = ""
    vietqr_callback_password: SecretStr | None = None
    vietqr_callback_signing_key: SecretStr | None = None
    vietqr_intent_ttl_seconds: int = Field(default=900, ge=300, le=3600)
    timo_payment_demo_enabled: bool = False
    portal_public_url: str = "http://localhost:5173"
    recovery_token_ttl_seconds: int = Field(default=900, ge=300, le=3600)
    booking_hold_seconds: int = Field(default=1800, ge=300, le=86400)
    payment_due_days: int = Field(default=DEFAULT_PAYMENT_DUE_DAYS, ge=0, le=90)
    smtp_enabled: bool = False
    smtp_host: str = ""
    smtp_port: int = Field(default=587, ge=1, le=65535)
    smtp_security: Literal["starttls", "ssl"] = "starttls"
    smtp_username: str = ""
    smtp_password: SecretStr | None = None
    smtp_from_email: str = ""
    smtp_timeout_seconds: int = Field(default=15, ge=1, le=30)
    appointment_reminder_lead_minutes: int = Field(default=60, ge=5, le=1440)

    @property
    def summary_cache_ttl_seconds(self) -> int:
        if self.greencity_summary_cache_ttl_seconds is not None:
            return self.greencity_summary_cache_ttl_seconds
        return 0 if self.app_env == "test" else 10

    @property
    def timo_payment_demo_available(self) -> bool:
        return self.timo_payment_demo_enabled and self.app_env in {"development", "test"}

    def auth_secret(self) -> str:
        value = self.secret_key.get_secret_value() if self.secret_key else ""
        normalized = value.strip().lower()
        if (len(value.strip().encode("utf-8")) < 32
                or normalized.startswith((
                    "your_", "greencity-default-development-", "change_me", "replace_",
                ))):
            raise ValueError("SECRET_KEY must be explicitly configured with at least 32 bytes; use a randomly generated key")
        return value

    @model_validator(mode="after")
    def validate_settings(self):
        self.sqlalchemy_url()
        if self.support_calls_enabled:
            host = self.support_call_turn_host.strip()
            if host:
                if not valid_ice_host(host):
                    raise ValueError("SUPPORT_CALL_TURN_HOST requires a hostname or IPv4 address")
                if not self.support_call_stun_urls:
                    self.support_call_stun_urls = [f"stun:{host}:3478"]
                if not self.support_call_turn_urls:
                    self.support_call_turn_urls = [
                        f"turn:{host}:3478?transport=udp", f"turn:{host}:3478?transport=tcp",
                    ]
            for scheme, urls in (("stun", self.support_call_stun_urls), ("turn", self.support_call_turn_urls)):
                for url in urls:
                    if not valid_ice_url(scheme, url):
                        raise ValueError(f"Invalid {scheme.upper()} server URL")
            if self.support_call_turn_urls and (
                not self.support_call_turn_secret or not self.support_call_turn_secret.get_secret_value().strip()
            ):
                raise ValueError("SUPPORT_CALL_TURN_SECRET is required when TURN is configured")
        if self.login_throttle_max_backoff_seconds < self.login_throttle_base_backoff_seconds:
            raise ValueError("Login throttle maximum backoff must be at least its base backoff")
        if self.login_throttle_reset_seconds < self.login_throttle_max_backoff_seconds:
            raise ValueError("Login throttle reset window must not be shorter than maximum backoff")
        if "*" in self.cors_origins:
            raise ValueError("CORS requires explicit origins")
        if self.app_env == "production" and any(
            not origin.startswith("https://") for origin in self.cors_origins
        ):
            raise ValueError("Production CORS origins must use HTTPS")
        return self

    def sqlalchemy_url(self) -> URL:
        raw = self.database_url.get_secret_value()
        if raw.startswith("postgres://"):
            raw = "postgresql://" + raw[len("postgres://"):]
        try:
            url = make_url(raw)
        except Exception:
            raise ValueError("DATABASE_URL must be a valid PostgreSQL URI") from None
        if url.drivername not in {"postgresql", "postgresql+psycopg"}:
            raise ValueError("Only PostgreSQL with psycopg is supported")
        if not url.host or not url.database or not url.username:
            raise ValueError("DATABASE_URL requires host, database and user")
        query = dict(url.query)
        # Do not accept arbitrary libpq options (e.g. service files/search_path).
        if set(query) - {"sslmode", "sslrootcert", "connect_timeout"}:
            raise ValueError("Unsupported DATABASE_URL connection option")
        mode = query.get("sslmode", "require")
        is_local_dev = self.app_env == "development" and url.host in {"localhost", "127.0.0.1", "::1"}
        allowed_modes = {"require", "verify-ca", "verify-full"}
        if is_local_dev:
            allowed_modes.add("disable")
        if mode not in allowed_modes:
            raise ValueError("PostgreSQL TLS is mandatory")
        if self.database_ssl_root_cert:
            mode = "verify-full"
            query["sslrootcert"] = str(self.database_ssl_root_cert)
        if self.app_env == "production" and mode != "verify-full":
            raise ValueError("Production PostgreSQL requires sslmode=verify-full")
        query["sslmode"] = mode
        query["connect_timeout"] = "10"
        return url.set(drivername="postgresql+psycopg", query=query)
