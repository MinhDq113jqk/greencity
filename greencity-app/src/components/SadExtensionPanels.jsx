import { assistantReplyCopy } from '../preferences/serverCopy.js';
import { message as copyText, messageLocale, phrase } from "../preferences/messages.js";
import React, { useEffect, useRef, useState } from 'react';
import { Field, Page, Records, State, Badge, money, usePortalCommand, usePortalData } from './PortalPanels';
import { StructuredDetails } from './SadWorkDetails';
import { SchemaFields } from './SchemaFields';
import { serializeFields } from '../data/operationalForms';
import { GreenPet } from './assistant/GreenPet';
import { AiOperationsHub, getAgentDisplayLabel } from './AiOperationsHub';

export function ExtensionProgress({ client, row }) {
  const [open, setOpen] = useState(false);
  const state = usePortalData(client, `/operations/records/${row.id}/progress`, {}, open);
  return <section><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Tiến độ, nghĩa vụ & nguồn kết quả")}</button>{open && <><State state={state} />{state.data?.debt_vnd != null && <p>{copyText("Công nợ: ")}{money(state.data.debt_vnd)}{copyText(" · Cọc đang giữ: ")}{money(state.data.deposit_held_vnd)}</p>}{state.data?.remaining_commitment_vnd != null && <p>{copyText("Cam kết chưa phân bổ: ")}{money(state.data.remaining_commitment_vnd)}</p>}<StructuredDetails value={state.data} /></>}</section>;
}

export function ClaimOutcome({ row, command, path }) {
  const [form, setForm] = useState({ decision: row.status === 'ACCEPTED' ? 'PAID' : 'ACCEPTED', amount_vnd: '', provider_reference: '', evidence_reference: '', decided_on: '' });
  return <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`${path}/${row.id}/actions`, { action: 'CLAIM_OUTCOME', expected_version: row.version, reason: form.evidence_reference, data: { ...form, amount_vnd: Number(form.amount_vnd) } }); }}><Field label={copyText("Kết quả của bên bảo hiểm")}><select value={form.decision} onChange={e => setForm(v => ({ ...v, decision: e.target.value }))}>{(row.status === 'ACCEPTED' ? [['PAID', 'Đã chi trả']] : [['ACCEPTED', 'Chấp nhận'], ['REJECTED', 'Từ chối']]).map(([k,l]) => <option key={k} value={k}>{copyText(l)}</option>)}</select></Field>{[['provider_reference', 'Mã quyết định / chứng từ chi trả', 'text'], ['amount_vnd', 'Số tiền theo quyết định (VND)', 'number'], ['evidence_reference', 'Căn cứ đối chiếu', 'text'], ['decided_on', 'Ngày kết quả', 'date']].map(([key,label,type]) => <Field key={key} label={copyText(label)} type={type} required min={type === 'number' ? 0 : undefined} value={form[key]} onChange={e => setForm(v => ({ ...v, [key]:e.target.value }))} />)}<button className="button-secondary" disabled={command.busy}>{copyText("Ghi kết quả bảo hiểm")}</button></form>;
}

