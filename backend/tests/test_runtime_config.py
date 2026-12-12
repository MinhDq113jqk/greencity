"""Pilot runtime configuration checks; no network or database writes."""

import secrets

import pytest

from app.core.config import Settings
from scripts.runtime_check import EXPECTED_SCHEMA_REVISION, validate_runtime


def make_settings(**overrides):
    values = {
        "_env_file": None,
        "app_env": "development",
        "database_url": "postgresql://fixture@db.invalid/fixture?sslmode=require",
        "database_ssl_root_cert": None,
        "secret_key": secrets.token_urlsafe(32),
        "cors_origins": ["http://127.0.0.1:3000"],
    }
    values.update(overrides)
    return Settings(**values)


def test_runtime_summary_is_redacted_and_targets_current_schema():
    summary = validate_runtime(make_settings())
    assert summary == {
        "status": "valid",
        "app_env": "development",
        "database": "configured",
        "database_sslmode": "require",
        "cors_origins_count": 1,
        "schema_revision_required": EXPECTED_SCHEMA_REVISION,
    }
    assert "secret_key" not in summary


@pytest.mark.parametrize("secret", [None, "", "short", "CHANGE_ME_generate_a_random_key_with_at_least_32_bytes"])
def test_runtime_rejects_missing_or_placeholder_secret(secret):
    settings = make_settings(secret_key=secret)
    with pytest.raises(ValueError, match="SECRET_KEY"):
        validate_runtime(settings)


def test_runtime_rejects_non_postgres_database():
    with pytest.raises(ValueError, match="PostgreSQL"):
        make_settings(database_url="sqlite:///pilot.db")


def test_runtime_rejects_database_url_placeholder():
    settings = make_settings(
        database_url="postgresql://pilot_user:CHANGE_ME@db.invalid/greencity?sslmode=require"
    )
    with pytest.raises(ValueError, match="placeholder"):
        validate_runtime(settings)


def test_voice_configuration_supports_direct_and_relay_without_exposing_secret():
    direct = make_settings(support_calls_enabled=True)
    assert validate_runtime(direct)["voice_connection"] == "direct_only"
    relay = make_settings(support_calls_enabled=True, support_call_turn_host="voice.example.invalid",
                          support_call_turn_secret=secrets.token_urlsafe(32))
    assert relay.support_call_stun_urls == ["stun:voice.example.invalid:3478"]
    assert relay.support_call_turn_urls == [
        "turn:voice.example.invalid:3478?transport=udp", "turn:voice.example.invalid:3478?transport=tcp",
    ]
    summary = validate_runtime(relay)
    assert summary["voice_connection"] == "relay_configured"
    assert relay.support_call_turn_secret.get_secret_value() not in str(summary)
    assert validate_runtime(make_settings(support_calls_enabled=True, support_call_stun_urls=[
        "stun:voice.example.invalid:3478",
    ]))["voice_connection"] == "stun_only"


@pytest.mark.parametrize("extra", [
    {"support_call_turn_host": "https://voice.example.invalid"},
    {"support_call_turn_host": "voice.example.invalid"},
    {"support_call_turn_urls": ["turn:voice.example.invalid:3478"]},
    {"support_call_stun_urls": ["turn:voice.example.invalid:3478"]},
])
def test_voice_rejects_incomplete_or_invalid_relay_configuration(extra):
    with pytest.raises(ValueError):
        make_settings(support_calls_enabled=True, **extra)


@pytest.mark.parametrize("extra", [
    {"support_call_turn_host": "300.0.0.1"},
    {"support_call_turn_urls": ["turn:voice.example.invalid:0"]},
    {"support_call_turn_urls": ["turn:voice.example.invalid:65536?transport=tcp"]},
    {"support_call_turn_urls": ["turn:[::::]:3478"]},
    {"support_call_turn_urls": ["turn:voice..invalid:3478"]},
    {"support_call_stun_urls": ["stun:-bad.invalid:3478"]},
    {"support_call_stun_urls": ["stun:voice.example.invalid:3478?transport=tcp"]},
])
def test_voice_rejects_invalid_ice_addresses_before_startup(extra):
    with pytest.raises(ValueError):
        make_settings(support_calls_enabled=True, support_call_turn_secret=secrets.token_urlsafe(32), **extra)


def test_voice_preserves_custom_ipv6_and_tls_relay_urls():
    urls = ["turn:[2001:db8::1]:3478?transport=udp", "turns:voice.example.invalid:5349?transport=tcp"]
    settings = make_settings(support_calls_enabled=True, support_call_turn_urls=urls,
                             support_call_turn_secret=secrets.token_urlsafe(32))
    assert settings.support_call_turn_urls == urls
