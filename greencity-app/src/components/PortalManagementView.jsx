import { message as copyText, phrase } from "../preferences/messages.js";
import { CommunityTasksPanel, InitDatasetPanel, SlaControlPanel, IntegrationCapabilities } from './SadCompletionPanels';
import { SadReportsPanel } from './SadReportsPanel';
import { ParkingReconciliationPanel } from './ParkingReconciliationPanel';
import { AccessReviewPanel } from './AccountControlPanels';
import { PropertyWorkflowPanel } from './PropertyWorkflowPanel';
import { ResourcePoliciesPanel } from './ResourcePoliciesPanel';
import { OperationalWorkspacePanel, OperationalReportsPanel, OperationalVehicleActions } from './OperationalWorkspacePanel';
import { WorkOrderSkillSettings } from './WorkOrderSkillSettings';
import { GroundedAssistantPanel } from './SadExtensionPanels';
import { RequestCopilot } from './RequestCopilot';
import { ResidentRegistrationReviewQueue } from './ResidentRegistration';
import React, { useState, useEffect, useRef } from 'react';
import { BookingsPanel, DossiersPanel, Field, Page, Records, RequestConversation, State, VehiclesPanel, usePortalCommand, usePortalData } from './PortalPanels';
import { ContentPanel, DepositsPanel, DocumentsPanel, RecoveryManagementPanel, ServicesPanel } from './PortalExtraPanels';

function ConversationsPanel({ client, buildingId, unitId }) {
  const [rows, setRows] = useState([]); const [state, setState] = useState({}); const [selected, setSelected] = useState('');
  const pending = useRef(null);
  useEffect(() => () => pending.current?.abort(), []);
  const load = async () => { pending.current?.abort(); const controller = new AbortController(); pending.current = controller; setRows([]); setSelected(''); setState({ loading: true }); try { const r = await client.listServiceRequests({ buildingId, unitId, page: 1, page_size: 100, signal: controller.signal }); if (!controller.signal.aborted) { setRows(r.items); setState({}); } } catch (error) { if (!controller.signal.aborted) setState({ error }); } };
  return <Page title={copyText("Trao đổi với cư dân")} description={copyText("Tiếp nhận bổ sung và xử lý khiếu nại của các yêu cầu trong phạm vi được giao.")} onRefresh={load}><State state={state} /><button className="button-secondary" onClick={load} disabled={state.loading}>{copyText("Tải danh sách yêu cầu")}</button><Records items={rows}>{r => <><h2>{r.code} · {r.title}</h2><button className="button-secondary" onClick={() => setSelected(r.id)}>{copyText("Mở trao đổi")}</button>{selected === r.id && <RequestConversation client={client} requestId={r.id} manager initialCounterpartText={r.title} renderReplyDraft={props => <RequestCopilot key={`${r.id}:${props.version}`} client={client} requestId={r.id} {...props} />} onChange={load} />}</>}</Records></Page>;
}

