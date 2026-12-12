import React, { useEffect, useMemo, useState } from 'react';
import { AlertTriangle, ArrowRight, BarChart3, BookOpen, BriefcaseBusiness, CheckCircle2, Clock, ListFilter, MapPin, RefreshCw } from 'lucide-react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../../preferences/messages.js';
import { staffOverviews, staffPriorityLegend, staffQuickstartGuides } from '../../data/staffOverview.js';
import { WorkOrderDetailDialog } from '../WorkOrderDetailDialog';
import { formatOverviewItemName, OverviewQueue } from './OverviewQueue';
import { OverviewProductivity } from './OverviewProductivity';
import { RecommendedWork } from './RecommendedWork';
import './staff-overview.css';

const formatQueueValue = (key, value) => value == null ? '—'
  : key === 'outstanding_debt' ? new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' }).format(value)
    : new Intl.NumberFormat(messageLocale()).format(value);

export function classifyPriorityBadges(item, asOf) {
  const asOfMs = Date.parse(asOf || '');
  const dueMs = Date.parse(item?.due_at || '');
  const referenceMs = Number.isFinite(asOfMs) ? asOfMs : Date.now();
  const isOverdue = (Number.isFinite(dueMs) && dueMs <= referenceMs)
    || (typeof item?.reason === 'string' && /quá hạn/i.test(item.reason));
  const isUrgent = item?.priority === 'CRITICAL' || item?.priority === 'URGENT';
  const badges = [];
  if (isOverdue) badges.push({ kind: 'overdue', label: 'Quá hạn' });
  if (isUrgent) badges.push({ kind: 'urgent', label: 'Khẩn' });
  if (badges.length === 0) {
    if (item?.urgency === 'critical') badges.push({ kind: 'immediate', label: 'Cần xử lý ngay' });
    else if (item?.urgency === 'high') badges.push({ kind: 'high', label: 'Cần ưu tiên' });
    else badges.push({ kind: 'normal', label: 'Chờ xử lý' });
  }
  return {
    isOverdue,
    isUrgent,
    isImmediate: !isOverdue && !isUrgent && item?.urgency === 'critical',
    badges,
  };
}

const INFORMATIONAL_KEYS = new Set(['outstanding_debt', 'team_orders', 'security_active', 'security_planned', 'commercial_fitout_active']);

const queueTones = {
  staff_review: 'waiting',
  rules_review: 'waiting',
  resident_review: 'waiting',
  account_recovery: 'urgent',
  access_reviews: 'urgent',
  content_review: 'waiting',
  billing_review: 'waiting',
  finance_review: 'waiting',
  fee_publication: 'waiting',
  outstanding_debt: 'info',
  commercial_approval: 'waiting',
  commercial_fitout_approval: 'waiting',
  commercial_compliance: 'urgent',
  commercial_policy_draft: 'waiting',
  commercial_submitted: 'waiting',
  license_pending: 'waiting',
  fitout_pending: 'waiting',
  staff_cards_pending: 'waiting',
  amenity_proposals_open: 'info',
  commercial_tech_review: 'waiting',
  commercial_fitout_tech: 'waiting',
  maintenance_due: 'urgent',
  commercial_fitout_deposit: 'waiting',
  portal_deposits: 'waiting',
  payment_reconciliation: 'urgent',
  portal_dossiers: 'waiting',
  vehicle_registrations: 'waiting',
  facility_bookings: 'info',
  service_enrollments: 'waiting',
  parcels_pending: 'info',
  parking_discrepancies: 'urgent',
  assignments_pending: 'waiting',
  pending_acceptance: 'waiting',
  team_orders: 'info',
  payment_match: 'waiting',
  billing_followup: 'waiting',
  finance_followup: 'waiting',
  request_complaint: 'urgent',
  request_attention: 'urgent',
  request_recheck: 'waiting',
  request_followup: 'waiting',
  my_pending_offers: 'waiting',
  active_orders: 'info',
  submitted_orders: 'waiting',
  cleaning_rework: 'urgent',
  cleaning_active: 'info',
  cleaning_submitted: 'waiting',
  security_active: 'info',
  security_incidents_open: 'urgent',
  commercial_fitout_active: 'info',
};

