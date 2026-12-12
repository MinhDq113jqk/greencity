import { message as copyText, phrase } from "../../preferences/messages.js";
import React, { useEffect, useRef, useState } from 'react';
import { AlertCircle, Image as ImageIcon, LoaderCircle, RefreshCw } from 'lucide-react';

const EMPTY_OPTIONS = { buildings: [], categories: [], units: [] };
const PRIORITIES = [
  ['LOW', 'Thấp'], ['MEDIUM', 'Trung bình'], ['HIGH', 'Cao'], ['URGENT', 'Khẩn cấp'],
];

const formatBytes = bytes => {
  const size = Number(bytes || 0);
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${Math.max(1, Math.round(size / 1024))} KB`;
  return `${(size / (1024 * 1024)).toFixed(1)} MB`;
};

const makeIdempotencyKey = () => globalThis.crypto?.randomUUID?.()
  || `service-request-${Date.now()}-${Math.random().toString(16).slice(2)}`;

const errorView = error => {
  if (error?.code === 'ERR-SCOPE-NOTFOUND') return {
    title: 'Không thể dùng phạm vi đã chọn',
    message: 'Tòa nhà hoặc dữ liệu liên quan không còn thuộc phạm vi phiên hiện tại. Hãy đóng biểu mẫu và mở lại để tải phạm vi mới.',
  };
  if (error?.code === 'ERR-NETWORK') return {
    title: 'Mất kết nối tới máy chủ',
    message: 'Yêu cầu chưa được gửi. Kiểm tra mạng rồi thử lại; lần thử lại giữ nguyên mã chống tạo trùng.',
  };
  return { title: 'Chưa thể tạo yêu cầu', message: error?.message || 'Máy chủ chưa thể xử lý yêu cầu này.' };
};

export function CreateServiceRequestForm({ client, onCreated, onClose, initialValues = null }) {
  const sourceChatId = initialValues?.sourceChatId || '';
  const sourceChatImages = Array.isArray(initialValues?.sourceChatImages) ? initialValues.sourceChatImages : [];
  const [buildingId, setBuildingId] = useState(initialValues?.buildingId || '');
  const [categoryId, setCategoryId] = useState(initialValues?.categoryId || '');
  const [unitId, setUnitId] = useState(initialValues?.unitId || '');
  const [title, setTitle] = useState(initialValues?.title || '');
  const [description, setDescription] = useState(initialValues?.description || '');
  const [priority, setPriority] = useState(initialValues?.priority || 'MEDIUM');
  const [selectedImageSequences, setSelectedImageSequences] = useState(() => sourceChatImages.map(item => item.sequence));
  const [options, setOptions] = useState(EMPTY_OPTIONS);
  const [optionsState, setOptionsState] = useState({ loading: true, error: null, retry: 0 });
  const [fieldErrors, setFieldErrors] = useState({});
  const [submitError, setSubmitError] = useState(null);
  const [submitting, setSubmitting] = useState(false);
  const errorSummaryRef = useRef(null);
  const intentRef = useRef(null);
  const createdRef = useRef(null);
  const linkIntentRef = useRef(null);
  const submittingRef = useRef(false);
  const submitControllerRef = useRef(null);
  const mountedRef = useRef(false);
  const sameSourceScope = Boolean(
    sourceChatId
    && buildingId
    && unitId
    && buildingId === (initialValues?.buildingId || '')
    && unitId === (initialValues?.unitId || ''),
  );

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
      submitControllerRef.current?.abort();
    };
  }, []);

  useEffect(() => {
    const controller = new AbortController();
    setOptionsState(previous => ({ ...previous, loading: true, error: null }));
    client.getServiceRequestFormOptions({ buildingId: buildingId || undefined, signal: controller.signal })
      .then(result => {
        setOptions(result);
        setOptionsState(previous => ({ ...previous, loading: false, error: null }));
      })
      .catch(error => {
        if (error?.name !== 'AbortError') {
          setOptions(EMPTY_OPTIONS);
          setOptionsState(previous => ({ ...previous, loading: false, error }));
        }
      });
    return () => controller.abort();
  }, [buildingId, client, optionsState.retry]);

  useEffect(() => {
    if (Object.keys(fieldErrors).length || submitError) errorSummaryRef.current?.focus();
  }, [fieldErrors, submitError]);

  const selectBuilding = event => {
    setBuildingId(event.target.value);
    setCategoryId('');
    setUnitId('');
    setFieldErrors(previous => ({ ...previous, buildingId: undefined, categoryId: undefined, unitId: undefined }));
    setSubmitError(null);
  };
  const validate = () => {
    const errors = {};
    if (!buildingId) errors.buildingId = 'Chọn tòa nhà trong phạm vi được cấp.';
    if (!categoryId) errors.categoryId = 'Chọn loại yêu cầu.';
    if (title.trim().length < 3) errors.title = 'Tiêu đề cần ít nhất 3 ký tự.';
    if (description.trim().length < 3) errors.description = 'Mô tả cần ít nhất 3 ký tự.';
    return errors;
  };
  const submit = async event => {
    event?.preventDefault();
    if (submittingRef.current) return;
    const errors = validate();
    setFieldErrors(errors);
    setSubmitError(null);
    if (Object.keys(errors).length) return;
    const values = {
      category_id: categoryId,
      building_id: buildingId,
      unit_id: unitId || null,
      title: title.trim(),
      description: description.trim(),
      priority,
    };
    const fingerprint = JSON.stringify(values);
    if (!intentRef.current || intentRef.current.fingerprint !== fingerprint) {
      intentRef.current = { fingerprint, idempotencyKey: makeIdempotencyKey() };
    }
    const controller = new AbortController();
    submittingRef.current = true;
    submitControllerRef.current = controller;
    setSubmitting(true);
    try {
      let created = createdRef.current;
      if (!created) {
        created = await client.createServiceRequest(values, {
          idempotencyKey: intentRef.current.idempotencyKey,
          signal: controller.signal,
        });
        createdRef.current = created;
      }
      let linkedFromChat = null;
      if (sameSourceScope && typeof client.linkSupportChatServiceRequest === 'function') {
        const chosenSequences = sourceChatImages.length > 0 ? selectedImageSequences : [];
        const linkFingerprint = JSON.stringify({
          sourceChatId,
          serviceRequestId: created.id,
          chosenSequences,
        });
        if (!linkIntentRef.current || linkIntentRef.current.fingerprint !== linkFingerprint) {
          linkIntentRef.current = { fingerprint: linkFingerprint, idempotencyKey: makeIdempotencyKey() };
        }
        linkedFromChat = await client.linkSupportChatServiceRequest(
          sourceChatId,
          { serviceRequestId: created.id, imageSequences: chosenSequences },
          { idempotencyKey: linkIntentRef.current.idempotencyKey, signal: controller.signal },
        );
      }
      intentRef.current = null;
      createdRef.current = null;
      linkIntentRef.current = null;
      onCreated(linkedFromChat ? { ...created, linkedFromChat } : created);
    } catch (error) {
      if (error?.name !== 'AbortError') setSubmitError(error);
    } finally {
      if (submitControllerRef.current === controller) {
        submitControllerRef.current = null;
        submittingRef.current = false;
      }
      if (mountedRef.current) setSubmitting(false);
    }
  };
  const errors = Object.entries(fieldErrors).filter(([, message]) => message);
  const shownError = submitError ? errorView(submitError) : null;
  const describe = name => fieldErrors[name] ? `${name}-error` : undefined;

  return <form className="dialog-body service-request-form" onSubmit={submit} noValidate>
    {(errors.length > 0 || shownError) && <div className="error-summary" tabIndex={-1} role="alert" ref={errorSummaryRef}>
      <h3>{copyText(shownError?.title) || copyText("Kiểm tra lại biểu mẫu")}</h3>
      {shownError ? <><p>{copyText(shownError.message)}</p>{submitError?.correlationId && <small>{phrase("Mã đối chiếu: {0}", submitError.correlationId)}</small>}</> : <ul>{errors.map(([name, message]) => <li key={name}><a href={`#service-request-${name}`}>{copyText(message)}</a></li>)}</ul>}
    </div>}

    {optionsState.loading && <div className="request-state request-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" /><span>{copyText("Đang tải lựa chọn theo phạm vi…")}</span></div>}
    {optionsState.error && <div className="request-state request-error" role="alert"><AlertCircle size={22} aria-hidden="true" /><div><strong>{copyText(errorView(optionsState.error).title)}</strong><p>{copyText(errorView(optionsState.error).message)}</p>{optionsState.error.correlationId && <small>{phrase("Mã đối chiếu: {0}", optionsState.error.correlationId)}</small>}</div><button className="button-secondary" type="button" onClick={() => setOptionsState(previous => ({ ...previous, retry: previous.retry + 1 }))}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></div>}

    {!optionsState.loading && !optionsState.error && <>
      {options.buildings.length === 0 ? <div className="empty-state compact-empty"><h3>{copyText("Không có tòa nhà trong phạm vi tạo yêu cầu")}</h3><p>{copyText("Tài khoản của bạn chưa được phân công phụ trách tòa nhà nào. Liên hệ quản trị viên để được cấp quyền.")}</p></div> : <>
        <p className="context-note">{copyText("Các trường có dấu ")}<span aria-hidden="true">*</span>{copyText(" là bắt buộc.")}</p>
        <div className="form-grid">
          <div className="form-field"><label className="field-label" htmlFor="service-request-building">{copyText("Tòa nhà ")}<span aria-hidden="true">*</span></label><select id="service-request-building" value={buildingId} onChange={selectBuilding} aria-invalid={Boolean(fieldErrors.buildingId)} aria-describedby={describe('buildingId')} disabled={submitting}><option value="">{copyText("Chọn tòa nhà")}</option>{options.buildings.map(building => <option key={building.id} value={building.id}>{building.code} · {building.name}</option>)}</select>{fieldErrors.buildingId && <p className="field-error" id="buildingId-error">{copyText(fieldErrors.buildingId)}</p>}</div>
          <div className="form-field"><label className="field-label" htmlFor="service-request-category">{copyText("Loại yêu cầu ")}<span aria-hidden="true">*</span></label><select id="service-request-category" value={categoryId} onChange={event => { setCategoryId(event.target.value); setFieldErrors(previous => ({ ...previous, categoryId: undefined })); }} aria-invalid={Boolean(fieldErrors.categoryId)} aria-describedby={describe('categoryId')} disabled={submitting || !buildingId}><option value="">{buildingId ? copyText("Chọn loại yêu cầu") : copyText("Chọn tòa nhà trước")}</option>{options.categories.map(category => <option key={category.id} value={category.id}>{category.name}</option>)}</select>{fieldErrors.categoryId && <p className="field-error" id="categoryId-error">{copyText(fieldErrors.categoryId)}</p>}</div>
          <div className="form-field"><label className="field-label" htmlFor="service-request-unit">{copyText("Căn hộ ")}<span className="optional-label">{copyText("(không bắt buộc)")}</span></label><select id="service-request-unit" value={unitId} onChange={event => setUnitId(event.target.value)} disabled={submitting || !buildingId}><option value="">{copyText("Khu vực chung")}</option>{options.units.map(unit => <option key={unit.id} value={unit.id}>{unit.unit_number}</option>)}</select></div>
          <div className="form-field"><label className="field-label" htmlFor="service-request-priority">{copyText("Ưu tiên")}</label><select id="service-request-priority" value={priority} onChange={event => setPriority(event.target.value)} disabled={submitting}>{PRIORITIES.map(([value, label]) => <option key={value} value={value}>{copyText(label)}</option>)}</select></div>
        </div>
        <div className="form-field"><label className="field-label" htmlFor="service-request-title">{copyText("Tiêu đề ")}<span aria-hidden="true">*</span></label><input id="service-request-title" value={title} onChange={event => { setTitle(event.target.value); setFieldErrors(previous => ({ ...previous, title: undefined })); }} aria-invalid={Boolean(fieldErrors.title)} aria-describedby={describe('title')} disabled={submitting} maxLength={200} />{fieldErrors.title && <p className="field-error" id="title-error">{copyText(fieldErrors.title)}</p>}</div>
        <div className="form-field"><label className="field-label" htmlFor="service-request-description">{copyText("Mô tả ")}<span aria-hidden="true">*</span></label><textarea id="service-request-description" value={description} onChange={event => { setDescription(event.target.value); setFieldErrors(previous => ({ ...previous, description: undefined })); }} aria-invalid={Boolean(fieldErrors.description)} aria-describedby={describe('description')} disabled={submitting} maxLength={4000} />{fieldErrors.description && <p className="field-error" id="description-error">{copyText(fieldErrors.description)}</p>}</div>
        {sameSourceScope && sourceChatImages.length > 0 && (
          <fieldset className="form-field support-chat-transfer-box" disabled={submitting}>
            <legend className="field-label">
              <ImageIcon size={15} aria-hidden="true" /> {copyText("Đính kèm ảnh từ cuộc trò chuyện")}
            </legend>
            <p className="context-note">{copyText("Các ảnh đã chọn sẽ tự động chuyển sang hồ sơ yêu cầu dịch vụ sau khi tạo.")}</p>
            <div className="support-chat-transfer-list">
              {sourceChatImages.map(image => {
                const checked = selectedImageSequences.includes(image.sequence);
                return (
                  <label key={image.sequence} className="support-chat-transfer-item">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={event => {
                        setSelectedImageSequences(previous => (
                          event.target.checked
                            ? [...previous, image.sequence]
                            : previous.filter(seq => seq !== image.sequence)
                        ));
                      }}
                    />
                    <span>
                      <strong>{image.originalName}</strong>
                      {image.sizeBytes ? ` (${formatBytes(image.sizeBytes)})` : ''}
                      {image.caption ? ` · ${image.caption}` : ''}
                    </span>
                  </label>
                );
              })}
            </div>
          </fieldset>
        )}
      </>}
    </>}

    <div className="dialog-actions service-request-actions"><button className="button-secondary" type="button" onClick={onClose} disabled={submitting}>{copyText("Hủy")}</button><button className="button-primary" type="submit" aria-busy={submitting} disabled={submitting || optionsState.loading || Boolean(optionsState.error) || options.buildings.length === 0}>{submitting ? <><LoaderCircle className="request-spinner" size={16} aria-hidden="true" />{copyText("Đang tạo…")}</> : copyText("Tạo yêu cầu")}</button></div>
  </form>;
}
