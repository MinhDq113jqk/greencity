import React, { useEffect, useState } from 'react';
import { ArrowRight, BarChart3, BriefcaseBusiness, MapPin, RefreshCw } from 'lucide-react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../../preferences/messages.js';
import { staffOverviews } from '../../data/staffOverview.js';
import { WorkOrderDetailDialog } from '../WorkOrderDetailDialog';
import { OverviewQueue } from './OverviewQueue';
import { OverviewProductivity } from './OverviewProductivity';
import { RecommendedWork } from './RecommendedWork';
import './staff-overview.css';

const formatQueueValue = (key, value) => value == null ? '—'
  : key === 'outstanding_debt' ? new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' }).format(value)
    : new Intl.NumberFormat(messageLocale()).format(value);

const queueTones = {
  staff_review: 'waiting',
  rules_review: 'waiting',
  resident_review: 'waiting',
  billing_review: 'waiting',
  finance_review: 'waiting',
  outstanding_debt: 'info',
  assignments_pending: 'waiting',
  pending_acceptance: 'waiting',
  team_orders: 'info',
  payment_match: 'waiting',
  request_complaint: 'waiting',
  request_attention: 'waiting',
  request_followup: 'waiting',
  my_pending_offers: 'waiting',
  active_orders: 'info',
  submitted_orders: 'waiting',
  cleaning_active: 'info',
  cleaning_submitted: 'waiting',
  security_active: 'info',
};

