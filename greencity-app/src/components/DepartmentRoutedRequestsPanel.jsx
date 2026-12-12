import React, { useCallback, useEffect, useRef, useState } from 'react';
import {
  AlertCircle,
  CheckCircle2,
  Clock,
  LoaderCircle,
  Play,
  RefreshCw,
  Send,
  ShieldCheck,
  Sparkles,
} from 'lucide-react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { mapServiceRequest } from '../data/serviceRequestView.js';
import { CleaningEvidencePanel } from './CleaningEvidencePanel.jsx';
import { TranslatedRecord } from './TranslationControls.jsx';
import './WorkflowMonitor.css';

const ACTIVE_STATUSES = new Set(['TRIAGED', 'IN_PROGRESS', 'WAITING_INFO']);

const DEPARTMENT_META = {
  CLEANING: {
    icon: Sparkles,
    heading: 'Yêu cầu cư dân chuyển sang Vệ sinh',
    subtitle: 'Các phản ánh cư dân được CSKH điều phối sang bộ phận Vệ sinh. Bắt đầu xử lý và gửi kết quả để CSKH kiểm tra, đóng yêu cầu.',
    emptyText: 'Hiện chưa có yêu cầu cư dân nào được CSKH chuyển sang bộ phận Vệ sinh.',
    placeholder: 'Nhập mô tả công việc vệ sinh đã hoàn tất (tối thiểu 3 ký tự)…',
    allowedRoles: ['cleaning', 'admin', 'director'],
  },
  SECURITY: {
    icon: ShieldCheck,
    heading: 'Yêu cầu cư dân chuyển sang An ninh',
    subtitle: 'Các phản ánh cư dân được CSKH điều phối sang bộ phận An ninh. Tiếp nhận xử lý tại hiện trường và gửi báo cáo cho CSKH.',
    emptyText: 'Hiện chưa có yêu cầu cư dân nào được CSKH chuyển sang bộ phận An ninh.',
    placeholder: 'Nhập kết quả kiểm tra / xử lý an ninh tại hiện trường (tối thiểu 3 ký tự)…',
    allowedRoles: ['security', 'admin', 'director'],
  },
};

function departmentStatusBadge(item) {
  if (item.apiStatus === 'CLOSED') return ['Đã đóng', 'emerald'];
  if (item.apiStatus === 'CANCELLED') return ['Đã hủy', 'rose'];
  if (item.apiStatus === 'RESOLVED') return ['Đã gửi kết quả · Chờ CSKH đóng', 'emerald'];
  if (item.routingStatus === 'REWORK') return ['Cần xử lý lại', 'rose'];
  if (item.routingStatus === 'IN_PROGRESS' || item.apiStatus === 'IN_PROGRESS') return ['Đang xử lý', 'blue'];
  return ['Chờ tiếp nhận', 'amber'];
}

function sortRoutedItems(items) {
  const rank = item => {
    if (ACTIVE_STATUSES.has(item.apiStatus) && item.routingStatus === 'REWORK') return 0;
    if (ACTIVE_STATUSES.has(item.apiStatus) && item.isOverdue) return 1;
    if (ACTIVE_STATUSES.has(item.apiStatus)) return 2;
    if (item.apiStatus === 'RESOLVED') return 3;
    return 4;
  };
  return [...items].sort((a, b) => (rank(a) - rank(b)) || (a.deadlineOrder - b.deadlineOrder));
}