export function ExchangePanel({ client, row, command, options }) {
  const [adapter, setAdapter] = useState(row.adapter === 'JSON_FILE' ? 'JSON_FILE' : 'JSON_REGISTRY');
  const [status, setStatus] = useState(row.status === 'ACTIVE' ? 'ACTIVE' : 'DISABLED'); const [type, setType] = useState('CREDENTIAL'); const [identifier, setIdentifier] = useState('');
  const contract = usePortalData(client, '/control/integrations/contract');
  const received = usePortalData(client, `/control/integrations/${row.id}/received`);
  const [feed, setFeed] = useState(''); const [form, setForm] = useState({}); const [inputError, setInputError] = useState(null);
  const schema = contract.data?.inputs?.[feed]?.schema;
  const sources = { ACCESS: ['CREDENTIAL'], PARKING: ['CREDENTIAL'], METER: ['METER'], ACCOUNTING: ['INVOICE','PAYMENT','EXPENSE'], BANK: ['PAYMENT'] }[row.kind] || [];
  const selectedType = sources.includes(type) ? type : sources[0];
  return <details><summary>{copyText("Thiết lập & trao đổi dữ liệu")}</summary><State state={contract} /><State state={{ error: inputError }} />
    <fieldset disabled={command.busy} style={{ border: 0, padding: 0, margin: 0, minWidth: 0 }}>
      <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`/control/integrations/${row.id}/configure`, { expected_version:row.version, adapter, status, reason:'Thiết lập kênh trao đổi GreenCity JSON' }); }}>
        <Field label={copyText("Kênh nhận")}><select value={adapter} onChange={e => setAdapter(e.target.value)}><option value="JSON_REGISTRY">{copyText("Sổ nhận GreenCity")}</option><option value="JSON_FILE">{copyText("Gói JSON và xác nhận đối chiếu")}</option></select></Field>
        <Field label={copyText("Trạng thái")}><select value={status} onChange={e => setStatus(e.target.value)}><option value="ACTIVE">{copyText("Hoạt động")}</option><option value="DISABLED">{copyText("Tạm dừng")}</option></select></Field><button className="button-secondary" disabled={command.busy}>{copyText("Lưu cấu hình")}</button>
      </form>
      <form className="portal-action-form" onSubmit={e => { e.preventDefault(); command.run(`/control/integrations/${row.id}/sources`, { action:'QUEUE', expected_version:row.version, reason:'Lập gói dữ liệu nguồn', data:{ source_type:selectedType, source_id:identifier } }); }}>
        <Field label={copyText("Nguồn trao đổi")}><select value={selectedType} onChange={e => {setType(e.target.value); setIdentifier('');}}>{sources.map(k => <option key={k} value={k}>{({CREDENTIAL:'Thẻ',METER:'Đồng hồ',INVOICE:'Hóa đơn',PAYMENT:'Thu tiền',EXPENSE:'Chứng từ chi'})[k]}</option>)}</select></Field><Field label={copyText("Mã hồ sơ nguồn")} value={identifier} onChange={e => setIdentifier(e.target.value)} required /><button className="button-secondary" disabled={command.busy}>{copyText("Lập gói trao đổi")}</button>
      </form>
      <Field label={copyText("Tiếp nhận dữ liệu")}><select value={feed} onChange={e => {setFeed(e.target.value);setForm({});setInputError(null);}}><option value="">{copyText("Chọn loại dữ liệu")}</option>{Object.entries(contract.data?.inputs || {}).filter(([,d]) => d.kind === row.kind).map(([k,d]) => <option key={k} value={k}>{copyText(d.label)}</option>)}</select></Field>
      {schema && <form className="portal-action-form" onSubmit={async e => {
        e.preventDefault(); if (command.busy) return; setInputError(null);
        try { const result = await command.run(`/control/integrations/${row.id}/${feed}`, serializeFields(schema, form)); if (result) { setForm({}); received.refresh(); } }
        catch (error) { setInputError(error); }
      }}><SchemaFields schema={schema} form={form} setForm={update => { setInputError(null); setForm(update); }} options={options} buildingId={row.building_id} /><button className="button-secondary" disabled={command.busy}>{copyText("Nhận và kiểm tra bản tin")}</button></form>}
    </fieldset><State state={received} /><StructuredDetails value={received.data} />
  </details>;
}

