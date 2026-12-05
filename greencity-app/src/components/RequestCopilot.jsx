import React, { useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText } from '../preferences/messages.js';
import { DraftTranslationBar } from './TranslationControls';

const SENTIMENT_LABELS = {
  CALM: 'Bình tĩnh',
  FRUSTRATED: 'Sốt ruột / Chưa hài lòng',
  ANGRY: 'Bức xúc cao',
};

const RISK_LABELS = {
  LOW: 'Thấp',
  MEDIUM: 'Trung bình',
  HIGH: 'Cao',
};

export function RequestCopilot({ client, requestId, version, disabled, canInsert, onInsert,
  translationEnabled, suggestedTargetLanguage = 'en',
  insertLabel = 'Chèn vào ô trả lời', blockedMessage = 'Ô trả lời đang có nội dung. Bản nháp chỉ chèn được khi ô trống.' }) {
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);
  const pending = useRef(null);
  useEffect(() => {
    pending.current?.abort();
    pending.current = null;
    setLoading(false);
    setResult(null);
    setError(null);
  }, [requestId, version]);
  useEffect(() => () => pending.current?.abort(), []);

  async function generate() {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setLoading(true);
    setResult(null);
    setError(null);
    try {
      const next = await client.suggestResidentReply(requestId, version, { signal: controller.signal });
      if (!controller.signal.aborted) setResult(next);
    } catch (caught) {
      if (!controller.signal.aborted) setError(caught);
    } finally {
      pending.current = null;
      if (!controller.signal.aborted) setLoading(false);
    }
  }

  const targetLang = (result?.detected_resident_language && result.detected_resident_language !== 'vi')
    ? result.detected_resident_language
    : suggestedTargetLanguage;

  return <div className="workflow-triage-suggestion">
    <button type="button" className="button-secondary" disabled={disabled || loading} onClick={generate}>
      {copyText('Tạo bản nháp phản hồi')}
    </button>
    {loading && <p role="status">{copyText('Đang soạn bản nháp…')}</p>}
    {error && <p role="alert">{errorMessage(error)}</p>}
    {result && <div aria-live="polite">
      {(result.escalation_risk || result.resident_sentiment) && <div className="ai-translation-bar ai-translation-bar-compact" style={{ marginTop: 8 }}>
        {result.resident_sentiment && <span className="ai-translation-badge">
          {`${copyText('Sắc thái cư dân')}: ${copyText(SENTIMENT_LABELS[result.resident_sentiment] || result.resident_sentiment)}`}
        </span>}
        {result.escalation_risk && <span className="ai-translation-badge">
          {`${copyText('Rủi ro leo thang')}: ${copyText(RISK_LABELS[result.escalation_risk] || result.escalation_risk)}`}
        </span>}
      </div>}
      {Array.isArray(result.escalation_signals) && result.escalation_signals.length > 0 && <ul>
        {result.escalation_signals.map((sig, idx) => <li key={idx}><small>{copyText(sig)}</small></li>)}
      </ul>}
      <h4>{copyText('Tóm tắt diễn biến')}</h4>
      <ul>{result.summary.map((item, index) => <li key={index}>{item}</li>)}</ul>
      <h4>{copyText('Bản nháp phản hồi')}</h4>
      <p style={{ whiteSpace: 'pre-wrap' }}>{result.draft_reply}</p>
      <DraftTranslationBar
        client={client}
        text={result.draft_reply}
        enabled={translationEnabled}
        suggestedTargetLanguage={targetLang}
        onReplace={!disabled && canInsert ? translated => onInsert(translated) : undefined}
        onAppendBilingual={!disabled && canInsert ? bilingual => onInsert(bilingual) : undefined}
      />
      <details>
        <summary>{copyText('Nguồn tham chiếu')}</summary>
        <ul>{result.sources.map((source, index) => <li key={index}>
          <strong>{source.title}{source.section && ` · ${source.section}`}</strong>
          <p>{source.excerpt}</p>
        </li>)}</ul>
      </details>
      <button type="button" className="button-secondary" disabled={disabled || !canInsert}
        onClick={() => onInsert(result.draft_reply)}>
        {copyText(insertLabel)}
      </button>
      {!canInsert && <p>{copyText(blockedMessage)}</p>}
    </div>}
  </div>;
}
