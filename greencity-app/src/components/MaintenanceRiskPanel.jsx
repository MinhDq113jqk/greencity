import React, { useEffect, useState } from 'react';
import { message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { State } from './PortalPanels';
import { WorkOrderDetailDialog } from './WorkOrderDetailDialog';

function useRiskPage(client, buildingId, assetId) {
  const [page, setPage] = useState(1);
  const [attempt, setAttempt] = useState(0);
  const [state, setState] = useState({ loading: true });
  const key = `${buildingId}:${assetId || ''}:${page}:${attempt}`;
  useEffect(() => {
    const controller = new AbortController();
    client.getMaintenanceRisk({ buildingId, assetId, page, signal: controller.signal })
      .then(data => { if (!controller.signal.aborted) setState({ data, key, client }); })
      .catch(error => { if (!controller.signal.aborted) setState({ error, key, client }); });
    return () => controller.abort();
  }, [client, buildingId, assetId, page, key]);
  const hasSettled = state.client === client;
  const current = state.key === key && hasSettled ? state : { loading: true };
  return { ...current, hasSettled, setPage, refresh: () => setAttempt(value => value + 1) };
}

function RiskPagination({ state, label }) {
  const page = state.data.page;
  const pages = Math.max(1, Math.ceil(state.data.total / state.data.page_size));
  if (page === 1 && pages === 1) return null;
  return <nav className="portal-actions" aria-label={copyText(label)}>
    <button type="button" className="button-secondary" disabled={page === 1}
      onClick={() => state.setPage(page - 1)}>{copyText('Trang trước')}</button>
    <span>{phrase('Trang {0} / {1}', page, pages)}</span>
    <button type="button" className="button-secondary" disabled={page >= pages}
      onClick={() => state.setPage(page + 1)}>{copyText('Trang sau')}</button>
  </nav>;
}

const formatDate = value => new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value));

function IncidentEvidence({ client, buildingId, assetId, onOpen }) {
  const state = useRiskPage(client, buildingId, assetId);
  return <>
    <State state={state} />
    {state.data?.status === 'DISABLED' && <p>{copyText('Cảnh báo bảo trì đang tắt.')}</p>}
    {state.data?.status === 'AVAILABLE' && <>
      {state.data.total === 0 && <p>{copyText('Chưa có phiếu sự cố đủ điều kiện trong khoảng theo dõi.')}</p>}
      <ul>
        {state.data.items.map(record => <li key={record.work_order_id}>
          <button type="button" className="button-text" onClick={() => onOpen(record.work_order_id)}>
            {phrase('Mở phiếu {0}', record.work_order_code)}
          </button>
          <span>{phrase('Phản ánh {0} · {1}', record.request_code, formatDate(record.occurred_at))}</span>
          <p>{record.recorded_cause
            ? phrase('Nguyên nhân đã ghi nhận: {0}', record.recorded_cause)
            : copyText('Chưa ghi nhận nguyên nhân.')}</p>
        </li>)}
      </ul>
      <RiskPagination state={state} label="Phân trang phiếu sự cố" />
    </>}
  </>;
}

export function MaintenanceRiskPanel({ account, client, buildingId }) {
  const state = useRiskPage(client, buildingId);
  const [expanded, setExpanded] = useState(null);
  const [orderId, setOrderId] = useState(null);
  if (!state.hasSettled || state.data?.enabled === false) return null;
  const data = state.data;
  return <section className="surface maintenance-panel" aria-labelledby="maintenance-risk-heading">
    <div className="maintenance-panel-heading">
      <h2 id="maintenance-risk-heading">{copyText('Thiết bị cần kiểm tra sớm')}</h2>
      {data && <button className="button-secondary" type="button" onClick={state.refresh}>
        {copyText('Cập nhật cảnh báo bảo trì')}
      </button>}
    </div>
    <State state={state} />
    {data && <>
      <p>{phrase('Cảnh báo từ {0} sự cố trong {1} ngày trên cùng thiết bị.', data.minimum_incidents, data.window_days)}</p>
      <p>{phrase('{0}/{1} thiết bị đang hoạt động có hồ sơ sự cố trong thời gian theo dõi.',
        data.assets_with_incidents, data.active_assets)}</p>
      {data.unlinked_request_count > 0 && <p>
        {phrase('{0} phản ánh có phiếu công việc nhưng chưa gắn thiết bị.', data.unlinked_request_count)}
      </p>}
      {!data.assets_with_incidents
        ? <p>{copyText('Chưa có lịch sử sự cố gắn thiết bị để đánh giá.')}</p>
        : data.total === 0 && <p>{copyText('Chưa có thiết bị đạt ngưỡng cảnh báo.')}</p>}
      {data.items.map(asset => <article className="portal-record" key={asset.asset_id}>
        <h3>{asset.code} · {asset.name}</h3>
        <p>{phrase('{0} sự cố · Gần nhất {1}', asset.incident_count, formatDate(asset.latest_incident_at))}</p>
        {asset.last_maintenance_at && <p>{phrase('Lần bảo trì đã nghiệm thu gần nhất: {0}', formatDate(asset.last_maintenance_at))}</p>}
        <p>{asset.next_plan_due_at
          ? phrase('Mốc kế hoạch bảo trì gần nhất: {0}', formatDate(asset.next_plan_due_at))
          : copyText('Chưa có kế hoạch bảo trì đang hoạt động.')}</p>
        <button type="button" className="button-secondary" aria-expanded={expanded === asset.asset_id}
          onClick={() => setExpanded(expanded === asset.asset_id ? null : asset.asset_id)}>
          {copyText('Xem phiếu làm căn cứ')}
        </button>
        {expanded === asset.asset_id && <IncidentEvidence client={client} buildingId={buildingId}
          assetId={asset.asset_id} onOpen={setOrderId} />}
      </article>)}
      <RiskPagination state={state} label="Phân trang cảnh báo bảo trì" />
    </>}
    {orderId && <WorkOrderDetailDialog key={orderId} id={orderId} client={client} account={account}
      onClose={() => setOrderId(null)} onChange={state.refresh} />}
  </section>;
}
