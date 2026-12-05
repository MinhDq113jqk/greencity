import React, { useCallback, useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';

const ISSUES = {
  UNREADABLE: 'Chưa đọc được ảnh. Hãy mở ảnh để kiểm tra hoặc tải ảnh thay thế.',
  TOO_DARK: 'Ảnh có thể quá tối. Hãy kiểm tra lại ánh sáng tại vùng cần chứng minh.',
  LOW_DETAIL: 'Ảnh có thể bị mờ hoặc thiếu chi tiết. Hãy đối chiếu trực tiếp với hiện trạng.',
  EXACT_DUPLICATE: 'Tệp trùng với một ảnh đã tải trước đó trong hồ sơ này.',
  POSSIBLE_DUPLICATE: 'Ảnh có thể giống một ảnh đã tải trước đó trong hồ sơ này.',
};

export function WorkOrderPhotoCheck({ client, orderId, version, photoId, evidence, disabled }) {
  const [enabled, setEnabled] = useState(false);
  const requestCheck = useCallback(signal => client.checkWorkOrderPhoto(orderId, photoId, version, { signal }),
    [client, orderId, photoId, version]);

  useEffect(() => {
    const controller = new AbortController();
    setEnabled(false);
    client.getWorkOrderPhotoCheckOptions(orderId, { signal: controller.signal }).then(options => {
      if (!controller.signal.aborted) setEnabled(options.enabled === true);
    }).catch(() => {
      if (!controller.signal.aborted) setEnabled(false);
    });
    return () => controller.abort();
  }, [client, orderId]);

  return enabled && <PhotoQualityCheck requestCheck={requestCheck} evidence={evidence} disabled={disabled} />;
}

export function PhotoQualityCheck({ requestCheck, evidence, disabled }) {
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const pending = useRef(null);

  useEffect(() => {
    setBusy(false);
    setResult(null);
    setError(null);
    return () => {
      pending.current?.abort();
      pending.current = null;
    };
  }, [requestCheck]);

  const check = async () => {
    if (pending.current) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setResult(null);
    setError(null);
    try {
      const assessment = await requestCheck(controller.signal);
      if (!controller.signal.aborted) setResult(assessment);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure);
    } finally {
      if (pending.current === controller) pending.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  };

  const previous = evidence.find(item => item.id === result?.compared_photo_id);
  return <div>
    <button className="button-secondary" type="button" disabled={disabled || busy} onClick={check}>
      {copyText(busy ? 'Đang kiểm tra ảnh…' : 'Kiểm tra chất lượng ảnh')}
    </button>
    {error && <p role="alert">{errorMessage(error)}</p>}
    {result && <div role="status">
      {result.issues.length > 0
        ? <ul>{result.issues.map(issue => <li key={issue}>{copyText(ISSUES[issue])}</li>)}</ul>
        : <p>{copyText('Chưa phát hiện dấu hiệu quá tối, thiếu chi tiết hoặc lặp trong phạm vi kiểm tra.')}</p>}
      {previous && <p>{phrase('Ảnh đối chiếu {0}', previous.original_name)}</p>}
      <p>{copyText('Đối chiếu ảnh với công việc thực tế trước khi gửi hoặc nghiệm thu.')}</p>
    </div>}
  </div>;
}