export function StaffOverview({ account, client, selectedRole, onRoleChange, onNavigate, onFilterTasks, onOpenRequest, requestRevision }) {
  const roles = Object.keys(staffOverviews).filter(role => account.roles.includes(role));
  const [state, setState] = useState(null);
  const [reload, setReload] = useState(0);
  const [period, setPeriod] = useState(7);
  const [openQueue, setOpenQueue] = useState(null);
  const [activeOrder, setActiveOrder] = useState(null);
  const role = roles.includes(selectedRole) ? selectedRole : roles[0];
  const overview = staffOverviews[role];
  const current = state?.role === role ? state : null;
  const data = current?.data;
  const revision = `${reload}:${requestRevision}`;
  const refresh = () => setReload(value => value + 1);
  const visibleActions = (overview?.actions || []).filter(([, tab]) => account.menu.includes(tab));

  useEffect(() => {
    if (!role || !account.activeSiteId) return undefined;
    const controller = new AbortController();
    client.getStaffOverview(role, { period, signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setState({ role, data: result, revision, period });
    }).catch(error => {
      if (!controller.signal.aborted) setState(previous => ({ role, error, revision, period,
        data: previous?.role === role ? previous.data : undefined }));
    });
    return () => controller.abort();
  }, [client, account.workspaceKey, account.activeSiteId, role, revision, period]);

  const loading = Boolean(account.activeSiteId && (current?.revision !== revision || current.period !== period));
  const queueOptions = (overview?.queues ?? []).filter(([key]) => key !== 'outstanding_debt');
  const activeQueue = openQueue || queueOptions.find(([key]) => data?.queues[key] > 0)?.[0] || queueOptions[0]?.[0];
  const showTaskQueue = key => {
    setOpenQueue(key);
    const heading = document.getElementById('overview-worklist-heading');
    heading?.focus({ preventScroll: true });
    heading?.scrollIntoView({ block: 'start' });
  };
  const openRecord = (item, key) => {
    const [, , , tab, section] = queueOptions.find(([queueKey]) => key === queueKey);
    if (!tab) setActiveOrder({ id: item.target_id, assignmentId: key === 'my_pending_offers' ? item.id : undefined });
    else if (tab === 'tasks') onOpenRequest(item);
    else if (key === 'fee_publication' && item.building_id) onNavigate(tab, `costs:${item.building_id}:${item.target_id}`);
    else if (key === 'patrol_waiting') onNavigate(tab, `${item.target_id}:${item.id}`);
    else onNavigate(tab, section ? `${section}:${item.target_id}` : item.target_id);
  };

  return <div className="desktop-page role-overview">
    <header className="overview-hero">
      <div>
        <p className="overview-eyebrow">{copyText('Tổng quan')} <span aria-hidden="true">/</span> {copyText(overview?.roleLabel || 'Nhân viên')}</p>
        <h1>{copyText(overview?.title || 'Không gian làm việc')}</h1>
        <p className="overview-identity">{account.name}<span aria-hidden="true">·</span><MapPin size={15} aria-hidden="true" />{copyText(account.site)}</p>
        {overview && <p className="overview-responsibility">{copyText(overview.responsibility)}</p>}
      </div>
      <div className="overview-controls">
        {roles.length > 1 && <label>{copyText('Vai trò hiển thị')}
          <select value={role} onChange={event => {
            setOpenQueue(null);
            onRoleChange(event.target.value);
          }}>
            {roles.map(value => <option key={value} value={value}>{copyText(staffOverviews[value].roleLabel)}</option>)}
          </select>
        </label>}
        {overview && account.activeSiteId && <button type="button" className="button-secondary" onClick={refresh} disabled={loading}>
          <RefreshCw size={16} aria-hidden="true" />{copyText('Làm mới')}
        </button>}
        {data && <button type="button" className="button-secondary" onClick={() => {
          const heading = document.getElementById('overview-productivity-heading');
          heading?.focus({ preventScroll: true });
          heading?.scrollIntoView({ block: 'start' });
        }}><BarChart3 size={16} aria-hidden="true" />{copyText('Xem năng suất')}</button>}
      </div>
    </header>

    {!account.activeSiteId && <p className="surface overview-status" role="status">{copyText('Chọn khu đô thị đang làm việc để xem Tổng quan.')}</p>}
    {!overview && account.activeSiteId && <p className="surface overview-status" role="status">{copyText('Tài khoản này chưa được cấp vai trò có trang Tổng quan.')}</p>}
    {overview && account.activeSiteId && <>
      <section aria-labelledby="overview-queues-heading" aria-busy={Boolean(loading)}>
        <h2 id="overview-queues-heading">{copyText('Việc cần theo dõi')}</h2>
        <div className="overview-queues">
          {overview.queues.map(([key, label, action, tab, section]) => <article key={key} className="surface overview-queue"
            data-tone={queueTones[key]}>
            <h3>{copyText(label)}</h3>
            <strong className="overview-count">{formatQueueValue(key, data?.queues[key])}</strong>
            {key === 'outstanding_debt' && data?.queues.debtor_accounts != null && <p className="overview-muted">
              {phrase('{0} tài khoản còn dư nợ', data.queues.debtor_accounts)}
            </p>}
            {(!tab || account.menu.includes(tab)) && <button type="button" className="button-text"
              disabled={(!tab || (tab === 'tasks' && !section)) && !data}
              aria-controls={tab && !(tab === 'tasks' && !section) ? undefined : 'overview-worklist-heading'}
              onClick={() => tab === 'tasks' && !section ? showTaskQueue(key)
                : tab === 'tasks' ? onFilterTasks(section)
                : tab ? onNavigate(tab, section) : setOpenQueue(key)}>
              {copyText(action)}<ArrowRight size={16} aria-hidden="true" />
            </button>}
          </article>)}
        </div>
      </section>
      <div className="overview-body">
        <div className="overview-main">
          {['technician', 'cleaning', 'security'].includes(role) && <RecommendedWork
            key={`${account.workspaceKey}:${role}`} client={client} role={role} revision={revision}
            onOpen={item => {
              if (item.target_kind === 'service_request') onOpenRequest({ ...item, reference: item.title });
              else if (role === 'technician') setActiveOrder({ id: item.target_id });
              else onNavigate(role, role === 'security' ? `${item.target_id}:${item.id}` : item.target_id);
            }} />}
          {data && activeQueue && <OverviewQueue key={`queue:${role}`} client={client} role={role} queues={queueOptions}
            counts={data.queues} activeKey={activeQueue} onSelect={setOpenQueue} asOf={data.as_of}
            revision={revision} onOpenRecord={openRecord} />}
          {data?.productivity.length > 0 && <OverviewProductivity key={`productivity:${role}`} outcomes={overview.outcomes}
            days={data.productivity} previous={data.previous_productivity} period={period}
            onPeriodChange={setPeriod} loading={loading} />}
          {loading && !data && <p role="status" className="surface overview-status">{copyText('Đang tải số liệu Tổng quan…')}</p>}
          {current?.error && !loading && <div className="surface overview-status" role="alert">
            <strong>{copyText('Không tải được số liệu Tổng quan.')}</strong>
            <p>{errorMessage(current.error)}</p>
            <button className="button-secondary" type="button" onClick={refresh}>{copyText('Thử lại')}</button>
          </div>}
        </div>
        <div className="overview-aside">
          <section className="surface overview-actions">
            <div className="overview-section-heading"><h2>{copyText('Thao tác nhanh')}</h2><BriefcaseBusiness size={21} aria-hidden="true" /></div>
            <ul>
              {visibleActions.map(([label, tab, section]) => <li key={label}><button type="button" onClick={() => onNavigate(tab, section)}>
                {copyText(label)}<ArrowRight size={16} aria-hidden="true" />
              </button></li>)}
              {account.canViewExecutiveDashboard && ['admin', 'director'].includes(role) && <li>
                <button type="button" onClick={() => onNavigate('executive-report')}>{copyText('Xem báo cáo điều hành')}<ArrowRight size={16} aria-hidden="true" /></button>
              </li>}
            </ul>
          </section>
          {role === 'technical_lead' && data && <section className="surface overview-team">
            <h2>{copyText('Phân bổ việc trong đội')}</h2>
            <p className="overview-muted">{copyText('Theo dõi việc đang phụ trách và kết quả đang chờ trưởng đội nghiệm thu.')}</p>
            {data.team.length ? <ul>{data.team.map(member => <li key={member.id}>
              <div className="overview-team-person"><strong>{member.name}</strong><span>{phrase('{0} đang phụ trách', member.active_orders)}</span></div>
              <dl>
                <div><dt>{copyText('Chưa bắt đầu')}</dt><dd>{member.assigned ?? 0}</dd></div>
                <div><dt>{copyText('Đang làm')}</dt><dd>{member.in_progress ?? 0}</dd></div>
                <div><dt>{copyText('Tạm dừng')}</dt><dd>{member.on_hold ?? 0}</dd></div>
                <div><dt>{copyText('Chờ nghiệm thu')}</dt><dd>{member.waiting_acceptance ?? 0}</dd></div>
              </dl>
            </li>)}</ul> : <p>{copyText('Chưa có phiếu đang được đội phụ trách.')}</p>}
          </section>}
        </div>
      </div>
    </>}
    {activeOrder && <WorkOrderDetailDialog id={activeOrder.id} assignmentId={activeOrder.assignmentId}
      key={activeOrder.id} client={client} account={{ ...account, roles: [role] }} onClose={() => setActiveOrder(null)} onChange={refresh} />}
  </div>;
}