export function PortalManagementView({ account, client, initialSection = '' }) {
  const [initialTab, initialOperation, initialOperationId] = initialSection.split(':');
  const [unitId, setUnitId] = useState(''); const [buildingId, setBuildingId] = useState(''); const [unitFilter, setUnitFilter] = useState(''); const [tab, setTab] = useState(initialTab);
  const options = usePortalData(client, '/options', {
    building_id: buildingId || undefined,
    unit_q: unitFilter.trim() || undefined,
    unit_limit: 200,
  });
  const has = roles => account.roles.some(r => roles.includes(r)); const manager = has(['admin', 'director', 'cskh']); const finance = has(['admin', 'director', 'accountant']);
  const tabs = [...(manager ? [['property', 'Căn & hợp đồng'], ['dossiers', 'Hồ sơ'], ['bookings', 'Tiện ích'], ['services', 'Dịch vụ'], ['documents', 'Tài liệu'], ['content', 'Nội dung'], ['requests', 'Trao đổi']] : []), ...(has(['admin', 'director', 'cskh', 'security']) ? [['vehicles', 'Xe & thẻ'], ['parking-reconciliation', 'Đối chiếu bãi xe']] : []), ...(finance ? [['property', 'Trách nhiệm & lịch sử căn'], ['dossiers', 'Trách nhiệm phí'], ['deposits', 'Cọc']] : []), ...(has(['admin', 'director']) ? [['recovery', 'Khôi phục tài khoản'], ['access-review', 'Dấu hiệu truy cập']] : [])];
  if (manager) tabs.splice(2, 0, ['registration', 'Duyệt đăng ký cư dân']);
  if (manager && !finance) tabs.push(['resources', 'Chính sách']);
  if (has(['admin', 'director', 'cskh', 'accountant', 'security', 'technical_lead', 'cleaning'])) tabs.push(['operations', 'Vận hành & nguồn lực']);
  if (has(['admin', 'director', 'cskh', 'accountant', 'technical_lead', 'security', 'cleaning'])) tabs.push(['reports', 'Báo cáo & xuất']);
  if (has(['admin', 'director', 'cskh', 'technical_lead'])) tabs.push(['community-tasks', 'Quyết định & nhiệm vụ'], ['sla-control', 'SLA & chất lượng']);
  if (manager) tabs.push(['init-datasets', 'Dữ liệu khởi tạo']);
  tabs.push(['assistant', 'GreenAssistant']);
  const uniqueTabs = tabs.filter(([id], index) => tabs.findIndex(([key]) => key === id) === index);
  const current = tabs.some(([id]) => id === tab) ? tab : tabs[0]?.[0];
  const buildingNames = new Map((options.data?.buildings || []).map(building => [building.id, building.name]));
  const unitOptions = (options.data?.units || []).map(unit => ({
    ...unit,
    building_name: buildingNames.get(unit.building_id) || copyText('Tòa nhà'),
  }));
  return <div className="desktop-page portal-page"><h1>{copyText("Quản lý dịch vụ cư dân")}</h1><State state={options} />
    {current !== 'property' && <div className="portal-grid">
      <Field label={copyText("Tòa nhà")}><select value={buildingId} onChange={e => { setBuildingId(e.target.value); setUnitId(''); setUnitFilter(''); }}><option value="">{copyText("Tất cả tòa trong phạm vi")}</option>{options.data?.buildings?.map(r => <option key={r.id} value={r.id}>{r.name}</option>)}</select></Field>
      <Field label={copyText("Căn hộ")}><select value={unitId} onChange={e => setUnitId(e.target.value)}><option value="">{copyText("Tất cả căn trong phạm vi")}</option>{options.data?.units?.filter(r => !buildingId || r.building_id === buildingId).map(r => <option key={r.id} value={r.id}>{r.unit_number}</option>)}</select></Field>
      {(options.data?.units_truncated || unitFilter) && <Field label={copyText("Lọc nhanh mã căn")} type="search" maxLength={50} value={unitFilter} onChange={e => { setUnitFilter(e.target.value); setUnitId(''); }} placeholder={phrase("Hiển thị {0} / {1} căn", options.data?.units?.length || 0, options.data?.units_total || 0)} />}
    </div>}
    <nav className="portal-tabs" aria-label={copyText("Phân hệ dịch vụ cư dân")}>{uniqueTabs.map(([id, title]) => <button type="button" className={current === id ? "button-primary" : "button-secondary"} key={id} aria-current={current === id ? "page" : undefined} onClick={() => setTab(id)}>{copyText(title)}</button>)}</nav><div key={`${current}:${current === 'operations' ? '' : buildingId}:${current === 'operations' ? '' : unitId}:${account.accountId}:${account.roles.join(",")}`}>
    {current === 'assistant' && <GroundedAssistantPanel client={client} unitId={unitId} roles={account.roles} />}{current === 'community-tasks' && <CommunityTasksPanel client={client} buildingId={buildingId} />}{current === 'sla-control' && <SlaControlPanel client={client} buildingId={buildingId} roles={account.roles} />}{current === 'init-datasets' && <InitDatasetPanel client={client} buildingId={buildingId} />}{current === 'parking-reconciliation' && <ParkingReconciliationPanel client={client} buildingId={buildingId} roles={account.roles} />}{current === 'access-review' && <AccessReviewPanel client={client} />}{current === 'operations' && <OperationalWorkspacePanel client={client} buildingId={buildingId} unitId={unitId} initialOperation={initialOperation} initialRecordId={initialOperationId} />}{current === 'reports' && <SadReportsPanel client={client} buildingId={buildingId} roles={account.roles} />}{current === 'property' && <PropertyWorkflowPanel client={client} manager roles={account.roles} unitOptions={unitOptions} buildings={options.data?.buildings} initialLocation={unitOptions.find(unit => unit.id === unitId)} onCatalogChange={options.refresh} />}{current === 'dossiers' && <DossiersPanel client={client} unitId={unitId || undefined} buildingId={buildingId || undefined} manager canCheckLease={manager} />}{current === 'resources' && <ResourcePoliciesPanel client={client} buildingId={buildingId} />}{current === 'vehicles' && <><VehiclesPanel client={client} unitId={unitId || undefined} manager roles={account.roles} /><OperationalVehicleActions client={client} unitId={unitId || undefined} roles={account.roles} /></>}{current === 'bookings' && <BookingsPanel client={client} unitId={unitId || undefined} manager />}{current === 'services' && <ServicesPanel client={client} unitId={unitId || undefined} manager />}{current === 'deposits' && <DepositsPanel client={client} unitId={unitId || undefined} manager />}{current === 'documents' && <DocumentsPanel client={client} unitId={unitId || undefined} buildingId={buildingId || undefined} manager />}{current === 'content' && <ContentPanel client={client} unitId={unitId || undefined} buildingId={buildingId || undefined} manager />}{current === 'requests' && <ConversationsPanel client={client} buildingId={buildingId} unitId={unitId} />}{current === 'recovery' && <RecoveryManagementPanel client={client} />}<IntegrationCapabilities client={client} />{has(['admin', 'director']) && <LifecycleButton client={client} />}
    {current === 'operations' && has(['admin', 'director']) &&
      <WorkOrderSkillSettings client={client} buildingId={buildingId} />}
    {current === 'registration' && <ResidentRegistrationReviewQueue client={client} buildingId={buildingId} unitId={unitId}
      initialRecordId={initialTab === 'registration' ? initialOperation : undefined} />}
  </div></div>;
}

function LifecycleButton({ client }) {
  const command = usePortalCommand(client);
  return <section className="portal-detail"><State state={command} /><button className="button-secondary" disabled={command.busy} onClick={() => command.run('/jobs/tick', {})}>{copyText("Cập nhật hiệu lực và thông báo đến hạn")}</button></section>;
}
