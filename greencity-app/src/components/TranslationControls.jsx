import React, { useEffect, useRef, useState } from 'react';
import { Languages, LoaderCircle, RotateCcw } from 'lucide-react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import './TranslationControls.css';

export const SUPPORTED_LANGUAGES = [
  { code: 'vi', label: 'Tiếng Việt' },
  { code: 'en', label: 'English' },
  { code: 'ko', label: '한국어' },
  { code: 'ja', label: '日本語' },
  { code: 'zh', label: '中文' },
  { code: 'ru', label: 'Русский' },
  { code: 'fr', label: 'Français' },
];

export function inferTextLanguage(text) {
  const sample = String(text || '').trim();
  if (!sample) return null;
  if (/[\uAC00-\uD7AF]/.test(sample)) return 'ko';
  if (/[\u3040-\u309F\u30A0-\u30FF]/.test(sample)) return 'ja';
  if (/[\u4E00-\u9FFF]/.test(sample)) return 'zh';
  if (/[\u0400-\u04FF]/.test(sample)) return 'ru';
  if (/[ăđơưĂĐƠƯ\u1EA0-\u1EF9áãíìòóõúũýÁÃÍÌÒÓÕÚŨÝ]/.test(sample)) return 'vi';
  if (/[çœæÇŒÆ]|\b(?:bonjour|merci|appartement|fuite|ascenseur|facture)\b/i.test(sample)) return 'fr';
  if (/\b(?:the|please|water|leak|leaking|apartment|unit|elevator|broken|invoice|hello)\b/i.test(sample)) return 'en';
  return null;
}

const DEFAULT_OPTIONS = Object.freeze({
  enabled: false,
  preferred_language: 'vi',
  supported_languages: SUPPORTED_LANGUAGES,
});

const optionsCache = new WeakMap();
const preferredLangOverrides = new WeakMap();
const listenersByClient = new WeakMap();

function notifyClientListeners(client, nextOptions) {
  const listeners = listenersByClient.get(client);
  if (!listeners) return;
  for (const listener of listeners) listener(nextOptions);
}

export function syncCachedPreferredLanguage(client, preferredLanguage) {
  if (!client || typeof client !== 'object') return;
  preferredLangOverrides.set(client, preferredLanguage);
  const entry = optionsCache.get(client);
  if (entry?.data) {
    const updated = { ...entry.data, preferred_language: preferredLanguage };
    optionsCache.set(client, { promise: Promise.resolve(updated), data: updated });
    notifyClientListeners(client, updated);
  } else {
    notifyClientListeners(client, { ...DEFAULT_OPTIONS, preferred_language: preferredLanguage });
  }
}

function fetchClientOptions(client) {
  let entry = optionsCache.get(client);
  if (entry) return entry.promise;
  const promise = client.getTranslationOptions()
    .then(data => {
      const normalized = {
        enabled: Boolean(data?.enabled),
        preferred_language: preferredLangOverrides.get(client) || data?.preferred_language || 'vi',
        supported_languages: data?.supported_languages?.length ? data.supported_languages : SUPPORTED_LANGUAGES,
      };
      optionsCache.set(client, { promise: Promise.resolve(normalized), data: normalized });
      return normalized;
    })
    .catch(error => {
      if (error?.status === 404 || error?.status === 503) {
        optionsCache.set(client, { promise: Promise.resolve(DEFAULT_OPTIONS), data: DEFAULT_OPTIONS });
      } else {
        optionsCache.delete(client);
      }
      return DEFAULT_OPTIONS;
    });
  entry = { promise, data: null };
  optionsCache.set(client, entry);
  return promise;
}

export function useTranslationOptions(client, explicitEnabled) {
  const canQuery = Boolean(client && typeof client.getTranslationOptions === 'function' && explicitEnabled !== false);
  const cached = canQuery ? optionsCache.get(client)?.data : null;
  const [options, setOptions] = useState(() => {
    const base = cached || DEFAULT_OPTIONS;
    const preferred = (client && typeof client === 'object' && preferredLangOverrides.get(client)) || base.preferred_language;
    return {
      ...base,
      preferred_language: preferred,
      enabled: explicitEnabled === false ? false : (explicitEnabled === true ? true : base.enabled),
    };
  });

  useEffect(() => {
    if (!client || typeof client !== 'object') return undefined;
    let listeners = listenersByClient.get(client);
    if (!listeners) {
      listeners = new Set();
      listenersByClient.set(client, listeners);
    }
    const onUpdate = next => setOptions(prev => ({
      ...next,
      enabled: explicitEnabled === false ? false : (explicitEnabled === true ? true : next.enabled),
      supported_languages: next.supported_languages || prev.supported_languages,
    }));
    listeners.add(onUpdate);
    return () => { listeners.delete(onUpdate); };
  }, [client, explicitEnabled]);

  useEffect(() => {
    if (!canQuery) {
      setOptions(DEFAULT_OPTIONS);
      return undefined;
    }
    let active = true;
    fetchClientOptions(client).then(result => {
      if (!active) return;
      setOptions({
        ...result,
        enabled: explicitEnabled === true ? true : result.enabled,
      });
    });
    return () => { active = false; };
  }, [client, canQuery, explicitEnabled]);

  return options;
}