export function DeliveryPackage({ client, row }) {
  const [open, setOpen] = useState(false); const state = usePortalData(client, `/control/deliveries/${row.id}/package`, {}, open);
  return <section><button type="button" className="button-secondary" onClick={() => setOpen(!open)} aria-expanded={open}>{copyText("Mở gói dữ liệu & mã đối chiếu")}</button>{open && <><State state={state} />{state.data && <><StructuredDetails value={state.data} /><button className="button-secondary" type="button" onClick={() => { const url=URL.createObjectURL(new Blob([JSON.stringify(state.data,null,2)],{type:'application/json'})); const a=document.createElement('a');a.href=url;a.download=`greencity-${row.id}.json`;a.click();setTimeout(() => URL.revokeObjectURL(url),1000); }}>{copyText("Tải gói JSON")}</button></>}</>}</section>;
}

function AssistantReplyTranslation({ client, text, defaultLang = 'en' }) {
  const [targetLang, setTargetLang] = useState(defaultLang && defaultLang !== 'vi' && defaultLang !== 'other' ? defaultLang : 'en');
  const [state, setState] = useState({ loading: false, error: null, result: null, sourceText: '' });
  const pendingRef = useRef(null);
  useEffect(() => () => pendingRef.current?.abort(), []);
  const trimmed = typeof text === 'string' ? text.trim().slice(0, 4000) : '';
  if (!client || typeof client.previewTranslation !== 'function' || trimmed.length < 3) return null;
  const langs = [['en', 'English'], ['ko', '한국어'], ['ja', '日本語'], ['zh', '中文'], ['ru', 'Русский'], ['fr', 'Français'], ['vi', 'Tiếng Việt']];
  const run = async () => {
    pendingRef.current?.abort();
    const controller = new AbortController();
    pendingRef.current = controller;
    setState({ loading: true, error: null, result: null, sourceText: trimmed });
    try {
      const res = await client.previewTranslation({ text: trimmed, targetLanguage: targetLang, signal: controller.signal });
      if (!controller.signal.aborted) setState({ loading: false, error: null, result: res, sourceText: trimmed });
    } catch (error) {
      if (!controller.signal.aborted && error?.name !== 'AbortError') setState({ loading: false, error, result: null, sourceText: trimmed });
    } finally {
      if (pendingRef.current === controller) pendingRef.current = null;
    }
  };
  const currentResult = state.result && state.sourceText === trimmed && state.result.target_language === targetLang ? state.result : null;
  return <div className="portal-inline-action" style={{ marginTop: 8 }}>
    <select aria-label={copyText("Ngôn ngữ dịch câu trả lời")} value={targetLang} disabled={state.loading}
      onChange={e => { pendingRef.current?.abort(); setState({ loading: false, result: null, error: null, sourceText: '' }); setTargetLang(e.target.value); }}>
      {langs.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
    </select>{' '}
    <button type="button" className="button-secondary" disabled={state.loading} onClick={run}>
      {state.loading ? copyText("Đang dịch…") : copyText("Dịch nội dung trả lời")}
    </button>
    {state.error && <State state={{ error: state.error }} />}
    {currentResult && (currentResult.is_translated ? <div className="surface" style={{ marginTop: 8, padding: 10 }}>
      <small>{`${String(currentResult.detected_language).toUpperCase()} → ${String(currentResult.target_language).toUpperCase()} · ${copyText(currentResult.disclaimer)}`}</small>
      <p style={{ whiteSpace: 'pre-wrap', marginTop: 4 }}>{currentResult.translated_text}</p>
    </div> : <p className="ai-translation-note" style={{ marginTop: 6 }}>{copyText("Nội dung đã ở ngôn ngữ đã chọn.")}</p>)}
  </div>;
}

function CitationSource({ client, citation, unitId, index }) {
  const [open, setOpen] = useState(false);
  const state = usePortalData(client, `/assistant/sources/${citation.source.replaceAll('_','-')}/${citation.id}`, {unit_id:unitId}, open);
  const effectiveDate = citation.effective_at && new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'medium', timeZone: 'Asia/Ho_Chi_Minh',
  }).format(new Date(citation.effective_at));
  return <li>{index && `[${index}] `}{phrase("{0} · Phiên bản {1} ", citation.title, citation.version)}
    {citation.section && <span>· {citation.section} </span>}
    {effectiveDate && <span>· {copyText("Ngày hiệu lực")} {effectiveDate} </span>}
    <button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>{copyText("Xem nguồn")}</button>
    {open && <><State state={state} />{state.data && <><p>{state.data.version !== citation.version ? copyText("Nguồn đã thay phiên bản sau phản hồi này.") : copyText("Nguồn khớp phiên bản phản hồi.")}</p><StructuredDetails value={state.data} /></>}</>}
  </li>;
}