export function DepartmentRoutedRequestsPanel({ department, account, client, onToast }) {
  const meta = DEPARTMENT_META[department];
  const [state, setState] = useState({ items: [], loading: true, error: null, page: 1, pages: 1 });
  const [expanded, setExpanded] = useState(false);
  const pending = useRef(null);
  const [resultDrafts, setResultDrafts] = useState({});
  const [busyById, setBusyById] = useState({});
  const [errorById, setErrorById] = useState({});

  const loadRequests = useCallback(async (page = 1) => {
    if (!client?.listServiceRequests || !meta) return;
    pending.current?.abort();
    const request = new AbortController();
    pending.current = request;
    setState(previous => ({ ...previous, loading: true, error: null }));
    try {
      const response = await client.listServiceRequests({
        department, workFirst: true, page, page_size: 20, signal: request.signal,
      });
      if (request.signal.aborted) return;
      const items = sortRoutedItems(response.items.map(item => mapServiceRequest(item)));
      const pages = Math.max(1, Math.ceil(response.total / response.page_size));
      const activeCount = response.status_counts
        ? [...ACTIVE_STATUSES].reduce((sum, status) => sum + (response.status_counts[status] || 0), 0)
        : pages === 1 ? items.filter(item => ACTIVE_STATUSES.has(item.apiStatus)).length : null;
      setState({ items, loading: false, error: null, page, pages, activeCount });
    } catch (error) {
      if (!request.signal.aborted) {
        setState(previous => ({ ...previous, loading: false, error }));
      }
    }
  }, [client, department, meta]);

  useEffect(() => {
    setExpanded(false);
    loadRequests();
    return () => pending.current?.abort();
  }, [loadRequests]);

  if (!meta || !client?.listServiceRequests) return null;

  const roles = new Set(account?.roles || []);
  const canAct = meta.allowedRoles.some(role => roles.has(role));
  const activeCount = state.loading || state.error ? null : state.activeCount;
  const currentItems = state.items.filter(item => ACTIVE_STATUSES.has(item.apiStatus) || item.apiStatus === 'RESOLVED');
  const visible = expanded ? state.items : currentItems.slice(0, 3);
  const showMore = currentItems.length > 3 || state.items.length > currentItems.length || state.pages > 1;
  const Icon = meta.icon;

  const resolveVersion = async item => {
    if (Number.isInteger(item.version)) return item.version;
    const latest = await client.getServiceRequest(item.recordId);
    return latest.version;
  };

  const runAction = async (item, action) => {
    const summary = (resultDrafts[item.recordId] || '').trim();
    if (action === 'RESOLVE' && summary.length < 3) {
      setErrorById(previous => ({
        ...previous,
        [item.recordId]: copyText('Nhập tóm tắt kết quả xử lý (tối thiểu 3 ký tự) trước khi gửi cho CSKH.'),
      }));
      return;
    }
    setBusyById(previous => ({ ...previous, [item.recordId]: action }));
    setErrorById(previous => ({ ...previous, [item.recordId]: '' }));
    try {
      const version = await resolveVersion(item);
      await client.performServiceRequestDepartmentAction(item.recordId, {
        expected_version: version,
        action,
        ...(action === 'RESOLVE' ? { result_summary: summary } : {}),
      });
      if (action === 'RESOLVE') {
        setResultDrafts(previous => ({ ...previous, [item.recordId]: '' }));
      }
      onToast?.(
        action === 'START'
          ? copyText('Đã tiếp nhận và bắt đầu xử lý yêu cầu cư dân.')
          : copyText('Đã gửi kết quả xử lý về CSKH để kiểm tra và đóng yêu cầu.'),
      );
      await loadRequests();
    } catch (error) {
      if (error?.name !== 'AbortError') {
        setErrorById(previous => ({
          ...previous,
          [item.recordId]: error?.message || copyText('Không thể cập nhật trạng thái yêu cầu.'),
        }));
      }
    } finally {
      setBusyById(previous => ({ ...previous, [item.recordId]: '' }));
    }
  };

  return (
    <section
      className="surface dept-routed-section"
      aria-label={copyText(meta.heading)}
      aria-busy={state.loading}
    >
      <div className="dept-routed-header">
        <div>
          <h2 style={{ display: 'inline-flex', alignItems: 'center', gap: 8 }}>
            <Icon size={18} aria-hidden="true" />
            <span>{copyText(meta.heading)}</span>
          </h2>
          <p>{copyText(meta.subtitle)}</p>
        </div>
        <div className="dept-routed-actions">
          <span className={`wf-dept-badge is-${department.toLowerCase()}`}>
            {activeCount == null ? copyText('Chưa xác định') : phrase('{0} đang mở', activeCount)}
          </span>
          <button
            type="button"
            className="button-secondary"
            disabled={state.loading}
            onClick={() => loadRequests(state.page)}
          >
            <RefreshCw size={15} aria-hidden="true" />
            {copyText('Tải lại yêu cầu')}
          </button>
        </div>
      </div>

      {state.loading && (
        <div className="request-state request-loading" role="status">
          <LoaderCircle className="request-spinner" size={18} aria-hidden="true" />
          {copyText('Đang tải yêu cầu cư dân được điều phối…')}
        </div>
      )}

      {!state.loading && state.error && (
        <div className="request-state request-error" role="alert">
          <AlertCircle size={18} aria-hidden="true" />
          <div>
            <strong>{copyText('Không tải được yêu cầu cư dân chuyển bộ phận')}</strong>
            <p>{state.error.message || copyText('Máy chủ chưa thể tải danh sách yêu cầu lúc này.')}</p>
          </div>
          <button type="button" className="button-secondary" onClick={() => loadRequests(state.page)}>
            <RefreshCw size={15} aria-hidden="true" />
            {copyText('Thử lại')}
          </button>
        </div>
      )}

      {!state.loading && !state.error && state.items.length === 0 && (
        <p className="dept-routed-meta">{copyText(meta.emptyText)}</p>
      )}

      {!state.loading && !state.error && showMore && (
        <div className="dept-routed-actions">
          <button type="button" className="button-secondary" aria-expanded={expanded} onClick={() => {
            if (expanded && state.page !== 1) loadRequests();
            setExpanded(!expanded);
          }}>
            {expanded ? copyText('Thu gọn') : copyText('Xem tất cả và lịch sử')}
          </button>
          {expanded && state.pages > 1 && <>
            <button type="button" className="button-secondary" disabled={state.page === 1}
              onClick={() => loadRequests(state.page - 1)}>{copyText('Trang trước')}</button>
            <span aria-live="polite">{phrase('Trang {0} / {1}', state.page, state.pages)}</span>
            <button type="button" className="button-secondary" disabled={state.page >= state.pages}
              onClick={() => loadRequests(state.page + 1)}>{copyText('Trang sau')}</button>
          </>}
        </div>
      )}

      {!state.loading && !state.error && visible.length > 0 && (
        <div className="dept-routed-grid">
          {visible.map(item => {
            const [badgeLabel, badgeTone] = departmentStatusBadge(item);
            const busyAction = busyById[item.recordId] || '';
            const cardError = errorById[item.recordId] || '';
            const canWorkItem = canAct && !item.isDuplicate && ACTIVE_STATUSES.has(item.apiStatus);
            const showStart = canWorkItem && item.routingStatus !== 'IN_PROGRESS';

            return (
              <article className="dept-routed-card" key={item.recordId}>
                <TranslatedRecord
                  client={client}
                  resourceType="SERVICE_REQUEST"
                  resourceId={item.recordId}
                  version={item.version || 1}
                  compact
                  original={{ title: item.title, description: '' }}
                >
                  {({ values, controls, isShowingTranslation }) => <>
                    <div className="dept-routed-card-top">
                      <div>
                        <p className="eyebrow" style={{ margin: 0 }}>
                          {item.id} · {item.location}
                        </p>
                        <h3>{values.title}</h3>
                      </div>
                      <div className="dept-routed-actions">
                        <span className={`status-badge status-${badgeTone}`}>{copyText(badgeLabel)}</span>
                        <span className={`status-badge status-${item.priority === 'URGENT' || item.priority === 'HIGH' ? 'rose' : 'blue'}`}>
                          {copyText(item.priorityLabel)}
                        </span>
                      </div>
                    </div>
                    {controls}
                    {isShowingTranslation && values.description && (
                      <p className="dept-routed-note">{values.description}</p>
                    )}
                  </>}
                </TranslatedRecord>

                <p className="dept-routed-meta">
                  <Clock size={13} aria-hidden="true" style={{ flexShrink: 0 }} />
                  <span style={item.isOverdue ? { color: 'var(--badge-rose-ink)', fontWeight: 700 } : undefined}>
                    {phrase('Hạn xử lý {0}', item.deadline)}
                    {item.isOverdue ? ` (${copyText('Quá hạn xử lý')})` : ''}
                  </span>
                  {item.routingAssigneeName ? <span>· {phrase('Phụ trách: {0}', item.routingAssigneeName)}</span> : null}
                </p>

                {item.routingNote && (
                  <p className="dept-routed-note">
                    <strong>{copyText('Ghi chú từ CSKH:')}</strong>
                    <span>{item.routingNote}</span>
                  </p>
                )}

                {item.routingReworkReason && (
                  <p
                    className="dept-routed-note"
                    style={{
                      borderColor: 'var(--badge-rose-line)',
                      background: 'var(--badge-rose-bg)',
                      color: 'var(--badge-rose-ink)',
                    }}
                  >
                    <strong>{copyText('CSKH yêu cầu xử lý lại:')}</strong>
                    <span>{item.routingReworkReason}</span>
                  </p>
                )}

                {item.routingResultSummary && !canWorkItem && (
                  <p className="dept-routed-note">
                    <CheckCircle2 size={14} aria-hidden="true" style={{ flexShrink: 0, color: 'var(--primary-vivid)' }} />
                    <strong>{copyText('Kết quả đã gửi CSKH:')}</strong>
                    <span>{item.routingResultSummary}</span>
                  </p>
                )}

                {cardError && (
                  <div className="request-state request-error" role="alert" style={{ padding: '8px 12px' }}>
                    <AlertCircle size={16} aria-hidden="true" />
                    <span>{cardError}</span>
                  </div>
                )}

                {department === 'CLEANING' && item.isRoutingAssignee && !item.isDuplicate
                  && ['IN_PROGRESS', 'RESOLVED'].includes(item.routingStatus) && Number.isInteger(item.version) && (
                  <CleaningEvidencePanel routedRequest key={item.recordId}
                    task={{ id: item.recordId, version: item.version, status: item.apiStatus }} client={client}
                    disabled={Boolean(busyAction)} setUploadBusy={uploading => setBusyById(previous => ({
                      ...previous, [item.recordId]: uploading ? 'UPLOAD' : '',
                    }))} />
                )}

                {canWorkItem && (
                  <div className="dept-routed-form">
                    <label>
                      <span className="dept-routed-meta">{copyText('Báo cáo kết quả xử lý')}</span>
                      <textarea
                        rows={2}
                        aria-label={phrase('Kết quả xử lý {0}', item.id)}
                        placeholder={copyText(meta.placeholder)}
                        value={resultDrafts[item.recordId] || ''}
                        onChange={event => setResultDrafts(previous => ({
                          ...previous,
                          [item.recordId]: event.target.value,
                        }))}
                      />
                    </label>
                    <div className="dept-routed-actions">
                      {showStart && (
                        <button
                          type="button"
                          className="button-secondary"
                          disabled={Boolean(busyAction)}
                          onClick={() => runAction(item, 'START')}
                        >
                          <Play size={15} aria-hidden="true" />
                          {busyAction === 'START' ? copyText('Đang tiếp nhận…') : copyText('Tiếp nhận & bắt đầu')}
                        </button>
                      )}
                      <button
                        type="button"
                        className="button-primary"
                        disabled={Boolean(busyAction) || (resultDrafts[item.recordId] || '').trim().length < 3}
                        onClick={() => runAction(item, 'RESOLVE')}
                      >
                        <Send size={15} aria-hidden="true" />
                        {busyAction === 'RESOLVE' ? copyText('Đang gửi kết quả…') : copyText('Gửi kết quả cho CSKH')}
                      </button>
                    </div>
                  </div>
                )}
              </article>
            );
          })}
        </div>
      )}
    </section>
  );
}