const EMPTY_OVERVIEW_VIEW_STATE = {
  period: 7,
  openQueueByScope: {},
  onlyPendingByScope: {},
  buildingByScope: {},
  pagingByScope: {},
};

export function StaffOverview({ account, client, selectedRole, onRoleChange, onNavigate, onFilterTasks, onOpenRequest, requestRevision, viewState, onViewStateChange }) {
  const roles = Object.keys(staffOverviews).filter(role => account.roles.includes(role));
  const [state, setState] = useState(null);
  const [chartState, setChartState] = useState(null);
  const [reload, setReload] = useState(0);
  const [localViewState, setLocalViewState] = useState(EMPTY_OVERVIEW_VIEW_STATE);
  const activeViewState = onViewStateChange ? (viewState || EMPTY_OVERVIEW_VIEW_STATE) : localViewState;
  const updateViewState = updater => {
    if (onViewStateChange) {
      onViewStateChange(previous => updater(previous || EMPTY_OVERVIEW_VIEW_STATE));
    } else {
      setLocalViewState(previous => updater(previous));
    }
  };
  const [activeOrder, setActiveOrder] = useState(null);
  const role = roles.includes(selectedRole) ? selectedRole : roles[0];
  const scopeKey = `${account.activeSiteId || ''}:${role || ''}`;
  const period = activeViewState.period ?? 7;
  const setPeriod = value => updateViewState(previous => ({ ...previous, period: value }));
  const openQueue = activeViewState.openQueueByScope?.[scopeKey] ?? null;
  const setOpenQueue = value => updateViewState(previous => ({
    ...previous,
    openQueueByScope: { ...previous.openQueueByScope, [scopeKey]: value },
  }));
  const onlyPending = Boolean(activeViewState.onlyPendingByScope?.[scopeKey]);
  const setOnlyPending = value => updateViewState(previous => ({
    ...previous,
    onlyPendingByScope: { ...previous.onlyPendingByScope, [scopeKey]: Boolean(value) },
  }));
  const selectedBuildingId = activeViewState.buildingByScope?.[scopeKey] || '';
  const setSelectedBuildingId = value => updateViewState(previous => ({
    ...previous,
    buildingByScope: { ...previous.buildingByScope, [scopeKey]: value },
    openQueueByScope: { ...previous.openQueueByScope, [scopeKey]: null },
    pagingByScope: { ...previous.pagingByScope, [scopeKey]: null },
  }));
  const queuePaging = activeViewState.pagingByScope?.[scopeKey] || null;
  const setQueuePaging = value => updateViewState(previous => ({
    ...previous,
    pagingByScope: { ...previous.pagingByScope, [scopeKey]: value },
  }));
  const overview = staffOverviews[role];
  const current = state?.role === role && (state.buildingId || '') === selectedBuildingId ? state : null;
  const data = current?.data;
  const buildings = Array.isArray(data?.buildings)
    ? data.buildings
    : (state?.role === role && Array.isArray(state.data?.buildings) ? state.data.buildings : []);
  const revision = `${reload}:${requestRevision}`;
  const refresh = () => setReload(value => value + 1);
  const visibleActions = (overview?.actions || []).filter(([, tab]) => account.menu.includes(tab));

  // Snapshot effect: loads live queues ("Hiện trạng") and default 7-day chart WITHOUT reloading when period changes.
  useEffect(() => {
    if (!role || !account.activeSiteId) return undefined;
    const controller = new AbortController();
    client.getStaffOverview(role, {
      period: 7,
      buildingId: selectedBuildingId || undefined,
      signal: controller.signal,
    }).then(result => {
      if (!controller.signal.aborted) setState({ role, buildingId: selectedBuildingId, data: result, revision });
    }).catch(error => {
      if (!controller.signal.aborted) setState(previous => ({ role, buildingId: selectedBuildingId, error, revision,
        data: previous?.role === role && (previous.buildingId || '') === selectedBuildingId ? previous.data : undefined }));
    });
    return () => controller.abort();
  }, [client, account.workspaceKey, account.activeSiteId, role, selectedBuildingId, revision]);

  // Independent personal productivity period effect ("Kỳ thống kê"): only runs when period !== 7.
  useEffect(() => {
    if (!role || !account.activeSiteId || period === 7) return undefined;
    const controller = new AbortController();
    client.getStaffOverview(role, { period, chartOnly: true, signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) {
        setChartState({
          role,
          period,
          revision,
          productivity: result.productivity,
          previous_productivity: result.previous_productivity,
        });
      }
    }).catch(() => {});
    return () => controller.abort();
  }, [client, account.workspaceKey, account.activeSiteId, role, revision, period]);

  const loading = Boolean(account.activeSiteId && current?.revision !== revision);
  const chartMatch = period === 7
    ? (data ? { productivity: data.productivity, previous_productivity: data.previous_productivity } : null)
    : (chartState?.role === role && chartState.period === period && chartState.revision === revision ? chartState : null);
  const chartLoading = Boolean(data && !chartMatch);
  const chartDays = chartMatch?.productivity || data?.productivity || [];
  const chartPrevious = chartMatch ? chartMatch.previous_productivity : data?.previous_productivity;
  const vnTimeFormatter = useMemo(
    () => new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh' }),
    [],
  );
  const formatVnTime = value => (value ? vnTimeFormatter.format(new Date(value)) : '—');
  const queueOptions = useMemo(
    () => (overview?.queues ?? []).filter(([key]) => key !== 'outstanding_debt'),
    [overview],
  );
  const validOpenQueue = queueOptions.some(([key]) => key === openQueue) ? openQueue : null;
  const activeQueue = validOpenQueue || queueOptions.find(([key]) => (data?.queues[key] ?? 0) > 0)?.[0] || queueOptions[0]?.[0];

  const totalPendingWork = useMemo(() => {
    if (!data?.queues || !overview?.queues) return null;
    return overview.queues.reduce((sum, [key]) => {
      if (INFORMATIONAL_KEYS.has(key)) return sum;
      return sum + Number(data.queues[key] || 0);
    }, 0);
  }, [data, overview]);

  const activeQueueCount = useMemo(() => {
    if (!data?.queues || !overview?.queues) return 0;
    return overview.queues.filter(([key]) => key !== 'outstanding_debt' && Number(data.queues[key] || 0) > 0).length;
  }, [data, overview]);

  const groupedQueues = useMemo(() => {
    const entries = overview?.queues ?? [];
    const filtered = onlyPending && data?.queues
      ? entries.filter(([key]) => key === 'outstanding_debt' || Number(data.queues[key] || 0) > 0)
      : entries;
    const groups = [];
    const byName = new Map();
    for (const entry of filtered) {
      const groupName = entry[5] || '';
      if (!byName.has(groupName)) {
        const bucket = { name: groupName, items: [] };
        byName.set(groupName, bucket);
        groups.push(bucket);
      }
      byName.get(groupName).items.push(entry);
    }
    return groups;
  }, [overview, onlyPending, data]);

  const showTaskQueue = key => {
    setOpenQueue(key);
    const heading = document.getElementById('overview-worklist-heading');
    heading?.focus({ preventScroll: true });
    heading?.scrollIntoView({ block: 'start' });
  };
  const openRecord = (item, key) => {
    const match = queueOptions.find(([queueKey]) => key === queueKey);
    if (!match) return;
    const [, , , tab, section] = match;
    if (!tab) setActiveOrder({ id: item.target_id, assignmentId: key === 'my_pending_offers' ? item.id : undefined });
    else if (tab === 'tasks') onOpenRequest(item);
    else if (key === 'fee_publication' && item.building_id) onNavigate(tab, `costs:${item.building_id}:${item.target_id}`);
    else if (key === 'patrol_waiting') onNavigate(tab, `${item.target_id}:${item.id}`);
    else if (key === 'parcels_pending') onNavigate('parcels', item.target_id);
    else if (key === 'maintenance_due') onNavigate('maintenance', item.building_id ? `${item.building_id}:${item.target_id}` : item.target_id);
    else if (key === 'security_incidents_open') onNavigate('security', `incident:${item.target_id}`);
    else onNavigate(tab, section ? `${section}:${item.target_id}` : item.target_id);
  };

  const openQueueModule = key => {
    const match = queueOptions.find(([queueKey]) => key === queueKey);
    if (!match) return;
    const [, , , tab, section] = match;
    if (key === 'payment_reconciliation' && account.menu.includes('finance')) {
      onNavigate('finance', 'sources:reconciliation');
      return;
    }
    if (tab === 'tasks' && section) onFilterTasks(section);
    else if (tab && account.menu.includes(tab)) onNavigate(tab, section || '');
  };

  const priorityItems = Array.isArray(data?.priority_items) ? data.priority_items : [];
  const queuePriorityCounts = useMemo(() => {
    const counts = new Map();
    for (const item of priorityItems) {
      const classification = classifyPriorityBadges(item, data?.as_of);
      const currentBucket = counts.get(item.queue_key) || { overdue: 0, urgent: 0, immediate: 0 };
      if (classification.isOverdue) currentBucket.overdue += 1;
      if (classification.isUrgent) currentBucket.urgent += 1;
      if (classification.isImmediate) currentBucket.immediate += 1;
      counts.set(item.queue_key, currentBucket);
    }
    return counts;
  }, [priorityItems, data?.as_of]);

  const roleGuideItems = staffQuickstartGuides[role] || [];
  const primaryQueue = role === 'technical_lead' ? 'unassigned_orders'
    : role === 'admin' && account.menu.includes('portal') ? 'staff_review' : null;
  const primaryAction = primaryQueue ? null : role === 'cleaning' && account.menu.includes('cleaning')
    ? ['Mở ca vệ sinh', 'cleaning']
    : role === 'security' && account.menu.includes('security')
      ? ['Mở ca an ninh', 'security']
      : visibleActions[0];

  return <div className="desktop-page role-overview">
    <header className="overview-hero">
      <div>
        <p className="overview-eyebrow">{copyText('Tổng quan')} <span aria-hidden="true">/</span> {copyText(overview?.roleLabel || 'Nhân viên')}</p>
        <h1>{copyText(overview?.title || 'Không gian làm việc')}</h1>
        <p className="overview-identity">
          {account.name}<span aria-hidden="true">·</span><MapPin size={15} aria-hidden="true" />{copyText(account.site)}
          {totalPendingWork != null && (
            <span className="overview-workload-pill" data-has-work={totalPendingWork > 0 ? 'true' : 'false'}>
              {totalPendingWork > 0
                ? phrase('{0} việc cần xử lý · {1} nhóm đang có việc', totalPendingWork, activeQueueCount)
                : copyText('Không có công việc tồn đọng')}
            </span>
          )}
        </p>
        {overview && <p className="overview-responsibility">{copyText(overview.responsibility)}</p>}
      </div>
      <div className="overview-controls">
        {roles.length > 1 && <label>{copyText('Vai trò hiển thị')}
          <select value={role} onChange={event => {
            onRoleChange(event.target.value);
          }}>
            {roles.map(value => <option key={value} value={value}>{copyText(staffOverviews[value].roleLabel)}</option>)}
          </select>
        </label>}
        {buildings.length > 1 && <label>{copyText('Phạm vi tòa nhà')}
          <select
            aria-label={copyText('Phạm vi tòa nhà')}
            value={selectedBuildingId}
            onChange={event => {
              setSelectedBuildingId(event.target.value);
            }}
          >
            <option value="">{copyText('Tất cả tòa được phân công')}</option>
            {buildings.map(item => (
              <option key={item.id} value={item.id}>{item.code} · {item.name}</option>
            ))}
          </select>
        </label>}
        {primaryQueue && account.activeSiteId && <button type="button" className="button-primary overview-primary-action"
          disabled={!data} aria-controls="overview-worklist-heading" onClick={() => showTaskQueue(primaryQueue)}>
          {primaryQueue === 'unassigned_orders' ? copyText('Mở danh sách phiếu chưa giao') : copyText('Xem hồ sơ nhân sự chờ duyệt')}
          <ArrowRight size={16} aria-hidden="true" />
        </button>}
        {primaryAction && account.activeSiteId && <button type="button" className="button-primary overview-primary-action"
          onClick={() => onNavigate(primaryAction[1], primaryAction[2])}>
          {copyText(primaryAction[0])}<ArrowRight size={16} aria-hidden="true" />
        </button>}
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

    {!account.activeSiteId && (
      <section className="surface overview-status" role="status">
        <strong>{copyText('Chưa chọn khu đô thị làm việc')}</strong>
        <p>{copyText('Chọn khu đô thị ở thanh điều hướng bên trái để tải hàng đợi công việc của bạn.')}</p>
      </section>
    )}
    {!overview && account.activeSiteId && <p className="surface overview-status" role="status">{copyText('Tài khoản này chưa được cấp vai trò có trang Tổng quan.')}</p>}
    {overview && account.activeSiteId && <>
      {roleGuideItems.length > 0 && (
        <details className="surface staff-quickstart">
          <summary>
            <BookOpen size={16} aria-hidden="true" />
            <span>{phrase('Mới nhận việc? Hướng dẫn nhanh cho vai trò {0}', copyText(overview.roleLabel))}</span>
          </summary>
          <div className="staff-quickstart-body">
            <div className="staff-quickstart-col">
              <h3>{copyText('Cách đọc thứ tự ưu tiên')}</h3>
              <ul>
                {staffPriorityLegend.map(([term, detail]) => (
                  <li key={term}>
                    <strong>{copyText(term)}:</strong> {copyText(detail)}
                  </li>
                ))}
              </ul>
            </div>
            <div className="staff-quickstart-col">
              <h3>{copyText('Luồng việc và khái niệm hay gặp')}</h3>
              <ul>
                {roleGuideItems.map(([term, detail]) => (
                  <li key={term}>
                    <strong>{copyText(term)}:</strong> {copyText(detail)}
                  </li>
                ))}
              </ul>
            </div>
          </div>
        </details>
      )}
      {current?.error && data && !loading && (
        <div className="surface overview-stale-banner" role="alert">
          <AlertTriangle size={19} aria-hidden="true" />
          <div>
            <strong>{phrase('Làm mới chưa thành công · Đang hiển thị số liệu cũ tính đến {0} (Giờ VN)', formatVnTime(data.as_of))}</strong>
            <p>{errorMessage(current.error)}</p>
          </div>
          <button className="button-secondary" type="button" onClick={refresh}>{copyText('Thử lại')}</button>
        </div>
      )}

      {priorityItems.length > 0 && (
        <section className="surface overview-priority-strip" aria-labelledby="overview-priority-heading">
          <div className="overview-priority-head">
            <div>
              <h2 id="overview-priority-heading">{copyText('Cần xử lý trước')}</h2>
              <p>{copyText('Sắp xếp tự động các hồ sơ quá hạn, mức nghiêm trọng cao hoặc đến hạn sớm nhất trong phạm vi của bạn.')}</p>
            </div>
            <span className="overview-priority-count">{phrase('{0} việc ưu tiên', priorityItems.length)}</span>
          </div>
          <ol className="overview-priority-list">
            {priorityItems.map(item => {
              const queueLabel = queueOptions.find(([key]) => key === item.queue_key)?.[1] || '';
              const deadlineCopy = item.due_at
                ? phrase('Hạn xử lý {0}', formatVnTime(item.due_at))
                : phrase('Tiếp nhận {0}', formatVnTime(item.since));
              const classification = classifyPriorityBadges(item, data?.as_of);
              const itemTone = classification.isOverdue
                ? 'overdue'
                : classification.isUrgent
                  ? 'urgent'
                  : item.urgency || 'normal';
              return (
                <li key={`${item.queue_key}:${item.id}`} className={`overview-priority-item is-${itemTone}`}>
                  <div className="overview-priority-main">
                    <div className="overview-priority-badges">
                      {classification.badges.map(badge => (
                        <span key={badge.kind} className={`overview-urgency-tag is-${badge.kind}`}>
                          {copyText(badge.label)}
                        </span>
                      ))}
                      {queueLabel && <span className="overview-priority-queue-name">{copyText(queueLabel)}</span>}
                    </div>
                    <strong>{formatOverviewItemName(item, item.queue_key)}</strong>
                    <p className="overview-priority-reason">{copyText(item.reason)}</p>
                    <span className="overview-priority-meta">
                      {[item.building, deadlineCopy].filter(Boolean).join(' · ')}
                    </span>
                  </div>
                  <button
                    type="button"
                    className="button-primary"
                    onClick={() => openRecord(item, item.queue_key)}
                  >
                    {copyText('Mở hồ sơ')}
                  </button>
                </li>
              );
            })}
          </ol>
        </section>
      )}

      <section aria-labelledby="overview-queues-heading" aria-busy={Boolean(loading)}>
        <div className="overview-queues-header">
          <div className="overview-queues-title-row">
            <h2 id="overview-queues-heading">{copyText('Việc cần theo dõi')}</h2>
            {data?.as_of && (
              <span className="overview-asof-stamp">
                <Clock size={13} aria-hidden="true" />
                {phrase('Hiện trạng · Tính đến {0} (Giờ VN)', formatVnTime(data.as_of))}
              </span>
            )}
          </div>
          {overview.queues.length > 4 && data && (
            <div className="overview-filter-group" role="group" aria-label={copyText('Lọc nhóm công việc')}>
              <button
                type="button"
                className={!onlyPending ? 'button-primary' : 'button-secondary'}
                aria-pressed={!onlyPending}
                onClick={() => setOnlyPending(false)}
              >
                <ListFilter size={14} aria-hidden="true" />
                {phrase('Tất cả ({0})', overview.queues.length)}
              </button>
              <button
                type="button"
                className={onlyPending ? 'button-primary' : 'button-secondary'}
                aria-pressed={onlyPending}
                onClick={() => setOnlyPending(true)}
              >
                <CheckCircle2 size={14} aria-hidden="true" />
                {phrase('Đang có việc ({0})', activeQueueCount)}
              </button>
            </div>
          )}
        </div>

        {groupedQueues.length === 0 ? (
          <div className="surface overview-status" role="status">
            <strong>{copyText('Đã xử lý hết công việc tồn đọng trong phạm vi hiện tại.')}</strong>
            <p className="overview-muted">{copyText('Bạn có thể xóa bộ lọc để xem toàn bộ nhóm theo dõi hoặc mở lịch làm việc cá nhân.')}</p>
            <div className="overview-empty-actions">
              {onlyPending && (
                <button type="button" className="button-secondary" onClick={() => setOnlyPending(false)}>
                  {copyText('Xóa bộ lọc')}
                </button>
              )}
              {account.menu.includes('schedule') && (
                <button type="button" className="button-secondary" onClick={() => onNavigate('schedule')}>
                  {copyText('Mở lịch cá nhân')}
                </button>
              )}
            </div>
          </div>
        ) : (
          <div className="overview-queue-groups" data-dense={overview.queues.length > 6 ? 'true' : 'false'}>
            {groupedQueues.map(group => {
              const groupPending = group.items.reduce(
                (acc, [key]) => acc + (INFORMATIONAL_KEYS.has(key) ? 0 : Number(data?.queues[key] || 0)),
                0,
              );
              return (
                <div key={group.name || 'default'} className="overview-queue-group">
                  {group.name && (
                    <div className="overview-queue-group-heading">
                      <h3>{copyText(group.name)}</h3>
                      {data && groupPending > 0 && (
                        <span className="overview-group-badge">{phrase('{0} cần xử lý', groupPending)}</span>
                      )}
                    </div>
                  )}
                  <div className="overview-queues">
                    {group.items.map(([key, label, action, tab, section]) => {
                      const rawCount = data?.queues[key];
                      const isEmpty = rawCount == null || (key !== 'outstanding_debt' && Number(rawCount) === 0);
                      const isSelected = activeQueue === key;
                      const canInspectInline = key !== 'outstanding_debt';
                      const queueFlags = !isEmpty ? queuePriorityCounts.get(key) : null;
                      const hasSubnotes = Boolean(queueFlags && (queueFlags.overdue > 0 || queueFlags.urgent > 0 || queueFlags.immediate > 0));
                      return (
                        <article
                          key={key}
                          className="surface overview-queue"
                          data-tone={isEmpty ? 'clear' : (queueTones[key] || 'default')}
                          data-empty={isEmpty ? 'true' : 'false'}
                          data-selected={isSelected ? 'true' : 'false'}
                        >
                          <div className="overview-queue-top">
                            <h4>{copyText(label)}</h4>
                            {canInspectInline && data && Number(rawCount || 0) > 0 && (
                              <button
                                type="button"
                                className="overview-queue-peek"
                                onClick={() => showTaskQueue(key)}
                                title={copyText('Xem danh sách ngay bên dưới')}
                              >
                                {copyText('Xem nhanh')}
                              </button>
                            )}
                          </div>
                          <strong className="overview-count">{formatQueueValue(key, rawCount)}</strong>
                          {hasSubnotes && (
                            <div className="overview-queue-subnotes">
                              {queueFlags.overdue > 0 && (
                                <span className="overview-queue-subnote is-overdue">
                                  {phrase('Ít nhất {0} hồ sơ quá hạn', queueFlags.overdue)}
                                </span>
                              )}
                              {queueFlags.urgent > 0 && (
                                <span className="overview-queue-subnote is-urgent">
                                  {phrase('Ít nhất {0} hồ sơ khẩn', queueFlags.urgent)}
                                </span>
                              )}
                              {queueFlags.overdue === 0 && queueFlags.urgent === 0 && queueFlags.immediate > 0 && (
                                <span className="overview-queue-subnote is-immediate">
                                  {phrase('Ít nhất {0} hồ sơ cần xử lý ngay', queueFlags.immediate)}
                                </span>
                              )}
                            </div>
                          )}
                          {key === 'outstanding_debt' && data?.queues.debtor_accounts != null && <p className="overview-muted">
                            {phrase('{0} tài khoản còn dư nợ', data.queues.debtor_accounts)}
                          </p>}
                          {(!tab || account.menu.includes(tab)) && <button type="button" className="button-text"
                            disabled={(!tab || (tab === 'tasks' && !section)) && !data}
                            aria-controls={tab && !(tab === 'tasks' && !section) ? undefined : 'overview-worklist-heading'}
                            onClick={() => {
                              if (key === 'payment_reconciliation') {
                                const singlePriority = Number(rawCount) === 1
                                  ? priorityItems.find(item => item.queue_key === 'payment_reconciliation')
                                  : null;
                                if (singlePriority) onNavigate('finance', `sources:${singlePriority.target_id}`);
                                else onNavigate('finance', 'sources:reconciliation');
                                return;
                              }
                              if (tab === 'tasks' && !section) showTaskQueue(key);
                              else if (tab === 'tasks') onFilterTasks(section);
                              else if (tab) onNavigate(tab, section);
                              else showTaskQueue(key);
                            }}>
                            {copyText(action)}<ArrowRight size={16} aria-hidden="true" />
                          </button>}
                        </article>
                      );
                    })}
                  </div>
                </div>
              );
            })}
          </div>
        )}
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
          {chartDays.length > 0 && <OverviewProductivity key={`productivity:${role}`} outcomes={overview.outcomes}
            days={chartDays} previous={chartPrevious} period={period}
            onPeriodChange={setPeriod} loading={chartLoading || loading} />}
          {data && activeQueue && <OverviewQueue key={`queue:${role}`} client={client} role={role} queues={queueOptions}
            counts={data.queues} activeKey={activeQueue} onSelect={setOpenQueue} asOf={data.as_of}
            revision={revision} buildingId={selectedBuildingId} paging={queuePaging} onPagingChange={setQueuePaging}
            onOpenRecord={openRecord} onOpenModule={openQueueModule} />}
          {loading && !data && (
            <div role="status" aria-busy="true" className="surface overview-status overview-loading-skeleton">
              <span>{copyText('Đang tải số liệu Tổng quan…')}</span>
              <div className="overview-skeleton-bars" aria-hidden="true">
                <span />
                <span />
                <span />
              </div>
            </div>
          )}
          {current?.error && !data && !loading && <div className="surface overview-status" role="alert">
            <strong>{copyText('Không tải được số liệu Tổng quan.')}</strong>
            <p>{errorMessage(current.error)}</p>
            <button className="button-secondary" type="button" onClick={refresh}>{copyText('Thử lại')}</button>
          </div>}
        </div>
        <div className="overview-aside">
          <section className="surface overview-actions">
            <div className="overview-section-heading"><h2>{copyText('Thao tác nhanh')}</h2><BriefcaseBusiness size={21} aria-hidden="true" /></div>
            <ul>
              {visibleActions.filter(action => action !== primaryAction).map(([label, tab, section]) => <li key={label}><button type="button" onClick={() => onNavigate(tab, section)}>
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
