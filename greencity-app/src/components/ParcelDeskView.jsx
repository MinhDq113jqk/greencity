import { messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ParcelLabelPanel } from './ParcelLabelPanel';
import { CameraCaptureButton } from './CameraCaptureButton';
import {
  AlertCircle, Archive, CheckCircle2, ChevronRight, Clock3, Copy, Eye, KeyRound,
  LoaderCircle, MapPin, Package, RefreshCw, Search, ShieldAlert, UserRoundCheck,
  XCircle,
} from 'lucide-react';

const STATUS_META = {
  RECEIVED: ['Đã tiếp nhận', 'blue'],
  READY_FOR_PICKUP: ['Chờ người nhận', 'amber'],
  HANDED_OVER: ['Đã bàn giao', 'emerald'],
  RETURNED: ['Đã trả lại', 'rose'],
  LOST: ['Thất lạc', 'rose'],
  DAMAGED: ['Hư hỏng', 'rose'],
};

const STATUS_FILTERS = [
  ['ALL', 'Tất cả'],
  ['RECEIVED', 'Mới nhận'],
  ['READY_FOR_PICKUP', 'Chờ nhận'],
  ['HANDED_OVER', 'Đã bàn giao'],
  ['EXCEPTIONS', 'Ngoại lệ'],
];

const EXCEPTION_STATUSES = new Set(['RETURNED', 'LOST', 'DAMAGED']);
const CASE_SOURCE_STATUSES = new Set(['HANDED_OVER', ...EXCEPTION_STATUSES]);
const EMPTY_INTAKE = {
  building_id: '', unit_id: '', recipient_person_id: '', parcel_code: '', carrier_reference: '',
  recipient_name_snapshot: '', recipient_contact_snapshot: '', storage_location: '', pin: '', received_at: '',
  labelFields: [],
};

function clearLabelFields(intake) {
  const next = { ...intake, labelFields: [] };
  for (const field of intake.labelFields) next[field] = '';
  return next;
}

const commandKey = prefix => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`}`;
const formatTime = value => value ? new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value)) : '—';
const toIso = value => {
  if (!value) return undefined;
  const parsed = new Date(value);
  return Number.isNaN(parsed.valueOf()) ? '' : parsed.toISOString();
};
const shortId = value => value ? `${value.slice(0, 8)}…${value.slice(-4)}` : '—';

const errorCopy = error => {
  if (error?.code === 'ERR-SCOPE-NOTFOUND') return 'Bản ghi không còn trong phạm vi phiên hiện tại. Hãy tải lại danh sách.';
  if (error?.code === 'ERR-PIN-INVALID') return 'PIN chưa đúng. Kiểm tra lại mã người nhận trước khi thử lại.';
  if (error?.code === 'ERR-PIN-LOCKED') return 'PIN đang bị khóa tạm thời sau nhiều lần sai. Chờ hết thời gian khóa rồi thử lại.';
  if (error?.code === 'ERR-CONFLICT') return 'Bản ghi vừa được cập nhật ở nơi khác. Tải lại để lấy version mới.';
  if (error?.code === 'ERR-STATE-TRANSITION') return 'Trạng thái hiện tại không cho phép thao tác này.';
  if (error?.code === 'ERR-DUPLICATE') return 'Mã bưu phẩm đã tồn tại trong site này. Kiểm tra mã rồi thử lại.';
  return error?.message || 'Máy chủ chưa thể hoàn tất thao tác.';
};

function StatusBadge({ value }) {
  const [label, color] = STATUS_META[value] || [value, 'blue'];
  return <span className={`status-badge status-${color}`}><span className="parcel-status-dot" aria-hidden="true" />{copyText(label)}</span>;
}

