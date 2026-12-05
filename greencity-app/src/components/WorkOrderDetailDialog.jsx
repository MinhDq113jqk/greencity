import React, { useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { Dialog } from './Dialog';
import './WorkOrderWorkspace.css';

const WorkOrderCard = React.lazy(() => import('./WorkOrderWorkspace').then(module => ({ default: module.WorkOrderCard })));

export function WorkOrderDetailDialog({ id, assignmentId, client, account, onClose, onChange, onOpened }) {
  const [record, setRecord] = useState(null);
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState('');
  const [attempt, setAttempt] = useState(0);
  const commandKeys = useRef(new Map());
  const accepting = useRef(false);
  const markedOpened = useRef(false);
  const load = async signal => {
    if (!assignmentId) return { order: await client.getWorkOrder(id, { signal }) };
    try {
      return { offer: await client.getTechnicalOffer(id, assignmentId, { signal }) };
    } catch (failure) {
      if (failure?.status !== 404) throw failure;
      return { order: await client.getWorkOrder(id, { signal }) };
    }
  };
  useEffect(() => {
    const controller = new AbortController();
    load(controller.signal).then(result => {
      if (!controller.signal.aborted) setRecord(result);
    }).catch(failure => {
      if (!controller.signal.aborted) setError(failure);
    });
    return () => controller.abort();
  }, [client, id, assignmentId, attempt]);
  useEffect(() => {
    if (!record || markedOpened.current) return;
    markedOpened.current = true;
    onOpened?.();
  }, [record, onOpened]);

  const reload = async () => {
    onChange?.();
    setRecord({ order: await client.getWorkOrder(id) });
  };
  const accept = async () => {
    if (accepting.current) return;
    accepting.current = true;
    setBusy('accept-offer');
    setError(null);
    const offer = record.offer;
    const key = commandKeys.current.get('accept-offer') || globalThis.crypto.randomUUID();
    commandKeys.current.set('accept-offer', key);
    try {
      await client.portalCommand(`/operations/my-work/${offer.id}/acknowledge`, {
        action: 'ACCEPT_TECHNICAL_WORK', expected_version: offer.version,
        reason: 'Xác nhận nhận phiếu kỹ thuật.',
      }, { idempotencyKey: key });
      setRecord(null);
      setNotice('Đã nhận việc. Phiếu đã có trong lịch cá nhân.');
      await reload();
    } catch (failure) {
      setError(failure);
      if (failure?.status === 404 || failure?.status === 409) {
        setRecord(null);
        setAttempt(value => value + 1);
      }
    } finally {
      accepting.current = false;
      setBusy('');
    }
  };
  const retryLoad = () => {
    setError(null);
    setAttempt(value => value + 1);
  };
  return <Dialog open wide busy={Boolean(busy)} title={copyText('Chi tiết phiếu kỹ thuật')} onClose={onClose}>
    <div className="dialog-body technical-inbox-detail">
      {error && <div role="alert">
        <p>{errorMessage(error)}</p>
        {!record && <button className="button-secondary" type="button" onClick={retryLoad}>{copyText('Thử tải lại')}</button>}
      </div>}
      {notice && <p role="status">{copyText(notice)}</p>}
      {!record && !error && <p role="status">{copyText('Đang tải phiếu kỹ thuật…')}</p>}
      {record?.offer && <section className="workflow-order-card">
        <span className="workflow-status workflow-status-waiting_acceptance">{copyText('Chờ nhận việc')}</span>
        <h3>{record.offer.code} · {record.offer.title}</h3>
        <p>{record.offer.description}</p>
        {record.offer.assignment_skill_requirement?.code && <p>{phrase('Chuyên môn bắt buộc: {0} ({1})',
          record.offer.assignment_skill_requirement.name, record.offer.assignment_skill_requirement.code)}</p>}
        <p>{phrase('Ca được giao kết thúc lúc {0}', new Intl.DateTimeFormat(messageLocale(), {
          dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
        }).format(new Date(record.offer.shift_ends_at)))}</p>
      </section>}
      {record?.order && <React.Suspense fallback={<p role="status">{copyText('Đang mở phiếu kỹ thuật…')}</p>}>
        <WorkOrderCard account={account} client={client} workOrder={record.order}
          busy={busy} setBusy={setBusy} setError={setError} setNotice={setNotice} commandKeys={commandKeys} reload={reload} />
      </React.Suspense>}
    </div>
    <div className="dialog-actions">
      <button type="button" className="button-secondary" onClick={onClose} disabled={Boolean(busy)}>{copyText('Đóng chi tiết')}</button>
      {record?.offer && <button type="button" className="button-primary" onClick={accept} disabled={Boolean(busy)}>
        {copyText(busy ? 'Đang nhận việc…' : 'Nhận việc')}
      </button>}
    </div>
  </Dialog>;
}
