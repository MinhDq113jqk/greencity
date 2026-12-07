"""Scoped language detection and instant two-way translation endpoints (AI-01)."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Request, Response
from starlette.concurrency import run_in_threadpool

from app.api.assistant import consume_request_budget
from app.core.exceptions import AppError
from app.core.policy import UserContext, get_current_user_context
from app.schemas.ai_translation import (
    DetectedLanguage,
    PreviewTranslationInput,
    PreviewTranslationResponse,
    RecordTranslationInput,
    RecordTranslationResponse,
    TranslationOptionsResponse,
)
from app.services import ai_translation as service
from app.services.local_assistant_client import LocalAssistantError

router = APIRouter(prefix="/ai/translate", tags=["AI translation"])


ALL_PORTAL_AND_STAFF_ROLES = (
    "resident",
    "merchant",
    "admin",
    "director",
    "commercial_manager",
    "cskh",
    "accountant",
    "technical_lead",
    "technician",
    "security",
    "cleaning",
)


def _set_private_headers(response: Response) -> None:
    response.headers["Cache-Control"] = "private, no-store"
    response.headers["Pragma"] = "no-cache"
    response.headers["Expires"] = "0"


@router.get("/options", response_model=TranslationOptionsResponse)
def translation_options(
    request: Request,
    response: Response,
    context: UserContext = Depends(get_current_user_context),
) -> TranslationOptionsResponse:
    _set_private_headers(response)
    context.assert_role(*ALL_PORTAL_AND_STAFF_ROLES)
    context.assert_active_site()
    with request.app.state.database.get_session() as session:
        preferred = service.account_preferred_language(session, context)
    return TranslationOptionsResponse(
        enabled=request.app.state.settings.ai_translation_enabled,
        preferred_language=preferred,
        supported_languages=service.supported_language_options(),
    )


@router.post("/record", response_model=RecordTranslationResponse)
async def translate_record(
    body: RecordTranslationInput,
    request: Request,
    response: Response,
    context: UserContext = Depends(get_current_user_context),
) -> RecordTranslationResponse:
    _set_private_headers(response)
    context.assert_role(*ALL_PORTAL_AND_STAFF_ROLES)
    if not request.app.state.settings.ai_translation_enabled:
        raise AppError("ERR-TRANSLATION-DISABLED", "Tính năng dịch tự động hiện chưa được bật.", 503)

    database = request.app.state.database

    def prepare():
        with database.get_session() as session:
            target = body.target_language or service.account_preferred_language(session, context)
            source = service.load_authorized_source(
                session, context, body.resource_type, body.resource_id, body.unit_id,
            )
            prepared_fields: dict[str, tuple[str, str, dict[str, str], str]] = {}
            digests_to_lookup: dict[str, str] = {}
            resolved: dict[str, str] = {}
            detected_candidates: list[DetectedLanguage] = []
            translated_any = False

            for field_name, raw_value in source.fields:
                masked, contacts = service.mask_contacts(raw_value)
                digest = service.text_sha256(raw_value)
                prepared_fields[field_name] = (raw_value, masked, contacts, digest)
                if not service.has_translatable_letters(masked):
                    resolved[field_name] = raw_value
                    continue
                detected_lang, confident = service.detect_language(masked)
                if detected_lang != "other":
                    detected_candidates.append(detected_lang)
                if confident and detected_lang == target:
                    resolved[field_name] = raw_value
                    continue
                digests_to_lookup[field_name] = digest

            cached_rows = service.lookup_cached_translations(session, context, source, digests_to_lookup, target)
            missing: list[tuple[str, str, dict[str, str], str]] = []
            for field_name, digest in digests_to_lookup.items():
                raw_value, masked, contacts, _ = prepared_fields[field_name]
                if field_name in cached_rows:
                    cached_masked, cached_detected = cached_rows[field_name]
                    restored = service.restore_contacts(cached_masked, contacts)
                    resolved[field_name] = restored
                    if cached_detected != "other":
                        detected_candidates.insert(0, cached_detected)
                    if restored != raw_value:
                        translated_any = True
                else:
                    missing.append((field_name, masked, contacts, digest))

            if missing:
                consume_request_budget(session, context.account_id)

            return source, target, prepared_fields, resolved, missing, detected_candidates, translated_any, bool(cached_rows)

    (
        source,
        target,
        prepared_fields,
        resolved,
        missing,
        detected_candidates,
        translated_any,
        had_cache,
    ) = await run_in_threadpool(prepare)

    if not missing:
        dominant: DetectedLanguage = detected_candidates[0] if detected_candidates else target
        return RecordTranslationResponse(
            resource_type=source.resource_type,
            resource_id=source.resource_id,
            source_version=source.source_version,
            detected_language=dominant,
            target_language=target,
            is_translated=translated_any,
            cached=had_cache and translated_any,
            fields={field_name: resolved[field_name] for field_name, _ in source.fields},
            disclaimer=service.DISCLAIMER,
        )

    provider = getattr(request.app.state, "local_assistant_client", None)
    try:
        model_detected, masked_translations = await service.translate_masked_fields(
            provider,
            [(field_name, masked, contacts) for field_name, masked, contacts, _ in missing],
            target,
            getattr(request.state, "correlation_id", None),
        )
    except (LocalAssistantError, ValueError):
        raise AppError(
            "ERR-TRANSLATION-UNAVAILABLE",
            "Tạm thời chưa dịch được nội dung này. Bạn vẫn có thể xem nguyên bản.",
            503,
        ) from None

    heuristic_lang = detected_candidates[0] if detected_candidates else "other"
    effective_detected: DetectedLanguage = (
        heuristic_lang if heuristic_lang not in ("other", target)
        else model_detected if model_detected != "other"
        else heuristic_lang
    )

    entries_to_persist: list[tuple[str, str, DetectedLanguage, str]] = []
    for field_name, _, contacts, digest in missing:
        masked_translated = masked_translations[field_name]
        restored = service.restore_contacts(masked_translated, contacts)
        resolved[field_name] = restored
        if restored != prepared_fields[field_name][0]:
            translated_any = True
        entries_to_persist.append((field_name, digest, effective_detected, masked_translated))

    def verify_and_store() -> None:
        with database.get_session() as session:
            current = service.load_authorized_source(
                session, context, body.resource_type, body.resource_id, body.unit_id,
            )
            if current != source:
                raise AppError("ERR-CONFLICT", "Nội dung gốc đã thay đổi. Hãy tải lại rồi thử lại.", 409)
            service.persist_cached_translations(session, context, source, entries_to_persist, target)
            session.commit()

    await run_in_threadpool(verify_and_store)

    return RecordTranslationResponse(
        resource_type=source.resource_type,
        resource_id=source.resource_id,
        source_version=source.source_version,
        detected_language=effective_detected,
        target_language=target,
        is_translated=translated_any,
        cached=False,
        fields={field_name: resolved[field_name] for field_name, _ in source.fields},
        disclaimer=service.DISCLAIMER,
    )


@router.post("/preview", response_model=PreviewTranslationResponse)
async def preview_translation(
    body: PreviewTranslationInput,
    request: Request,
    response: Response,
    context: UserContext = Depends(get_current_user_context),
) -> PreviewTranslationResponse:
    _set_private_headers(response)
    context.assert_role(*ALL_PORTAL_AND_STAFF_ROLES)
    if not request.app.state.settings.ai_translation_enabled:
        raise AppError("ERR-TRANSLATION-DISABLED", "Tính năng dịch tự động hiện chưa được bật.", 503)
    context.assert_active_site()

    masked, contacts = service.mask_contacts(body.text)
    if not service.has_translatable_letters(masked):
        return PreviewTranslationResponse(
            detected_language="other",
            target_language=body.target_language,
            is_translated=False,
            translated_text=body.text,
            disclaimer=service.DISCLAIMER,
        )

    detected_lang, confident = service.detect_language(masked)
    if confident and detected_lang == body.target_language:
        return PreviewTranslationResponse(
            detected_language=detected_lang,
            target_language=body.target_language,
            is_translated=False,
            translated_text=body.text,
            disclaimer=service.DISCLAIMER,
        )

    def reserve_budget() -> None:
        with request.app.state.database.get_session() as session:
            consume_request_budget(session, context.account_id)

    await run_in_threadpool(reserve_budget)

    provider = getattr(request.app.state, "local_assistant_client", None)
    try:
        model_detected, masked_translations = await service.translate_masked_fields(
            provider,
            [("text", masked, contacts)],
            body.target_language,
            getattr(request.state, "correlation_id", None),
        )
    except (LocalAssistantError, ValueError):
        raise AppError(
            "ERR-TRANSLATION-UNAVAILABLE",
            "Tạm thời chưa dịch được bản xem trước. Bạn vẫn có thể gửi nội dung gốc.",
            503,
        ) from None

    effective_detected: DetectedLanguage = (
        detected_lang if detected_lang not in ("other", body.target_language)
        else model_detected if model_detected != "other"
        else detected_lang
    )
    restored = service.restore_contacts(masked_translations["text"], contacts)
    return PreviewTranslationResponse(
        detected_language=effective_detected,
        target_language=body.target_language,
        is_translated=restored.strip() != body.text.strip(),
        translated_text=restored,
        disclaimer=service.DISCLAIMER,
    )