export function GroundedAssistantWorkspace({ client, roles = [] }) {
  const options = usePortalData(client, '/assistant/options');
  const [selected, setSelected] = useState('');
  const units = options.data?.units || [];
  const unitId = units.some(unit => unit.id === selected) ? selected : '';
  const selectedUnit = units.find(unit => unit.id === unitId);
  return <section className="portal-page" aria-label="GreenAssistant">
    <State state={options} />
    {options.data && <><div className="surface portal-form"><Field label={copyText("Căn hộ cần hỗ trợ")}><select value={unitId} onChange={event => setSelected(event.target.value)}><option value="">{copyText("Tra cứu trong phạm vi được giao")}</option>{units.map(unit => <option key={unit.id} value={unit.id}>{unit.unit_number} · {unit.building_name}</option>)}</select></Field></div>
      <GroundedAssistantPanel key={unitId || 'all'} client={client} unitId={unitId} roles={roles} />
      <AiOperationsHub client={client} buildingId={selectedUnit?.building_id || ''} unitId={unitId} roles={roles} />
    </>}
  </section>;
}

export function GroundedAssistantPanel({ client, unitId, roles = [] }) {
  const history = usePortalData(client, '/assistant/conversations'); const options = usePortalData(client, '/assistant/options', {unit_id:unitId});
  const [selected, setSelected] = useState(''); const [mode, setMode] = useState('SEARCH'); const [query, setQuery] = useState(''); const [requestId,setRequestId] = useState(''); const [categoryId,setCategoryId] = useState('');
  const userPickedMode = useRef(false);
  useEffect(() => {
    if (!userPickedMode.current && options.data?.workflow_enabled === true) {
      setMode('WORKFLOW');
    }
  }, [options.data?.workflow_enabled]);
  const [statusReference,setStatusReference] = useState('');
  const [statusSource,statusId] = statusReference.split(':');
  const statusChoices = [...(options.data?.requests || []).map(r => ({...r,source:'service_requests'})),...(options.data?.records || [])];
  const statusField = <Field label={copyText("Hồ sơ cần tra cứu")}><select required value={statusReference} onChange={e => setStatusReference(e.target.value)}><option value="">{copyText("Chọn hồ sơ hoặc yêu cầu")}</option>{statusChoices.map(r => <option key={`${r.source}:${r.id}`} value={`${r.source}:${r.id}`}>{copyText(r.label)}</option>)}</select></Field>;
  const contextRevision = useRef(0); const submittedRevision = useRef(null);
  const [celebrateKey, setCelebrateKey] = useState(0);
  const [result,setResult] = useState(null); const command = usePortalCommand(client, row => { if (submittedRevision.current === contextRevision.current) { setResult(row); setSelected(row.id); setCelebrateKey(value => value + 1); } history.refresh(); });
  const [knowledgeAnswer, setKnowledgeAnswer] = useState(null);
  const knowledgeCommand = usePortalCommand(client, answer => { setKnowledgeAnswer(answer); setCelebrateKey(value => value + 1); });
  const [workflowHistory, setWorkflowHistory] = useState([]);
  const [workflowSession, setWorkflowSession] = useState({ id: null, version: null });
  const submittedWorkflowQueryRef = useRef('');
  const workflowCommand = usePortalCommand(client, answer => {
    if (answer?.conversation_id) {
      setWorkflowSession({ id: answer.conversation_id, version: answer.conversation_version || 1 });
    }
    const usedQuery = submittedWorkflowQueryRef.current || query.trim();
    setWorkflowHistory(prev => [...prev, { query: usedQuery, response: answer }]);
    submittedWorkflowQueryRef.current = '';
    setQuery('');
    setCelebrateKey(value => value + 1);
  });
  const submitWorkflowPrompt = promptText => {
    const clean = String(promptText || '').trim();
    if (!clean || busy) return;
    submittedWorkflowQueryRef.current = clean;
    const turns = workflowHistory.slice(-3).flatMap(item => [
      { role: 'user', content: item.query.slice(0, 2000) },
      { role: 'assistant', content: String(item.response?.reply || '').slice(0, 2000) },
    ]).filter(item => item.content);
    workflowCommand.run('/assistant/workflow', {
      query: clean,
      unit_id: unitId || null,
      history: turns,
      ...(workflowSession.id ? { conversation_id: workflowSession.id } : {}),
      ...(Number.isInteger(workflowSession.version) && workflowSession.version >= 1 ? { expected_version: workflowSession.version } : {}),
    });
  };
  const resumeCommand = usePortalCommand(client, res => {
    setWorkflowSession({ id: res.conversation_id, version: res.conversation_version });
    setWorkflowHistory(prev => prev.map(entry =>
      entry.response?.checkpoint?.checkpoint_id && entry.response.checkpoint.checkpoint_id === res.checkpoint?.checkpoint_id
        ? { ...entry, response: { ...entry.response, checkpoint: res.checkpoint, reply: `${entry.response.reply}\n\n${res.reply}` } }
        : entry,
    ));
    setCelebrateKey(value => value + 1);
  });
  const askingKnowledge = mode === 'KNOWLEDGE' && options.data?.knowledge_enabled === true;
  const usingWorkflow = mode === 'WORKFLOW' && options.data?.workflow_enabled === true;
  const busy = command.busy || knowledgeCommand.busy || workflowCommand.busy || resumeCommand.busy;
  const row = result?.id === selected ? result : history.data?.items?.find(r => r.id === selected);
  const [selectedPromptDomain, setSelectedPromptDomain] = useState('');
  const [quickPromptsExpanded, setQuickPromptsExpanded] = useState(true);
  const promptGroups = Array.isArray(options.data?.prompt_groups)
    ? options.data.prompt_groups.filter(g => g && Array.isArray(g.prompts) && g.prompts.length > 0)
    : [];
  const activePromptGroup = promptGroups.find(g => g.code === selectedPromptDomain) || promptGroups[0] || null;
  const quickPrompts = activePromptGroup?.prompts?.length > 0
    ? activePromptGroup.prompts
    : (Array.isArray(options.data?.suggested_prompts) ? options.data.suggested_prompts : []);
  const handleQuickPromptClick = promptText => {
    const clean = String(promptText || '').trim();
    if (!clean || busy) return;
    if (usingWorkflow) {
      submitWorkflowPrompt(clean);
      return;
    }
    setQuery(clean);
    if (askingKnowledge) {
      setKnowledgeAnswer(null);
      knowledgeCommand.run('/assistant/knowledge', { query: clean, unit_id: unitId || null });
      return;
    }
    if (mode === 'SEARCH') {
      submittedRevision.current = contextRevision.current;
      command.run('/assistant/support', {
        mode: 'SEARCH',
        query: clean,
        unit_id: unitId || null,
        conversation_id: row?.id || null,
        expected_version: row?.version || null,
      });
    }
  };
  return <Page title="GreenAssistant" description={copyText("Tra cứu nguồn được công bố, xem hồ sơ và chuyển nội dung tới CSKH.")} logo={<div className="assistant-page-logo"><GreenPet playWelcome thinking={busy} listening={query.trim().length > 0 && !busy} celebrateKey={celebrateKey} /></div>} onRefresh={history.refresh}>
    <State state={history} /><State state={options} /><State state={command} />
    {quickPrompts.length > 0 && <section className="surface portal-stack" style={{ padding: 12, marginBottom: 10 }} aria-label={copyText("Câu hỏi gợi ý nhanh theo nghiệp vụ")}>
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
        <strong style={{ fontSize: 13 }}>{phrase("Câu hỏi nhanh theo nghiệp vụ ({0})", quickPrompts.length)}</strong>
        <button type="button" className="button-secondary" onClick={() => setQuickPromptsExpanded(v => !v)} aria-expanded={quickPromptsExpanded}>
          {copyText(quickPromptsExpanded ? "Thu gọn gợi ý" : "Hiện câu hỏi gợi ý")}
        </button>
      </div>
      {quickPromptsExpanded && <>
        {promptGroups.length > 1 && <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
          {promptGroups.map(group => <button
            key={group.code}
            type="button"
            className={activePromptGroup?.code === group.code ? 'resident-primary' : 'button-secondary'}
            onClick={() => setSelectedPromptDomain(group.code)}
          >{copyText(group.label)}</button>)}
        </div>}
        <div style={{ display: 'grid', gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 270px), 1fr))', gap: 8 }}>
          {quickPrompts.map(question => <button
            key={question}
            type="button"
            className="button-secondary"
            style={{ textAlign: 'left', justifyContent: 'flex-start', lineHeight: 1.4 }}
            disabled={busy}
            onClick={() => handleQuickPromptClick(copyText(question))}
          >{copyText(question)}</button>)}
        </div>
      </>}
    </section>}
    {!askingKnowledge && !usingWorkflow && <Field label={copyText("Cuộc trao đổi")}><select value={selected} onChange={e => { contextRevision.current += 1; setSelected(e.target.value); setResult(null); }}><option value="">{copyText("Mở cuộc mới")}</option>{history.data?.items?.map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></Field>}
    <form className="portal-form" onSubmit={e => {
      e.preventDefault();
      if (busy) return;
      if (usingWorkflow) {
        submitWorkflowPrompt(query);
        return;
      }
      if (askingKnowledge) {
        setKnowledgeAnswer(null);
        knowledgeCommand.run('/assistant/knowledge', { query, unit_id: unitId || null });
        return;
      }
      submittedRevision.current = contextRevision.current;
      const record = mode === 'STATUS' && statusSource && statusSource !== 'service_requests';
      command.run('/assistant/support',{mode,query,unit_id:unitId || null,
        request_id:mode === 'STATUS' ? (statusSource === 'service_requests' ? statusId : null) : ['SUMMARY','DRAFT'].includes(mode) ? requestId || null : null,
        record_source:record ? statusSource : null,record_id:record ? statusId : null,
        category_id:categoryId || null,conversation_id:row?.id || null,expected_version:row?.version || null});
    }}>
      <Field label={copyText("Nội dung cần hỗ trợ")} required minLength={usingWorkflow ? 1 : 3} maxLength={askingKnowledge ? 1000 : 2000} value={query} onChange={e => setQuery(e.target.value)} />
      <Field label={copyText("Thao tác")}><select value={mode} disabled={busy} onChange={e => {
        userPickedMode.current = true;
        setKnowledgeAnswer(null);
        setMode(e.target.value);
      }}>
        {[
          ...(options.data?.workflow_enabled ? [['WORKFLOW', copyText("Trò chuyện AI đa bước")]] : []),
          ...(options.data?.knowledge_enabled ? [['KNOWLEDGE', copyText("Hỏi nội quy")]] : []),
          ['SEARCH', 'Tra cứu sổ tay / quy định'], ['STATUS', 'Xem trạng thái yêu cầu / hồ sơ'],
          ['SUMMARY', 'Tóm tắt diễn biến'],
          ...(roles.some(r => ['admin', 'director', 'cskh'].includes(r)) ? [['DRAFT', 'Soạn bản nháp phản hồi']] : []),
          ['HANDOFF', 'Chuyển đến CSKH'],
        ].map(([value, label]) => <option key={value} value={value}>{label}</option>)}
      </select></Field>
      {mode === 'STATUS' && statusField}
      {['SUMMARY','DRAFT'].includes(mode) && <Field label={copyText("Yêu cầu nguồn")}><select value={requestId} onChange={e => setRequestId(e.target.value)} required={mode !== 'DRAFT'}><option value="">{copyText("Chọn yêu cầu")}</option>{options.data?.requests?.map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field>}
      {mode === 'HANDOFF' && <Field label={copyText("Danh mục tiếp nhận")}><select value={categoryId} onChange={e => setCategoryId(e.target.value)} required><option value="">{copyText("Chọn danh mục")}</option>{options.data?.categories?.map(r => <option key={r.id} value={r.id}>{copyText(r.label)}</option>)}</select></Field>}
      <button className="resident-primary" disabled={busy || mode === 'HANDOFF' && !unitId || mode === 'KNOWLEDGE' && !askingKnowledge || mode === 'WORKFLOW' && !usingWorkflow}>
        {usingWorkflow ? copyText("Gửi câu hỏi AI") : askingKnowledge ? copyText("Hỏi nội quy") : mode === 'HANDOFF' ? copyText("Chuyển đến CSKH") : copyText("Tra cứu và lưu trao đổi")}
      </button>
      {mode === 'HANDOFF' && !unitId && <p>{copyText("Chọn căn hộ để chuyển yêu cầu đến CSKH.")}</p>}
    </form>
    {usingWorkflow ? <div aria-live="polite">
      <State state={{ loading: workflowCommand.busy || resumeCommand.busy, error: workflowCommand.error || resumeCommand.error }} />
      {workflowHistory.map((item, idx) => <article key={idx} className="surface portal-record" style={{ marginTop: 10 }}>
        <h2>{item.query}</h2>
        <p style={{ whiteSpace: 'pre-wrap' }}>{item.response.reply}</p>
        <small>{`${item.response.agent_code ? `${getAgentDisplayLabel(item.response.agent_code)} · ` : ''}${copyText("Luồng xử lý")}: ${(item.response.routes || []).join(', ')} · ${item.response.evaluation?.status || 'VERIFIED'}${item.response.retrieval_strategy ? ` · ${item.response.retrieval_strategy}` : ''}${item.response.reranker ? ` · ${item.response.reranker}` : ''}`}</small>
        {item.response.tool_cards?.length > 0 && <div style={{ marginTop: 8, display: 'grid', gap: 6 }}>
          {item.response.tool_cards.map((card, cIdx) => <div key={`${card.tool_name}:${cIdx}`} className="surface" style={{ padding: '8px 10px' }}>
            <strong>{card.title}</strong>
            <p style={{ margin: '2px 0 0', fontSize: 13 }}>{card.summary}</p>
          </div>)}
        </div>}
        {item.response.checkpoint?.status === 'COLLECTING_SLOTS' && item.response.checkpoint.available_units?.length > 0 && <div className="portal-inline-action" style={{ marginTop: 8, display: 'flex', gap: 6, flexWrap: 'wrap', alignItems: 'center' }}>
          <small>{copyText("Chọn nhanh căn hộ để tiếp tục:")}</small>
          {item.response.checkpoint.available_units.map(u => <button key={u.id} type="button" className="button-secondary" disabled={busy} onClick={() => submitWorkflowPrompt(u.unit_number)}>{u.unit_number}</button>)}
        </div>}
        {item.response.checkpoint?.status === 'AWAITING_APPROVAL' && workflowSession.id && <div className="portal-inline-action" style={{ marginTop: 8, display: 'flex', gap: 8, flexWrap: 'wrap' }}>
          <button type="button" className="resident-primary" disabled={busy} onClick={() => resumeCommand.run('/assistant/workflow/resume', {
            conversation_id: workflowSession.id,
            expected_version: workflowSession.version || 1,
            checkpoint_id: item.response.checkpoint.checkpoint_id,
            decision: 'APPROVE',
          })}>{copyText("Xác nhận tạo yêu cầu")}</button>
          <button type="button" className="button-secondary" disabled={busy} onClick={() => resumeCommand.run('/assistant/workflow/resume', {
            conversation_id: workflowSession.id,
            expected_version: workflowSession.version || 1,
            checkpoint_id: item.response.checkpoint.checkpoint_id,
            decision: 'CANCEL',
          })}>{copyText("Hủy đề xuất")}</button>
        </div>}
        {item.response.checkpoint?.status === 'EXECUTED' && item.response.checkpoint.created_request_code && <p style={{ marginTop: 6 }}><strong>{phrase("Đã tạo phiếu {0}", item.response.checkpoint.created_request_code)}</strong></p>}
        {item.response.checkpoint?.status === 'CANCELLED' && <p style={{ marginTop: 6 }}><small>{copyText("Đã hủy đề xuất")}</small></p>}
        {options.data?.translation_enabled === true && <AssistantReplyTranslation
          key={`wf-${idx}-${item.response.detected_language || 'vi'}`}
          client={client} text={item.response.reply} defaultLang={item.response.detected_language || 'en'} />}
        {item.response.citations?.length > 0 && <ul>{item.response.citations.filter(c => ['portal_content', 'service_requests', 'commercial_businesses', 'assets', 'security_shifts'].includes(c.source)).map((citation, cidx) =>
          <CitationSource key={`${citation.id}:${cidx}`} index={cidx + 1} client={client} citation={citation} unitId={unitId} />
        )}</ul>}
      </article>)}
    </div> : askingKnowledge ? <div aria-live="polite">
      <State state={{ loading: knowledgeCommand.busy, error: knowledgeCommand.error }} />
      {knowledgeAnswer && <article className="surface portal-record">
        <p style={{ whiteSpace: 'pre-wrap' }}>{copyText(knowledgeAnswer.reply)}</p>
        {options.data?.translation_enabled === true && <AssistantReplyTranslation
          key={`${knowledgeAnswer.reply}:${knowledgeAnswer.detected_language || 'vi'}`}
          client={client} text={knowledgeAnswer.reply} defaultLang={knowledgeAnswer.detected_language || 'en'} />}
        {knowledgeAnswer.citations?.length > 0 && <ul>{knowledgeAnswer.citations.map((citation, index) =>
          <CitationSource key={`${citation.id}:${index}`} index={index + 1} client={client} citation={citation} unitId={unitId} />
        )}</ul>}
        {knowledgeAnswer.needs_handoff && <button type="button" className="button-secondary" onClick={() => {
          contextRevision.current += 1;
          setSelected('');
          setResult(null);
          setMode('HANDOFF');
        }}>{copyText("Chuyển tới người phụ trách")}</button>}
      </article>}
    </div> : <Records items={row?.messages?.map((m,i) => ({...m,id:`${row.id}:${i}`}))}>{m => <><h2>{m.query}</h2><p style={{whiteSpace:'pre-wrap'}}>{assistantReplyCopy(m.reply)}</p>{options.data?.translation_enabled === true && <AssistantReplyTranslation client={client} text={m.reply} />}<ul>{m.citations?.map(c => <CitationSource key={`${c.source}:${c.id}`} client={client} citation={c} unitId={unitId} />)}</ul>{m.needs_handoff && <button type="button" className="button-secondary" onClick={() => setMode('HANDOFF')}>{copyText("Chuyển tới người phụ trách")}</button>}</>}</Records>}
  </Page>;
}
