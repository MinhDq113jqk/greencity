import React, { useCallback, useState } from 'react';
import { message as copyText } from '../preferences/messages.js';
import { Action, Field, State, usePortalCommand, usePortalData } from './PortalPanels';
import { RequestPhoto } from './RequestPhoto';

export function IncidentPhotos({ client, incident }) {
  return incident.evidence?.filter(item => item.attachment_id && item.evidence_type === 'IMAGE').map(item =>
    <FieldPhoto key={item.id} client={client} parentId={incident.id} item={item} incident />);
}

function FieldPhoto({ client, parentId, item, incident = false }) {
  const load = useCallback(signal => incident
    ? client.downloadIncidentPhoto(parentId, item.id, { signal })
    : client.downloadViolationPhoto(parentId, item.id, { signal }), [client, parentId, item.id, incident]);
  return <div>
    {incident && <p>{item.description}</p>}
    <RequestPhoto load={load} label={incident ? 'Xem ảnh sự cố' : 'Xem ảnh biên bản'}
      description={incident ? 'Bằng chứng sự cố' : 'Bằng chứng vi phạm'} />
  </div>;
}

export function VerifyViolation({ client, row, command }) {
  const [open, setOpen] = useState(false);
  const [subject, setSubject] = useState(row.data.subject_account_id || '');
  const [reason, setReason] = useState('');
  const [reference, setReference] = useState(row.data.evidence_reference || '');
  const base = `/operations/records/${row.id}`;
  const people = usePortalData(client, `${base}/subjects`, {}, open);
  const submit = async event => {
    event.preventDefault();
    const result = await command.run(`${base}/actions`, {
      action: 'VERIFY', expected_version: row.version, reason: reason.trim(),
      data: { subject_account_id: subject, ...(reference.trim() ? { evidence_reference: reference.trim() } : {}) },
    });
    if (result) setOpen(false);
  };
  return <div className="portal-inline-action">
    <button className="button-secondary" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>
      {copyText(row.data.verification ? 'Xác minh lại biên bản' : 'Xác minh biên bản')}
    </button>
    {open && <form className="portal-action-form" onSubmit={submit}>
      <State state={people} />
      {people.data?.items.length === 0 && <p role="status">{copyText('Căn hộ chưa có tài khoản cư dân phù hợp.')}</p>}
      <Field label={copyText('Cư dân liên quan')}><select required value={subject} onChange={e => setSubject(e.target.value)}>
        <option value="">{copyText('Chọn cư dân trong căn hộ')}</option>
        {people.data?.items.map(person => <option key={person.id} value={person.id}>{person.label}</option>)}
      </select></Field>
      <Field label={copyText('Mã tham chiếu bằng chứng (nếu có)')} value={reference} onChange={e => setReference(e.target.value)} />
      <Field label={copyText('Kết quả xác minh')} required minLength={3} maxLength={4000} value={reason} onChange={e => setReason(e.target.value)} />
      <button className="resident-primary" disabled={command.busy || reason.trim().length < 3 || !people.data?.items.some(person => person.id === subject)}>
        {copyText('Lưu kết quả xác minh')}
      </button>
    </form>}
  </div>;
}

export function ViolationPhotos({ client, row, manage = false }) {
  const [open, setOpen] = useState(false);
  const path = `/operations/records/${row.id}/evidence`;
  const photos = usePortalData(client, path, {}, open);
  const command = usePortalCommand(client, photos.refresh);
  const publishable = !['DRAFT', 'REJECTED', 'CANCELLED'].includes(row.status) &&
    row.data.subject_account_id && (!row.data.requires_verification || row.data.verification);
  return <section>
    <button type="button" className="button-secondary" aria-expanded={open} onClick={() => setOpen(!open)}>
      {copyText(open ? 'Ẩn ảnh biên bản' : 'Ảnh biên bản')}
    </button>
    {open && <><State state={photos} /><State state={command} />
      {photos.data?.items.length === 0 && <p role="status">{copyText('Chưa có ảnh để xem.')}</p>}
      {photos.data?.items.map(photo => {
        const actionsPath = `${path}/${photo.id}/actions`;
        return <div className="portal-detail" key={photo.id}>
          <FieldPhoto client={client} parentId={row.id} item={photo} />
          {manage && typeof photo.published_to_resident === 'boolean' && <>
            <p>{copyText(photo.published_to_resident ? 'Đã công bố cho cư dân' : 'Ảnh nội bộ')}</p>
            {photo.published_to_resident
              ? <Action row={photo} action="UNPUBLISH" label={copyText('Ngừng công bố')} path={actionsPath} command={command} />
              : publishable && <Action row={photo} action="PUBLISH" label={copyText('Công bố cho cư dân')} path={actionsPath} command={command} />}
            <Action row={photo} action="REVOKE" label={copyText('Thu hồi ảnh vĩnh viễn')} path={actionsPath} command={command} />
          </>}
        </div>;
      })}
    </>}
  </section>;
}
