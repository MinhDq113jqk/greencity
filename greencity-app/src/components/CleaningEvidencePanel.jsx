import React, { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { RequestPhoto } from './RequestPhoto';
import { CameraCaptureButton } from './CameraCaptureButton';
import { PhotoQualityCheck } from './WorkOrderPhotoCheck';

const MAX_IMAGE_BYTES = 10 * 1024 * 1024;
const shiftMethods = { list: 'listCleaningEvidence', upload: 'uploadCleaningEvidence',
  download: 'downloadCleaningEvidence', check: 'checkCleaningPhoto' };
const requestMethods = { list: 'listCleaningRequestEvidence', upload: 'uploadCleaningRequestEvidence',
  download: 'downloadCleaningRequestEvidence', check: 'checkCleaningRequestPhoto' };
const roundTime = new Intl.DateTimeFormat('vi-VN', { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' });

export function CleaningEvidencePanel({ task, client, disabled, setUploadBusy, routedRequest = false }) {
  const [opened, setOpened] = useState(false);

  return <details className="cleaning-evidence" onToggle={event => {
    if (event.currentTarget.open) setOpened(true);
  }}>
    <summary>{copyText('Ảnh bằng chứng')}</summary>
    {opened && <CleaningEvidenceContent key={`${task.id}:${task.status}:${task.round || ''}`} task={task} client={client}
      disabled={disabled} setUploadBusy={setUploadBusy} methods={routedRequest ? requestMethods : shiftMethods} />}
  </details>;
}

function CleaningEvidenceContent({ task, client, disabled, setUploadBusy, methods }) {
  const [state, setState] = useState({ loading: true });
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(null);
  const [draft, setDraft] = useState(null);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState('');
  const [notice, setNotice] = useState('');
  const fileInput = useRef(null);
  const pending = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    setState({ loading: true });
    setSelected(null);
    client[methods.list](task.id, { signal: controller.signal }).then(data => {
      if (!controller.signal.aborted) setState({ data });
    }).catch(error => {
      if (!controller.signal.aborted) setState({ error });
    });
    return () => controller.abort();
  }, [client, methods, task.id, attempt]);

  useEffect(() => () => pending.current?.abort(), []);

  const loadPhoto = useCallback(signal => client[methods.download](task.id, selected, { signal }),
    [client, methods, task.id, selected]);
  const checkPhoto = useCallback(signal => client[methods.check](task.id, selected, task.version, { signal }),
    [client, methods, task.id, selected, task.version]);

  const applySelectedFile = (file, inputElement = null) => {
    setDraft(null);
    setUploadError('');
    setNotice('');
    if (!file) return;
    if (!['image/jpeg', 'image/png'].includes(file.type) || !file.size || file.size > MAX_IMAGE_BYTES) {
      if (inputElement) inputElement.value = '';
      setUploadError(copyText('Chọn ảnh bằng chứng JPEG hoặc PNG hợp lệ, tối đa 10 MB.'));
      return;
    }
    const key = globalThis.crypto?.randomUUID?.() || `cleaning-evidence-${Date.now()}-${Math.random().toString(16).slice(2)}`;
    setDraft({ file, key });
  };

  const selectFile = event => applySelectedFile(event.target.files?.[0], event.target);

  const upload = async () => {
    if (disabled || pending.current || !draft || !state.data?.can_upload) return;
    const controller = new AbortController();
    const expectedVersion = draft.expectedVersion ?? task.version;
    pending.current = controller;
    setDraft({ ...draft, expectedVersion });
    setUploading(true);
    setUploadBusy(true);
    setUploadError('');
    setNotice('');
    try {
      const photo = await client[methods.upload](task.id, expectedVersion, draft.file, {
        idempotencyKey: draft.key, signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setState(previous => ({
        data: {
          ...previous.data,
          items: previous.data.items.some(item => item.id === photo.id) ? previous.data.items : [...previous.data.items, photo],
        },
      }));
      setSelected(photo.id);
      setDraft(null);
      if (fileInput.current) fileInput.current.value = '';
      setNotice(copyText('Đã lưu ảnh bằng chứng.'));
    } catch (error) {
      if (!controller.signal.aborted) {
        if (error?.code === 'ERR-CONFLICT' && expectedVersion !== task.version) {
          setDraft({ ...draft, expectedVersion: task.version });
        }
        setUploadError(errorMessage(error));
      }
    } finally {
      pending.current = null;
      setUploadBusy(false);
      if (!controller.signal.aborted) setUploading(false);
    }
  };

  if (state.loading) return <p role="status">{copyText('Đang tải ảnh…')}</p>;
  if (state.error) return <>
    <p role="alert">{errorMessage(state.error)}</p>
    <button className="button-secondary" type="button" onClick={() => setAttempt(value => value + 1)}>{copyText('Thử lại')}</button>
  </>;
  const { items, can_upload: canUpload, can_check: canCheck } = state.data;
  const selectedPhoto = items.find(item => item.id === selected);
  return <>
    {methods === requestMethods && <p>{copyText('Ảnh dùng nội bộ. Chăm sóc khách hàng chọn ảnh khi công bố kết quả.')}</p>}
    {canUpload && <div className="cleaning-evidence-upload field-upload-controls">
      <label>{copyText('Chọn ảnh bằng chứng (tùy chọn)')}
        <input ref={fileInput} type="file" accept="image/jpeg,image/png" disabled={disabled || uploading} onChange={selectFile} />
      </label>
      <CameraCaptureButton disabled={disabled || uploading} onCapture={file => applySelectedFile(file)} />
      <button className="button-secondary" type="button" disabled={disabled || uploading || !draft} onClick={upload}>
        {copyText(uploading ? 'Đang tải ảnh lên…' : 'Tải ảnh lên')}
      </button>
    </div>}
    {draft?.file && <p className="field-selected-file" role="status">{phrase('Đã chọn ảnh: {0}', draft.file.name)}</p>}
    {uploadError && <p role="alert">{uploadError}</p>}
    {notice && <p role="status">{notice}</p>}
    {!items.length && <p>{copyText('Chưa có ảnh bằng chứng.')}</p>}
    {items.length > 0 && <ul className="cleaning-evidence-list">
      {items.map(item => <li key={item.id}>
        <span>{item.original_name}</span>
        {item.current_round === false && <small>{phrase('Lượt trước, bắt đầu lúc {0}', roundTime.format(new Date(item.round_started_at)))}</small>}
        <button className="button-text" type="button" aria-expanded={selected === item.id}
          onClick={() => setSelected(selected === item.id ? null : item.id)}>
          {copyText(selected === item.id ? 'Ẩn ảnh' : 'Xem ảnh')}
        </button>
      </li>)}
    </ul>}
    {selectedPhoto && <div key={selected}>
      <RequestPhoto autoOpen load={loadPhoto} label="Thử tải lại ảnh"
        description={methods === requestMethods ? 'Ảnh xử lý phản ánh Vệ sinh' : 'Ảnh bằng chứng công việc Vệ sinh'} />
      {canCheck && selectedPhoto.current_round !== false && <PhotoQualityCheck requestCheck={checkPhoto} evidence={items} disabled={disabled} />}
    </div>}
  </>;
}