export function ParcelDeskView({ account, client, onToast, initialRecordId = '' }) {
  const [state, setState] = useState({ items: [], total: 0, loading: true, error: null });
  const [statusFilter, setStatusFilter] = useState('ALL');
  const [query, setQuery] = useState('');
  const [selectedId, setSelectedId] = useState(initialRecordId || null);
  const [focusId, setFocusId] = useState(initialRecordId || '');
  const [focusError, setFocusError] = useState('');
  const detailHeadingRef = useRef(null);
  const [intakeOpen, setIntakeOpen] = useState(false);
  const [intake, setIntake] = useState(EMPTY_INTAKE);
  const [handoverPin, setHandoverPin] = useState('');
  const [exception, setException] = useState({ status: 'RETURNED', reason: '' });
  const [formError, setFormError] = useState('');
  const [busy, setBusy] = useState('');
  const [context, setContext] = useState({ loading: false, error: null, caseRecord: null, incident: null, evidence: [], timeline: [] });
  const [contextNonce, setContextNonce] = useState(0);
  const [caseReason, setCaseReason] = useState('');
  const [incidentForm, setIncidentForm] = useState({ incident_id: '', reason: '' });
  const [evidenceFile, setEvidenceFile] = useState(null);
  const [evidencePreview, setEvidencePreview] = useState(null);
  const errorRef = useRef(null);
  const intakeRef = useRef(null);
  const intentsRef = useRef(new Map());

  const intentFor = (name, payload) => {
    const fingerprint = JSON.stringify(payload);
    const existing = intentsRef.current.get(name);
    if (existing?.fingerprint === fingerprint) return existing;
    const next = { fingerprint, idempotencyKey: commandKey(`parcel-${name}`) };
    intentsRef.current.set(name, next);
    return next;
  };
  const clearIntent = name => intentsRef.current.delete(name);

  const load = async signal => {
    setState(previous => ({ ...previous, loading: true, error: null }));
    try {
      const [result, directParcel] = await Promise.all([
        client.listParcels({
          status: statusFilter === 'ALL' || statusFilter === 'EXCEPTIONS' ? undefined : statusFilter,
          page: 1, page_size: 50, signal,
        }),
        focusId && client.getParcel
          ? client.getParcel(focusId, { signal }).catch(err => {
              if (err?.name !== 'AbortError') setFocusError(errorCopy(err));
              return null;
            })
          : Promise.resolve(null),
      ]);
      const mergedItems = directParcel && !result.items.some(item => item.id === directParcel.id)
        ? [directParcel, ...result.items]
        : result.items;
      if (directParcel) setFocusError('');
      setState({ items: mergedItems, total: Math.max(result.total, mergedItems.length), loading: false, error: null });
      setSelectedId(previous => {
        if (directParcel) return directParcel.id;
        return mergedItems.some(item => item.id === previous) ? previous : (mergedItems[0]?.id || null);
      });
      if (directParcel) {
        window.requestAnimationFrame(() => detailHeadingRef.current?.focus({ preventScroll: true }));
      }
      return result;
    } catch (error) {
      if (error?.name !== 'AbortError') setState(previous => ({ ...previous, loading: false, error }));
      return null;
    }
  };

  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal);
    return () => controller.abort();
  }, [client, statusFilter, focusId]);

  useEffect(() => { if (formError) errorRef.current?.focus(); }, [formError]);
  useEffect(() => {
    if (intakeOpen) window.requestAnimationFrame(() => document.getElementById('parcel-intake-code')?.focus());
  }, [intakeOpen]);
  useEffect(() => {
    setHandoverPin('');
    setException({ status: 'RETURNED', reason: '' });
    setCaseReason('');
    setIncidentForm({ incident_id: '', reason: '' });
    setEvidenceFile(null);
    setEvidencePreview(null);
  }, [selectedId]);

  useEffect(() => () => {
    if (evidencePreview?.url) URL.revokeObjectURL(evidencePreview.url);
  }, [evidencePreview?.url]);

  useEffect(() => {
    if (!selectedId) {
      setContext({ loading: false, error: null, caseRecord: null, incident: null, evidence: [], timeline: [] });
      return undefined;
    }
    const controller = new AbortController();
    const optional = promise => promise.catch(error => {
      if (error?.code === 'ERR-SCOPE-NOTFOUND') return null;
      throw error;
    });
    setContext(previous => ({ ...previous, loading: true, error: null }));
    Promise.all([
      optional(client.getParcelCase(selectedId, { signal: controller.signal })),
      optional(client.getParcelIncident(selectedId, { signal: controller.signal })),
      client.listParcelEvidence(selectedId, { signal: controller.signal }),
      client.getParcelTimeline(selectedId, { signal: controller.signal }),
    ]).then(([caseRecord, incident, evidence, timeline]) => {
      setContext({ loading: false, error: null, caseRecord, incident, evidence: evidence.items, timeline: timeline.items });
    }).catch(error => {
      if (error?.name !== 'AbortError') setContext(previous => ({ ...previous, loading: false, error }));
    });
    return () => controller.abort();
  }, [client, selectedId, contextNonce]);

  const filteredItems = useMemo(() => {
    const normalized = query.trim().toLocaleLowerCase('vi-VN');
    return state.items.filter(item => {
      if (statusFilter === 'EXCEPTIONS' && !EXCEPTION_STATUSES.has(item.status)) return false;
      if (!normalized) return true;
      return [item.parcel_code, item.recipient_name_snapshot, item.recipient_contact_snapshot,
        item.storage_location, item.unit_id].filter(Boolean)
        .some(value => String(value).toLocaleLowerCase('vi-VN').includes(normalized));
    });
  }, [query, state.items, statusFilter]);

  const selected = state.items.find(item => item.id === selectedId) || null;
  const counts = useMemo(() => ({
    total: state.total,
    received: state.items.filter(item => item.status === 'RECEIVED').length,
    ready: state.items.filter(item => item.status === 'READY_FOR_PICKUP').length,
    exceptions: state.items.filter(item => EXCEPTION_STATUSES.has(item.status)).length,
  }), [state.items, state.total]);

  const refresh = () => load();
  const run = async (name, action, success) => {
    setBusy(name);
    setFormError('');
    try {
      const result = await action();
      await load();
      setContextNonce(value => value + 1);
      // Only parcel commands return a parcel id. Case, incident and evidence
      // commands return their own resource id; keep the selected parcel open
      // so its linked workspace and audit context remain visible.
      setSelectedId(result?.parcel_code ? result.id : selectedId);
      onToast?.(success?.(result) || 'Đã cập nhật bưu phẩm.');
      return result;
    } catch (error) {
      if (error?.name !== 'AbortError') {
        // Failed commands can still advance a server version (for example a
        // wrong PIN is audited). Reconcile the selected parcel before the
        // operator submits the next command.
        await load();
        setFormError(`${errorCopy(error)}${error?.correlationId ? ` Mã đối chiếu: ${error.correlationId}` : ''}`);
      }
      return null;
    } finally {
      setBusy('');
    }
  };

  const changeIntakeField = (name, value) => {
    setIntake(previous => {
      if (name === 'building_id' && previous.building_id.trim().toLowerCase() !== value.trim().toLowerCase()) {
        return { ...clearLabelFields(previous), building_id: value, unit_id: '', recipient_person_id: '' };
      }
      const next = { ...previous, [name]: value, labelFields: previous.labelFields.filter(field => field !== name) };
      if (name === 'unit_id' && previous.unit_id.trim().toLowerCase() !== value.trim().toLowerCase()
        && next.labelFields.includes('recipient_person_id')) {
        next.recipient_person_id = '';
        next.labelFields = next.labelFields.filter(field => field !== 'recipient_person_id');
      }
      return next;
    });
    clearIntent('create');
  };

  const updateIntake = event => changeIntakeField(event.target.name, event.target.value);

  const changeLabelImage = () => {
    setIntake(clearLabelFields);
    clearIntent('create');
  };

  const applyLabel = (buildingId, label, candidate) => {
    setIntake(previous => {
      if (previous.building_id.trim().toLowerCase() !== buildingId) return previous;
      const next = { ...previous };
      const filled = new Set(previous.labelFields);
      const suggestions = {
        carrier_reference: label.carrier_reference,
        recipient_name_snapshot: label.recipient_name || candidate?.recipient_name || (candidate ? '' : null),
        recipient_contact_snapshot: label.phone_digits?.length > 4 ? label.phone_digits : null,
      };
      for (const [field, value] of Object.entries(suggestions)) {
        if (value !== null && (!previous[field].trim() || filled.has(field))) {
          next[field] = value;
          filled.add(field);
        }
      }
      if (candidate) {
        next.unit_id = candidate.unit_id;
        next.recipient_person_id = candidate.recipient_person_id || '';
        filled.add('unit_id').add('recipient_person_id');
      }
      return { ...next, labelFields: [...filled] };
    });
    clearIntent('create');
  };

  const openIntake = () => {
    if (selected) {
      setIntake(previous => {
        const buildingId = previous.building_id.trim().toLowerCase() || selected.building_id;
        const defaultUnit = buildingId === selected.building_id ? selected.unit_id : '';
        return { ...previous, building_id: buildingId, unit_id: previous.unit_id || defaultUnit };
      });
    }
    setFormError('');
    setIntakeOpen(true);
    window.setTimeout(() => intakeRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' }), 0);
  };

  const createParcel = event => {
    event.preventDefault();
    const receivedAt = toIso(intake.received_at);
    if (!intake.building_id.trim() || !intake.unit_id.trim() || !intake.parcel_code.trim()
      || !intake.recipient_name_snapshot.trim() || intake.pin.trim().length < 4 || (intake.received_at && !receivedAt)) {
      setFormError('Vui lòng nhập đầy đủ mã tòa nhà, mã căn hộ, mã bưu phẩm, tên người nhận và mã PIN tối thiểu 4 ký tự. Thời điểm nhận phải hợp lệ.');
      return;
    }
    const body = {
      building_id: intake.building_id.trim(), unit_id: intake.unit_id.trim(),
      recipient_person_id: intake.recipient_person_id.trim() || null,
      parcel_code: intake.parcel_code.trim(), carrier_reference: intake.carrier_reference.trim() || null,
      recipient_name_snapshot: intake.recipient_name_snapshot.trim(),
      recipient_contact_snapshot: intake.recipient_contact_snapshot.trim() || null,
      storage_location: intake.storage_location.trim() || null, pin: intake.pin,
      ...(receivedAt ? { received_at: receivedAt } : {}),
    };
    const intent = intentFor('create', body);
    run('create', () => client.createParcel(body, { idempotencyKey: intent.idempotencyKey }), result => `Đã tiếp nhận ${result.parcel_code}.`).then(result => {
      if (!result) return;
      clearIntent('create');
      setIntake(EMPTY_INTAKE);
      setIntakeOpen(false);
    });
  };

  const markReady = () => {
    if (!selected) return;
    const payload = { parcel_id: selected.id, expected_version: selected.version };
    const intent = intentFor(`ready:${selected.id}`, payload);
    run(`ready:${selected.id}`, () => client.markParcelReady(selected.id, selected.version, { idempotencyKey: intent.idempotencyKey }), () => 'Đã chuyển bưu phẩm sang chờ người nhận.').then(result => {
      if (result) clearIntent(`ready:${selected.id}`);
    });
  };

  const handover = event => {
    event.preventDefault();
    if (!selected || handoverPin.trim().length < 1) {
      setFormError('Nhập PIN người nhận trước khi xác nhận bàn giao.');
      return;
    }
    const payload = { parcel_id: selected.id, expected_version: selected.version, pin: handoverPin };
    const intent = intentFor(`handover:${selected.id}`, payload);
    run(`handover:${selected.id}`, () => client.handoverParcel(selected.id, { expected_version: selected.version, pin: handoverPin }, { idempotencyKey: intent.idempotencyKey }), () => 'Đã xác nhận bàn giao bưu phẩm và lưu người thực hiện.').then(result => {
      if (result) { clearIntent(`handover:${selected.id}`); setHandoverPin(''); }
    });
  };

  const recordException = event => {
    event.preventDefault();
    if (!selected || exception.reason.trim().length < 3) {
      setFormError('Nhập lý do ngoại lệ ít nhất 3 ký tự trước khi ghi nhận.');
      return;
    }
    const payload = { parcel_id: selected.id, expected_version: selected.version, ...exception };
    const intent = intentFor(`exception:${selected.id}`, payload);
    run(`exception:${selected.id}`, () => client.recordParcelException(selected.id, { ...exception, expected_version: selected.version }, { idempotencyKey: intent.idempotencyKey }), result => `Đã ghi nhận ngoại lệ: ${STATUS_META[result.status]?.[0] || result.status}.`).then(result => {
      if (result) { clearIntent(`exception:${selected.id}`); setException({ status: 'RETURNED', reason: '' }); }
    });
  };

  const openCase = event => {
    event.preventDefault();
    if (!selected || caseReason.trim().length < 3) {
      setFormError('Nhập lý do mở hồ sơ xử lý ít nhất 3 ký tự để lưu rõ bối cảnh.');
      return;
    }
    const payload = { parcel_id: selected.id, reason: caseReason.trim() };
    const intent = intentFor(`case:${selected.id}`, payload);
    run(`case:${selected.id}`, () => client.openParcelCase(selected.id, caseReason.trim(), { idempotencyKey: intent.idempotencyKey }), () => 'Đã mở hồ sơ xử lý dùng chung cho bưu phẩm.').then(result => {
      if (result) { clearIntent(`case:${selected.id}`); setCaseReason(''); }
    });
  };

  const linkIncident = event => {
    event.preventDefault();
    if (!selected || !incidentForm.incident_id.trim()) {
      setFormError('Nhập mã sự cố an ninh trong cùng tòa nhà trước khi liên kết.');
      return;
    }
    const payload = { parcel_id: selected.id, incident_id: incidentForm.incident_id.trim(), reason: incidentForm.reason.trim() };
    const intent = intentFor(`incident:${selected.id}`, payload);
    run(`incident:${selected.id}`, () => client.linkParcelIncident(selected.id, { ...incidentForm, incident_id: incidentForm.incident_id.trim(), reason: incidentForm.reason.trim() }, { idempotencyKey: intent.idempotencyKey }), () => 'Đã liên kết sự cố an ninh vào hồ sơ bưu phẩm.').then(result => {
      if (result) { clearIntent(`incident:${selected.id}`); setIncidentForm({ incident_id: '', reason: '' }); }
    });
  };

  const viewEvidence = async item => {
    if (!selected) return;
    setBusy(`evidence-view:${item.id}`);
    setFormError('');
    try {
      const result = await client.downloadParcelEvidence(selected.id, item.id);
      const objectUrl = URL.createObjectURL(result.blob);
      setEvidencePreview({ id: item.id, name: item.original_name, url: objectUrl, contentType: result.contentType });
    } catch (error) {
      if (error?.name !== 'AbortError') setFormError(`${errorCopy(error)}${error?.correlationId ? ` Mã đối chiếu: ${error.correlationId}` : ''}`);
    } finally {
      setBusy('');
    }
  };

  const closeEvidencePreview = () => {
    setEvidencePreview(null);
  };

  const uploadEvidence = event => {
    event.preventDefault();
    if (!selected || !evidenceFile) {
      setFormError('Chọn một ảnh PNG/JPEG làm bằng chứng trước khi tải lên.');
      return;
    }
    const payload = { parcel_id: selected.id, name: evidenceFile.name, size: evidenceFile.size, lastModified: evidenceFile.lastModified };
    const intent = intentFor(`evidence:${selected.id}`, payload);
    run(`evidence:${selected.id}`, () => client.uploadParcelEvidence(selected.id, evidenceFile, {
      idempotencyKey: intent.idempotencyKey, fileName: evidenceFile.name, contentType: evidenceFile.type,
    }), () => 'Đã lưu ảnh bằng chứng và ghi nhận vào lịch sử xử lý.').then(result => {
      if (result) { clearIntent(`evidence:${selected.id}`); setEvidenceFile(null); event.target.reset(); }
    });
  };

  const copyScopeId = async value => {
    if (!value || !navigator.clipboard?.writeText) return;
    try { await navigator.clipboard.writeText(value); onToast?.('Đã sao chép mã căn hộ.'); } catch { }
  };

  return <div className="desktop-page parcel-page">
    <div className="page-heading">
      <div><p className="eyebrow">{copyText("Vận hành bưu phẩm")}</p><h1>{copyText("Tiếp nhận và bàn giao bưu phẩm")}</h1></div>
      <div className="page-heading-actions"><span className="subtle-badge"><MapPin size={13} aria-hidden="true" /> {phrase("{0} bưu phẩm trong phạm vi", counts.total)}</span><button type="button" className="button-secondary" onClick={refresh} disabled={state.loading || Boolean(busy)}><RefreshCw size={16} aria-hidden="true" />{copyText("Tải lại")}</button><button type="button" className="button-primary" onClick={openIntake} disabled={Boolean(busy)}><Package size={16} aria-hidden="true" />{copyText("Tiếp nhận bưu phẩm")}</button></div>
    </div>

    {focusError && <div className="parcel-error-summary" role="alert"><AlertCircle size={18} aria-hidden="true" /><div><strong>{copyText("Không mở được bưu phẩm được chọn")}</strong><p>{focusError}</p></div><button type="button" className="button-secondary" onClick={() => { setFocusId(''); setFocusError(''); }}>{copyText("Xem tất cả bưu phẩm")}</button></div>}
    {focusId && selected?.id === focusId && !focusError && <div className="surface" style={{ padding: '10px 16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }} role="status"><span>{phrase('Đang mở trực tiếp bưu phẩm {0} ({1})', selected.parcel_code, selected.recipient_name_snapshot)}</span><button type="button" className="button-secondary" onClick={() => setFocusId('')}>{copyText('Xem tất cả bưu phẩm')}</button></div>}
    {formError && <div ref={errorRef} className="parcel-error-summary" role="alert" tabIndex={-1}><AlertCircle size={18} aria-hidden="true" /><div><strong>{copyText("Chưa hoàn tất thao tác")}</strong><p>{formError}</p><small>{copyText("Kiểm tra lại thông tin đã nhập hoặc tải lại để cập nhật trạng thái mới nhất.")}</small></div></div>}

    <section className="parcel-kpi-grid" aria-label={copyText("Tổng quan bưu phẩm")}>
      <article className="parcel-kpi parcel-kpi-total"><span><Archive size={18} aria-hidden="true" />{copyText("Tổng bản ghi")}</span><strong>{counts.total}</strong><small>{copyText("Trong phạm vi phụ trách")}</small></article>
      <article className="parcel-kpi parcel-kpi-received"><span><Package size={18} aria-hidden="true" />{copyText("Mới tiếp nhận")}</span><strong>{counts.received}</strong><small>{copyText("Chờ chuẩn bị tại quầy")}</small></article>
      <article className="parcel-kpi parcel-kpi-ready"><span><Clock3 size={18} aria-hidden="true" />{copyText("Chờ người nhận")}</span><strong>{counts.ready}</strong><small>{copyText("Cần mã PIN hợp lệ để bàn giao")}</small></article>
      <article className="parcel-kpi parcel-kpi-exception"><span><ShieldAlert size={18} aria-hidden="true" />{copyText("Ngoại lệ")}</span><strong>{counts.exceptions}</strong><small>{copyText("Trả lại, thất lạc hoặc hư hỏng")}</small></article>
    </section>

    {intakeOpen && <section ref={intakeRef} className="surface parcel-intake" aria-labelledby="parcel-intake-title">
      <div className="parcel-card-heading"><div><p className="eyebrow">{copyText("Bước 1 · Ghi nhận")}</p><h2 id="parcel-intake-title">{copyText("Tiếp nhận bưu phẩm mới")}</h2><p>{copyText("Thông tin người nhận được lưu cố định tại thời điểm tiếp nhận bưu phẩm.")}</p></div><button type="button" className="icon-button" aria-label={copyText("Đóng form tiếp nhận")} onClick={() => setIntakeOpen(false)} disabled={busy === 'create'}><XCircle size={19} aria-hidden="true" /></button></div>
      <form className="parcel-form" onSubmit={createParcel} noValidate>
        {(account.roles || []).some(role => ['cskh', 'security'].includes(role)) && <ParcelLabelPanel
          client={client} buildingId={intake.building_id.trim().toLowerCase()} disabled={Boolean(busy)}
          onBuildingChange={id => changeIntakeField('building_id', id)} onFileChange={changeLabelImage} onApply={applyLabel} />}
        <fieldset><legend>{copyText("Địa điểm và người nhận")}</legend><div className="parcel-form-grid">
          <label htmlFor="parcel-intake-building">{copyText("Mã tòa nhà ")}<span aria-hidden="true">*</span><input id="parcel-intake-building" name="building_id" value={intake.building_id} onChange={updateIntake} autoComplete="off" required aria-describedby="parcel-scope-help" /><small id="parcel-scope-help">{copyText("Nhập mã tòa nhà thuộc khu đô thị đang làm việc.")}</small></label>
          <label htmlFor="parcel-intake-unit">{copyText("Mã căn hộ ")}<span aria-hidden="true">*</span><input id="parcel-intake-unit" name="unit_id" value={intake.unit_id} onChange={updateIntake} autoComplete="off" required /><small>{copyText("Mã căn hộ phải thuộc tòa nhà đã chọn.")}</small></label>
          <label htmlFor="parcel-intake-person">{copyText("Mã hồ sơ cư dân ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-intake-person" name="recipient_person_id" value={intake.recipient_person_id} onChange={updateIntake} autoComplete="off" /><small>{copyText("Có thể để trống nếu chỉ ghi tên người nhận trên kiện hàng.")}</small></label>
        </div></fieldset>
        <fieldset><legend>{copyText("Thông tin kiện hàng")}</legend><div className="parcel-form-grid">
          <label htmlFor="parcel-intake-code">{copyText("Mã bưu phẩm ")}<span aria-hidden="true">*</span><input id="parcel-intake-code" name="parcel_code" value={intake.parcel_code} onChange={updateIntake} maxLength={80} required /></label>
          <label htmlFor="parcel-intake-carrier">{copyText("Mã vận đơn / hãng ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-intake-carrier" name="carrier_reference" value={intake.carrier_reference} onChange={updateIntake} maxLength={120} /></label>
          <label htmlFor="parcel-intake-storage">{copyText("Vị trí lưu ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-intake-storage" name="storage_location" value={intake.storage_location} onChange={updateIntake} maxLength={120} placeholder={copyText("Ví dụ: Tủ đồ A-01")} /></label>
          <label htmlFor="parcel-intake-received">{copyText("Thời điểm nhận ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-intake-received" name="received_at" type="datetime-local" value={intake.received_at} onChange={updateIntake} /></label>
        </div></fieldset>
        <fieldset><legend>{copyText("Thông tin người nhận và mã PIN")}</legend><div className="parcel-form-grid">
          <label htmlFor="parcel-intake-name">{copyText("Tên người nhận ")}<span aria-hidden="true">*</span><input id="parcel-intake-name" name="recipient_name_snapshot" value={intake.recipient_name_snapshot} onChange={updateIntake} maxLength={200} required /></label>
          <label htmlFor="parcel-intake-contact">{copyText("Số điện thoại người nhận ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-intake-contact" name="recipient_contact_snapshot" value={intake.recipient_contact_snapshot} onChange={updateIntake} maxLength={200} /></label>
          <label htmlFor="parcel-intake-pin">{copyText("PIN bàn giao ")}<span aria-hidden="true">*</span><input id="parcel-intake-pin" name="pin" type="password" inputMode="numeric" autoComplete="new-password" value={intake.pin} onChange={updateIntake} minLength={4} maxLength={64} required /><small>{copyText("Mã PIN chỉ dùng để đối chiếu khi bàn giao, được mã hóa bảo mật và không hiển thị lại sau khi lưu.")}</small></label>
        </div></fieldset>
        <div className="parcel-form-actions"><button type="button" className="button-secondary" onClick={() => setIntakeOpen(false)} disabled={busy === 'create'}>{copyText("Hủy")}</button><button type="submit" className="button-primary" disabled={Boolean(busy)}>{busy === 'create' ? <LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> : <CheckCircle2 size={16} aria-hidden="true" />}{busy === 'create' ? copyText("Đang lưu…") : copyText("Lưu bưu phẩm")}</button></div>
      </form>
    </section>}

    <div className="parcel-workspace">
      <section className="surface parcel-queue" aria-labelledby="parcel-queue-title" aria-busy={state.loading}>
        <div className="parcel-card-heading"><div><p className="eyebrow">{copyText("Hàng đợi tại quầy")}</p><h2 id="parcel-queue-title">{copyText("Bưu phẩm đang quản lý")}</h2><p>{copyText("Chọn một bưu phẩm để xem thông tin người nhận và thao tác tiếp theo.")}</p></div><span className="subtle-badge">{phrase("{0} đang hiển thị", filteredItems.length)}</span></div>
        <div className="parcel-toolbar"><label className="search-field" htmlFor="parcel-search"><Search size={16} aria-hidden="true" /><span className="sr-only">{copyText("Tìm bưu phẩm")}</span><input id="parcel-search" value={query} onChange={event => setQuery(event.target.value)} placeholder={copyText("Tìm mã, người nhận, vị trí…")} /></label><div className="parcel-filter-chips" role="group" aria-label={copyText("Lọc trạng thái")}>{STATUS_FILTERS.map(([value, label]) => <button key={value} type="button" className={statusFilter === value ? 'is-selected' : ''} aria-pressed={statusFilter === value} onClick={() => setStatusFilter(value)}>{copyText(label)}{value !== 'ALL' && <span>{value === 'EXCEPTIONS' ? counts.exceptions : state.items.filter(item => item.status === value).length}</span>}</button>)}</div></div>
        {state.loading && <div className="parcel-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText("Đang tải danh sách bưu phẩm…")}</div>}
        {state.error && !state.loading && <div className="parcel-request-error" role="alert"><AlertCircle size={20} aria-hidden="true" /><div><strong>{copyText("Không tải được hàng đợi")}</strong><p>{errorCopy(state.error)}{state.error.correlationId ? phrase(" Mã đối chiếu: {0}", state.error.correlationId) : ''}</p></div><button type="button" className="button-secondary" onClick={refresh}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></div>}
        {!state.loading && !state.error && filteredItems.length === 0 && <div className="parcel-empty"><Package size={34} aria-hidden="true" /><h3>{state.items.length ? copyText("Không có bản ghi khớp bộ lọc") : copyText("Chưa có bưu phẩm trong phạm vi")}</h3><p>{state.items.length ? copyText("Thử xóa từ khóa hoặc chọn trạng thái khác.") : copyText("Tiếp nhận bưu phẩm đầu tiên để bắt đầu hàng đợi.")}</p>{state.items.length ? <button type="button" className="button-secondary" onClick={() => { setQuery(''); setStatusFilter('ALL'); }}>{copyText("Xóa bộ lọc")}</button> : <button type="button" className="button-primary" onClick={openIntake}><Package size={16} aria-hidden="true" />{copyText("Tiếp nhận bưu phẩm")}</button>}</div>}
        {!state.loading && !state.error && filteredItems.length > 0 && <div className="parcel-list" role="list">{filteredItems.map(item => <button type="button" role="listitem" key={item.id} className={`parcel-row ${selectedId === item.id ? 'is-selected' : ''}`} aria-pressed={selectedId === item.id} onClick={() => setSelectedId(item.id)}><span className="parcel-row-main"><strong>{item.parcel_code}</strong><span>{item.recipient_name_snapshot}</span><small>{shortId(item.unit_id)} · {item.storage_location || copyText("Chưa có vị trí")}</small></span><span className="parcel-row-meta"><StatusBadge value={item.status} /><small>{formatTime(item.received_at)}</small></span><ChevronRight size={16} aria-hidden="true" /></button>)}</div>}
      </section>

      <aside className="surface parcel-detail" aria-labelledby="parcel-detail-title">
        {!selected && <div className="parcel-detail-empty"><Package size={34} aria-hidden="true" /><h2 id="parcel-detail-title">{copyText("Chọn một bưu phẩm")}</h2><p>{copyText("Thông tin bưu phẩm và các bước bàn giao sẽ hiển thị ở đây.")}</p></div>}
        {selected && <><div className="parcel-card-heading"><div><p className="eyebrow">{phrase("Chi tiết bưu phẩm · Lần cập nhật {0}", selected.version)}</p><h2 id="parcel-detail-title" ref={detailHeadingRef} tabIndex={-1}>{selected.parcel_code}</h2><p>{selected.recipient_name_snapshot} · {formatTime(selected.received_at)}</p></div><StatusBadge value={selected.status} /></div><dl className="parcel-detail-facts"><div><dt>{copyText("Người nhận")}</dt><dd>{selected.recipient_name_snapshot}</dd></div><div><dt>{copyText("Liên hệ người nhận")}</dt><dd>{selected.recipient_contact_snapshot || '—'}</dd></div><div><dt>{copyText("Mã căn hộ")}</dt><dd><code>{shortId(selected.unit_id)}</code><button type="button" className="parcel-copy" aria-label={copyText("Sao chép mã căn hộ")} onClick={() => copyScopeId(selected.unit_id)}><Copy size={13} aria-hidden="true" /></button></dd></div><div><dt>{copyText("Vị trí lưu")}</dt><dd>{selected.storage_location || '—'}</dd></div><div><dt>{copyText("Đã sẵn sàng lúc")}</dt><dd>{formatTime(selected.ready_for_pickup_at)}</dd></div><div><dt>{copyText("Bàn giao lúc")}</dt><dd>{formatTime(selected.handed_over_at)}</dd></div></dl><p className="parcel-snapshot-note"><CheckCircle2 size={16} aria-hidden="true" /><span>{copyText("Thông tin người nhận được giữ nguyên sau khi bàn giao. Số lần nhập sai PIN: ")}<strong>{selected.pin_attempt_count}</strong>{selected.pin_locked_until ? phrase(" · khóa tới {0}", formatTime(selected.pin_locked_until)) : ''}.</span></p>
          <div className="parcel-actions" aria-label={copyText("Thao tác bưu phẩm")}>
            {selected.status === 'RECEIVED' && <button type="button" className="button-primary" disabled={Boolean(busy)} onClick={markReady}><CheckCircle2 size={16} aria-hidden="true" />{copyText("Đánh dấu sẵn sàng")}</button>}
            {selected.status === 'READY_FOR_PICKUP' && <form className="parcel-handover-form" onSubmit={handover}><label htmlFor="parcel-handover-pin"><KeyRound size={15} aria-hidden="true" />{copyText("PIN người nhận")}<input id="parcel-handover-pin" type="password" inputMode="numeric" autoComplete="one-time-code" value={handoverPin} onChange={event => { setHandoverPin(event.target.value); clearIntent(`handover:${selected.id}`); }} placeholder={copyText("Nhập PIN tại quầy")} /></label><button type="submit" className="button-primary" disabled={Boolean(busy)}><UserRoundCheck size={16} aria-hidden="true" />{busy === `handover:${selected.id}` ? copyText("Đang xác minh…") : copyText("Xác nhận bàn giao")}</button></form>}
            {['RECEIVED', 'READY_FOR_PICKUP'].includes(selected.status) && <details className="parcel-exception"><summary><ShieldAlert size={15} aria-hidden="true" />{copyText("Ghi nhận ngoại lệ")}</summary><form onSubmit={recordException}><label htmlFor="parcel-exception-status">{copyText("Trạng thái ngoại lệ")}<select id="parcel-exception-status" value={exception.status} onChange={event => { setException(previous => ({ ...previous, status: event.target.value })); clearIntent(`exception:${selected.id}`); }}><option value="RETURNED">{copyText("Trả lại hãng")}</option><option value="LOST">{copyText("Thất lạc")}</option><option value="DAMAGED">{copyText("Hư hỏng")}</option></select></label><label htmlFor="parcel-exception-reason">{copyText("Lý do")}<textarea id="parcel-exception-reason" value={exception.reason} onChange={event => { setException(previous => ({ ...previous, reason: event.target.value })); clearIntent(`exception:${selected.id}`); }} minLength={3} maxLength={500} rows={3} placeholder={copyText("Mô tả ngắn gọn, có thể kiểm tra lại")} /></label><button type="submit" className="button-danger" disabled={Boolean(busy)}><ShieldAlert size={16} aria-hidden="true" />{copyText("Ghi nhận ngoại lệ")}</button></form></details>}
            {EXCEPTION_STATUSES.has(selected.status) && <p className="parcel-terminal"><XCircle size={16} aria-hidden="true" />{copyText("Hồ sơ đã kết thúc: ")}{selected.exception_reason || copyText("đã lưu lý do trong lịch sử xử lý")}{copyText(". Không thể mở lại từ màn hình này.")}</p>}
            {selected.status === 'HANDED_OVER' && <p className="parcel-terminal parcel-terminal-success"><CheckCircle2 size={16} aria-hidden="true" />{copyText("Đã bàn giao thành công. Không còn thao tác thay đổi trạng thái.")}</p>}
          </div>
          <section className="parcel-linked-workspace" aria-labelledby="parcel-linked-title">
            <div className="parcel-card-heading"><div><p className="eyebrow">{copyText("Bước 3 · Theo dõi")}</p><h3 id="parcel-linked-title">{copyText("Hồ sơ xử lý, sự cố và ảnh bằng chứng")}</h3><p>{copyText("Gắn liền với lịch sử vận hành tòa nhà; ảnh bằng chứng chỉ hiển thị cho người có quyền.")}</p></div>{context.loading && <span className="subtle-badge"><LoaderCircle className="request-spinner" size={14} aria-hidden="true" />{copyText("Đang tải")}</span>}</div>
            {context.error && <div className="parcel-context-error" role="alert"><AlertCircle size={16} aria-hidden="true" /><span>{errorCopy(context.error)}{context.error.correlationId ? phrase(" Mã đối chiếu: {0}", context.error.correlationId) : ''}</span></div>}
            <div className="parcel-linked-grid">
              <article className="parcel-linked-card">
                <div className="parcel-linked-card-title"><Archive size={16} aria-hidden="true" /><strong>{copyText("Hồ sơ xử lý dùng chung")}</strong>{context.caseRecord && <span className="subtle-badge">{codeLabel(context.caseRecord.status)}</span>}</div>
                {context.caseRecord ? <><p>{context.caseRecord.reason}</p><small>{copyText("Mã hồ sơ ")}<code>{shortId(context.caseRecord.id)}</code>{copyText(" · cập nhật lần ")}{context.caseRecord.version}</small></> : CASE_SOURCE_STATUSES.has(selected.status) ? <form className="parcel-linked-form" onSubmit={openCase}><label htmlFor="parcel-case-reason">{copyText("Lý do mở hồ sơ xử lý")}<input id="parcel-case-reason" value={caseReason} onChange={event => { setCaseReason(event.target.value); clearIntent(`case:${selected.id}`); }} minLength={3} maxLength={500} placeholder={copyText("Ví dụ: kiện hàng thất lạc tại tủ đồ")} /></label><button type="submit" className="button-secondary" disabled={Boolean(busy)}>{busy === `case:${selected.id}` ? copyText("Đang mở…") : copyText("Mở hồ sơ xử lý")}</button></form> : <p className="parcel-muted-copy">{copyText("Hồ sơ xử lý chỉ mở sau khi bàn giao hoặc khi có sự cố phát sinh.")}</p>}
              </article>
              <article className="parcel-linked-card">
                <div className="parcel-linked-card-title"><ShieldAlert size={16} aria-hidden="true" /><strong>{copyText("Sự cố an ninh")}</strong>{context.incident && <span className="subtle-badge">{codeLabel(context.incident.severity)}</span>}</div>
                {context.incident ? <><p>{context.incident.title}</p><small>{context.incident.code} · {codeLabel(context.incident.status)} · <code>{shortId(context.incident.id)}</code></small></> : (account.roles || []).some(role => ['director', 'security'].includes(role)) ? <details className="parcel-link-details"><summary>{copyText("Liên kết sự cố an ninh có sẵn")}</summary><form className="parcel-linked-form" onSubmit={linkIncident}><label htmlFor="parcel-incident-id">{copyText("Mã sự cố an ninh")}<input id="parcel-incident-id" value={incidentForm.incident_id} onChange={event => { setIncidentForm(previous => ({ ...previous, incident_id: event.target.value })); clearIntent(`incident:${selected.id}`); }} placeholder={copyText("Nhập mã sự cố do hệ thống cấp")} /></label><label htmlFor="parcel-incident-reason">{copyText("Lý do ")}<small>{copyText("(tùy chọn)")}</small><input id="parcel-incident-reason" value={incidentForm.reason} onChange={event => { setIncidentForm(previous => ({ ...previous, reason: event.target.value })); clearIntent(`incident:${selected.id}`); }} placeholder={copyText("Bổ sung bối cảnh")} /></label><button type="submit" className="button-secondary" disabled={Boolean(busy)}>{busy === `incident:${selected.id}` ? copyText("Đang liên kết…") : copyText("Liên kết sự cố")}</button></form></details> : <p className="parcel-muted-copy">{copyText("Liên kết sự cố an ninh do bộ phận An ninh hoặc Giám đốc thực hiện.")}</p>}
              </article>
            </div>
            <div className="parcel-evidence-panel">
              <div className="parcel-linked-card-title"><CheckCircle2 size={16} aria-hidden="true" /><strong>{copyText("Ảnh bằng chứng bàn giao")}</strong><span className="subtle-badge">{phrase("{0} tệp", context.evidence.length)}</span></div>
              {context.evidence.length > 0 && <ul className="parcel-evidence-list">{context.evidence.map(item => <li key={item.id}><span><strong>{item.original_name}</strong><small>{item.mime_type} · {Math.max(1, Math.round(item.size_bytes / 1024))} KB · SHA-256 {shortId(item.sha256)}</small></span><span className="parcel-evidence-meta"><time dateTime={item.created_at}>{formatTime(item.created_at)}</time><button type="button" className="button-text parcel-evidence-view" onClick={() => viewEvidence(item)} disabled={Boolean(busy)} aria-label={phrase("Xem bằng chứng {0}", item.original_name)}>{busy === `evidence-view:${item.id}` ? <LoaderCircle className="request-spinner" size={14} aria-hidden="true" /> : <Eye size={14} aria-hidden="true" />}{copyText("Xem")}</button></span></li>)}</ul>}
              {evidencePreview && <div className="parcel-evidence-preview" aria-label={phrase("Xem trước {0}", evidencePreview.name)}><div className="parcel-evidence-preview-heading"><strong>{evidencePreview.name}</strong><button type="button" className="button-text" onClick={closeEvidencePreview}>{copyText("Đóng xem")}</button></div><img src={evidencePreview.url} alt={phrase("Xem trước {0}", evidencePreview.name)} /></div>}
              {context.evidence.length === 0 && !context.loading && <p className="parcel-muted-copy">{copyText("Chưa có ảnh bằng chứng được lưu.")}</p>}
              <form className="parcel-evidence-upload" onSubmit={uploadEvidence}><div className="field-upload-controls"><label htmlFor="parcel-evidence-file">{copyText("Tải ảnh PNG/JPEG ")}<input id="parcel-evidence-file" type="file" accept="image/png,image/jpeg" onChange={event => setEvidenceFile(event.target.files?.[0] || null)} /></label><CameraCaptureButton accept="image/png,image/jpeg" disabled={Boolean(busy)} onCapture={file => setEvidenceFile(file)} /></div>{evidenceFile && <p className="field-selected-file" role="status">{phrase("Đã chọn ảnh: {0}", evidenceFile.name)}</p>}<small>{copyText("Chỉ người có quyền mới xem được, tối đa 10 MB; hệ thống tự động kiểm tra định dạng và tính toàn vẹn tệp.")}</small><button type="submit" className="button-secondary" disabled={Boolean(busy) || !evidenceFile}>{busy === `evidence:${selected.id}` ? copyText("Đang tải lên…") : copyText("Thêm bằng chứng")}</button></form>
            </div>
            <div className="parcel-timeline" aria-label={copyText("Lịch sử xử lý bưu phẩm")}><div className="parcel-linked-card-title"><Clock3 size={16} aria-hidden="true" /><strong>{copyText("Lịch sử xử lý")}</strong><span className="subtle-badge">{phrase("{0} sự kiện", context.timeline.length)}</span></div>{context.timeline.length === 0 && !context.loading && <p className="parcel-muted-copy">{copyText("Chưa có sự kiện liên kết.")}</p>}{context.timeline.length > 0 && <ol>{context.timeline.map(item => <li key={item.id}><div><strong>{codeLabel(item.event_type)}</strong><small>{codeLabel(item.action)} · {item.resource_type}{copyText(" · mã đối chiếu ")}<code>{shortId(item.correlation_id)}</code></small></div><time dateTime={item.created_at}>{formatTime(item.created_at)}</time></li>)}</ol>}</div>
          </section>
        </>}
      </aside>
    </div>
    <div className="sr-only" aria-live="polite">{busy ? copyText("Đang gửi thao tác bưu phẩm.") : ''}</div>
  </div>;
}