export function TranslatedRecord({
  client,
  resourceType,
  resourceId,
  version,
  unitId,
  enabled,
  original,
  compact = false,
  onLanguageDetected,
  children,
}) {
  const options = useTranslationOptions(client, enabled);
  const canTranslate = options.enabled && typeof client?.translateRecord === 'function' && Boolean(resourceId);
  const [targetLang, setTargetLang] = useState(options.preferred_language || 'vi');
  const [userPickedLang, setUserPickedLang] = useState(false);
  const [state, setState] = useState({ loading: false, error: null, result: null, showTranslated: false });
  const pendingRef = useRef(null);

  useEffect(() => {
    if (!userPickedLang && options.preferred_language) {
      setTargetLang(options.preferred_language);
    }
  }, [options.preferred_language, userPickedLang]);

  useEffect(() => {
    pendingRef.current?.abort();
    pendingRef.current = null;
    setState({ loading: false, error: null, result: null, showTranslated: false });
  }, [resourceType, resourceId, version]);

  useEffect(() => () => pendingRef.current?.abort(), []);

  if (!canTranslate) {
    return children({ values: original, controls: null, isShowingTranslation: false, detectedLanguage: null });
  }

  const matchesLoaded = state.result
    && state.result.target_language === targetLang
    && state.result.source_version === version;

  const runTranslate = async nextLang => {
    const chosenLang = nextLang || targetLang;
    if (state.result && state.result.target_language === chosenLang && state.result.source_version === version) {
      setState(prev => ({ ...prev, error: null, showTranslated: !prev.showTranslated }));
      return;
    }
    pendingRef.current?.abort();
    const controller = new AbortController();
    pendingRef.current = controller;
    setState(prev => ({ ...prev, loading: true, error: null }));
    try {
      const response = await client.translateRecord({
        resourceType,
        resourceId,
        targetLanguage: chosenLang,
        unitId,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setState({ loading: false, error: null, result: response, showTranslated: true });
      if (response.detected_language && response.detected_language !== 'other') {
        onLanguageDetected?.(response.detected_language);
      }
    } catch (caught) {
      if (controller.signal.aborted || caught?.name === 'AbortError') return;
      setState(prev => ({ ...prev, loading: false, error: caught }));
    } finally {
      if (pendingRef.current === controller) pendingRef.current = null;
    }
  };

  const showingTranslation = Boolean(matchesLoaded && state.showTranslated && state.result.is_translated);
  const activeValues = showingTranslation ? { ...original, ...state.result.fields } : original;
  const langList = options.supported_languages || SUPPORTED_LANGUAGES;

  const controls = <div className={`ai-translation-bar${compact ? ' ai-translation-bar-compact' : ''}`}>
    <select
      className="ai-translation-select"
      aria-label={copyText('Ngôn ngữ dịch')}
      value={targetLang}
      disabled={state.loading}
      onChange={event => {
        const next = event.target.value;
        setUserPickedLang(true);
        setTargetLang(next);
        setState(prev => ({ ...prev, error: null, showTranslated: false }));
      }}
    >
      {langList.map(item => <option key={item.code} value={item.code}>{item.label}</option>)}
    </select>
    <button
      type="button"
      className="ai-translation-btn"
      disabled={state.loading}
      onClick={() => runTranslate(targetLang)}
    >
      {state.loading
        ? <><LoaderCircle size={14} className="request-spinner" aria-hidden="true" />{copyText('Đang dịch…')}</>
        : matchesLoaded && state.showTranslated
          ? <><RotateCcw size={14} aria-hidden="true" />{copyText('Xem bản gốc')}</>
          : <><Languages size={14} aria-hidden="true" />{copyText(matchesLoaded ? 'Xem bản dịch' : 'Dịch tự động')}</>}
    </button>
    {matchesLoaded && state.showTranslated && (state.result.is_translated
      ? <span className="ai-translation-badge">
        {`${String(state.result.detected_language).toUpperCase()} → ${String(state.result.target_language).toUpperCase()}`}
      </span>
      : <span className="ai-translation-note">{copyText('Nội dung đã ở ngôn ngữ đã chọn.')}</span>)}
    {state.error && <p role="alert" className="ai-translation-error">{errorMessage(state.error)}</p>}
    {showingTranslation && !compact && <p className="ai-translation-note">{copyText(state.result.disclaimer)}</p>}
  </div>;

  return children({
    values: activeValues,
    controls,
    isShowingTranslation: showingTranslation,
    detectedLanguage: state.result?.detected_language || null,
  });
}

export function DraftTranslationBar({
  client,
  text,
  onReplace,
  onAppendBilingual,
  enabled,
  suggestedTargetLanguage,
}) {
  const options = useTranslationOptions(client, enabled);
  const canPreview = options.enabled && typeof client?.previewTranslation === 'function';
  const [targetLang, setTargetLang] = useState(() => suggestedTargetLanguage || 'en');
  const [manualChoice, setManualChoice] = useState(false);
  const [state, setState] = useState({ loading: false, error: null, preview: null, sourceText: '' });
  const pendingRef = useRef(null);

  useEffect(() => {
    if (!manualChoice && suggestedTargetLanguage && suggestedTargetLanguage !== 'other') {
      setTargetLang(suggestedTargetLanguage);
    }
  }, [suggestedTargetLanguage, manualChoice]);

  useEffect(() => () => pendingRef.current?.abort(), []);

  const trimmed = String(text || '').trim();
  if (!canPreview || trimmed.length < 3) return null;

  const isCurrentPreview = state.preview && state.sourceText === trimmed && state.preview.target_language === targetLang;
  const langList = options.supported_languages || SUPPORTED_LANGUAGES;

  const runPreview = async () => {
    pendingRef.current?.abort();
    const controller = new AbortController();
    pendingRef.current = controller;
    setState({ loading: true, error: null, preview: null, sourceText: trimmed });
    try {
      const result = await client.previewTranslation({
        text: trimmed,
        targetLanguage: targetLang,
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setState({ loading: false, error: null, preview: result, sourceText: trimmed });
      }
    } catch (caught) {
      if (!controller.signal.aborted && caught?.name !== 'AbortError') {
        setState({ loading: false, error: caught, preview: null, sourceText: trimmed });
      }
    } finally {
      if (pendingRef.current === controller) pendingRef.current = null;
    }
  };

  return <div className="ai-draft-translation">
    <div className="ai-translation-bar ai-translation-bar-compact">
      <span>{copyText('Dịch trước khi gửi:')}</span>
      <select
        className="ai-translation-select"
        aria-label={copyText('Ngôn ngữ bản dịch nháp')}
        value={targetLang}
        disabled={state.loading}
        onChange={event => {
          setManualChoice(true);
          setTargetLang(event.target.value);
        }}
      >
        {langList.map(item => <option key={item.code} value={item.code}>{item.label}</option>)}
      </select>
      <button type="button" className="ai-translation-btn" disabled={state.loading} onClick={runPreview}>
        {state.loading
          ? <><LoaderCircle size={14} className="request-spinner" aria-hidden="true" />{copyText('Đang dịch…')}</>
          : <><Languages size={14} aria-hidden="true" />{copyText('Xem trước bản dịch')}</>}
      </button>
    </div>
    {state.error && <p role="alert" className="ai-translation-error">{errorMessage(state.error)}</p>}
    {isCurrentPreview && <div aria-live="polite">
      <div className="ai-draft-preview-box">{state.preview.translated_text}</div>
      <p className="ai-translation-note">
        {phrase('Phát hiện {0} → {1}. ', String(state.preview.detected_language).toUpperCase(), String(state.preview.target_language).toUpperCase())}
        {copyText(state.preview.disclaimer)}
      </p>
      {state.preview.is_translated && <div className="ai-draft-actions">
        {onReplace && <button type="button" className="button-secondary"
          onClick={() => onReplace(state.preview.translated_text)}>
          {copyText('Thay bằng bản dịch')}
        </button>}
        {onAppendBilingual && <button type="button" className="button-secondary"
          onClick={() => onAppendBilingual(`${trimmed}\n\n---\n${state.preview.translated_text}`)}>
          {copyText('Chèn song ngữ')}
        </button>}
      </div>}
    </div>}
  </div>;
}
