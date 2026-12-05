import { messageLocale, codeLabel, formatNumber, message as copyText, phrase } from "../preferences/messages.js";
import React, { useCallback, useEffect, useId, useMemo, useRef, useState } from 'react';
import { ExecutiveBriefPanel } from './ExecutiveBriefPanel';
import {
  Activity,
  AlertCircle,
  AlertTriangle,
  ArrowRight,
  Calendar,
  Check,
  CheckCircle2,
  Clock,
  Coins,
  Copy,
  ExternalLink,
  GitBranch,
  History,
  Info,
  LoaderCircle,
  MapPin,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
  WifiOff,
  X,
} from 'lucide-react';

const formatTime = (value, timeZone) => {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? '—'
    : new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short', timeZone }).format(date);
};

const formatCurrencyVnd = amount => {
  if (typeof amount !== 'number') return '0 ₫';
  return new Intl.NumberFormat(messageLocale()).format(amount) + ' ₫';
};

const METRIC_CONFIG = {
  sla_overdue: {
    title: 'Yêu cầu CSKH quá hạn SLA',
    sourceStatus: 'Quá hạn xử lý',
    shortTitle: 'Quá hạn SLA',
    description: 'Yêu cầu dịch vụ quá hạn cam kết giải quyết tại mốc cutoff.',
    icon: Clock,
    colorClass: 'metric-sla',
    unit: 'vụ',
  },
  maintenance_due: {
    title: 'Bảo trì kỹ thuật đến hạn',
    sourceStatus: 'Đến hạn, chưa hoàn thành',
    shortTitle: 'Bảo trì đến hạn',
    description: 'Kế hoạch bảo trì máy phát, cơ điện chưa hoàn thành tại cutoff.',
    icon: Wrench,
    colorClass: 'metric-maintenance',
    unit: 'hạng mục',
  },
  cleaning_rework: {
    title: 'Vệ sinh cần làm lại (Rework)',
    sourceStatus: 'Cần làm lại',
    shortTitle: 'Vệ sinh làm lại',
    description: 'Ca vệ sinh có checklist không đạt yêu cầu (REWORK_REQUIRED).',
    icon: Sparkles,
    colorClass: 'metric-cleaning',
    unit: 'ca',
  },
  open_incidents: {
    title: 'Sự cố an ninh đang mở',
    sourceStatus: 'Chưa xử lý xong',
    shortTitle: 'Sự cố đang mở',
    description: 'Sự cố PCCC, an ninh chưa được đóng/giải quyết tại cutoff.',
    icon: ShieldAlert,
    colorClass: 'metric-security',
    unit: 'vụ',
  },
  ar_debt: {
    title: 'Tổng công nợ quá hạn (AR)',
    sourceStatus: 'Còn dư nợ',
    shortTitle: 'Công nợ quá hạn',
    description: 'Số dư nợ thực tế SUM(debit - credit) từ sổ cái ArLedgerEntry (INV-01).',
    icon: Coins,
    colorClass: 'metric-finance',
    unit: 'VND',
  },
};

const sourceStatus = {
  weekly_cleaning_task_rework: 'Cần làm lại',
  weekly_cleaning_request_rework: 'Được yêu cầu xử lý lại trong tuần',
  weekly_request_increase: 'Phát sinh trong kỳ báo cáo',
};

export function ExecutiveDashboardView({ account, client, onToast, onNavigate, onOpenRequest, initialAsOf, onAsOfChange }) {
  const isApiMode = Boolean(client?.getDashboard && client?.hasSession?.());
  const [asOf, setAsOf] = useState(() => initialAsOf || new Date().toISOString());
  const [customAsOf, setCustomAsOf] = useState('');
  const [dashboard, setDashboard] = useState(null);
  const [briefOptionsRevision, setBriefOptionsRevision] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);
  const [isOffline, setIsOffline] = useState(typeof navigator !== 'undefined' && !navigator.onLine);

  // Drill-down states
  const [drillDownOpen, setDrillDownOpen] = useState(false);
  const [activeMetric, setActiveMetric] = useState(null);
  const [drillDownSource, setDrillDownSource] = useState(null);
  const [drillDownData, setDrillDownData] = useState(null);
  const [drillDownLoading, setDrillDownLoading] = useState(false);
  const [drillDownError, setDrillDownError] = useState(null);

  // Audit timeline states
  const [auditOpen, setAuditOpen] = useState(false);
  const [auditCorrelationId, setAuditCorrelationId] = useState('');
  const [auditResource, setAuditResource] = useState(null);
  const [auditEvents, setAuditEvents] = useState([]);
  const [auditLoading, setAuditLoading] = useState(false);
  const [auditError, setAuditError] = useState(null);

  const errorRef = useRef(null);
  const drillDownDialogRef = useRef(null);
  const drillDownRequest = useRef(null);
  const auditDialogRef = useRef(null);
  const lastActiveElementRef = useRef(null);
  const auditLastActiveElementRef = useRef(null);
  const dashboardRequestRef = useRef(0);
  const auditSearchId = useId();

  useEffect(() => {
    onAsOfChange?.(asOf);
  }, [asOf, onAsOfChange]);

  const loadDashboard = useCallback(async cutoffToUse => {
    const requestId = dashboardRequestRef.current + 1;
    dashboardRequestRef.current = requestId;
    setLoading(true);
    setError(null);
    try {
      if (!isApiMode) {
        throw new Error('Chế độ API chưa sẵn sàng hoặc phiên đăng nhập không tồn tại.');
      }
      const data = await client.getDashboard({ asOf: cutoffToUse });
      if (requestId !== dashboardRequestRef.current) return;
      setDashboard(data);
      setIsOffline(false);
    } catch (err) {
      if (requestId !== dashboardRequestRef.current) return;
      // RULE: Do NOT silently fallback to mock data when in API mode!
      setError({
        message: err?.code === 'ERR-NETWORK'
          ? 'Mất kết nối tới máy chủ. Vui lòng kiểm tra đường truyền và thử lại.'
          : err?.message || 'Không thể tải dữ liệu điều hành từ máy chủ.',
        correlationId: err?.correlationId || '',
        code: err?.code || 'ERR-FETCH',
      });
      setDashboard(null);
      if (err?.code === 'ERR-NETWORK') setIsOffline(true);
    } finally {
      if (requestId === dashboardRequestRef.current) setLoading(false);
    }
  }, [client, isApiMode]);

  useEffect(() => {
    loadDashboard(asOf);
  }, [asOf, loadDashboard]);

  const refreshDashboard = () => {
    setBriefOptionsRevision(value => value + 1);
    loadDashboard(asOf);
  };

  useEffect(() => {
    const onOnline = () => setIsOffline(false);
    const onOffline = () => setIsOffline(true);
    window.addEventListener('online', onOnline);
    window.addEventListener('offline', onOffline);
    return () => {
      window.removeEventListener('online', onOnline);
      window.removeEventListener('offline', onOffline);
    };
  }, []);

  useEffect(() => {
    if (error) {
      errorRef.current?.focus();
    }
  }, [error]);

  // Handle Quick Presets
  const setNowAsOf = () => {
    const nowIso = new Date().toISOString();
    setAsOf(nowIso);
    setCustomAsOf('');
  };

  const setStartOfDayAsOf = () => {
    const now = new Date();
    now.setUTCHours(0, 0, 0, 0);
    const startIso = now.toISOString();
    setAsOf(startIso);
    setCustomAsOf('');
  };

  const handleApplyCustomAsOf = e => {
    e.preventDefault();
    if (!customAsOf.trim()) return;
    const parsed = new Date(customAsOf);
    if (Number.isNaN(parsed.valueOf())) {
      onToast?.('Định dạng thời gian không hợp lệ. Vui lòng thử lại.');
      return;
    }
    const isoString = parsed.toISOString();
    setAsOf(isoString);
  };

  // Open Drill-Down
  useEffect(() => () => drillDownRequest.current?.abort(), [client]);
  const handleOpenDrillDown = async (metricKey, source = { asOf }) => {
    drillDownRequest.current?.abort();
    const controller = new AbortController();
    drillDownRequest.current = controller;
    lastActiveElementRef.current = document.activeElement;
    setActiveMetric(metricKey);
    setDrillDownSource(source);
    setDrillDownOpen(true);
    setDrillDownLoading(true);
    setDrillDownError(null);
    setDrillDownData(null);
    try {
      const response = await client.getDashboardDrillDown(metricKey, {
        asOf: source.asOf, buildingId: source.buildingId, categoryId: source.categoryId, signal: controller.signal,
      });
      if (!controller.signal.aborted) setDrillDownData(response);
    } catch (err) {
      if (!controller.signal.aborted) setDrillDownError({
        message: err?.message || 'Không thể tải chi tiết bản ghi nguồn.',
        correlationId: err?.correlationId || '',
      });
    } finally {
      if (!controller.signal.aborted) setDrillDownLoading(false);
    }
  };

  const handleCloseDrillDown = () => {
    drillDownRequest.current?.abort();
    setDrillDownOpen(false);
    setActiveMetric(null);
    setDrillDownSource(null);
    setDrillDownData(null);
    lastActiveElementRef.current?.focus();
  };

  // Open Audit Timeline
  const handleOpenAudit = async ({ correlationId = '', resourceType, resourceId, cutoff = asOf } = {}) => {
    auditLastActiveElementRef.current = document.activeElement;
    setAuditCorrelationId(correlationId || '');
    setAuditResource(resourceId ? { resourceType, resourceId } : null);
    setAuditOpen(true);
    setAuditLoading(true);
    setAuditError(null);
    setAuditEvents([]);
    try {
      const response = await client.listAuditEvents({
        correlationId: correlationId || undefined,
        resourceType,
        resourceId,
        asOf: cutoff,
        limit: 50,
      });
      setAuditEvents(response.items || []);
    } catch (err) {
      setAuditError({
        message: err?.message || 'Không thể tải sự kiện kiểm toán.',
        correlationId: err?.correlationId || '',
      });
    } finally {
      setAuditLoading(false);
    }
  };

  const handleCloseAudit = () => {
    setAuditOpen(false);
    setAuditEvents([]);
    auditLastActiveElementRef.current?.focus();
  };

  useEffect(() => {
    if (drillDownOpen) drillDownDialogRef.current?.focus();
  }, [drillDownOpen]);

  useEffect(() => {
    if (auditOpen) auditDialogRef.current?.focus();
  }, [auditOpen]);

  // Keyboard accessibility: ESC to close modals
  useEffect(() => {
    const handleKeyDown = e => {
      if (e.key === 'Escape') {
        if (auditOpen) {
          handleCloseAudit();
        } else if (drillDownOpen) {
          handleCloseDrillDown();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [auditOpen, drillDownOpen]);

  return (
    <div className="desktop-page executive-dashboard">
      {/* Scope & Control Toolbar */}
      <section className="surface executive-scope-banner" aria-label={copyText("Phạm vi điều hành và mốc thời gian")}>
        <div className="scope-info-group">
          <div className="scope-icon-wrap">
            <Activity size={24} aria-hidden="true" />
          </div>
          <div>
            <span className="scope-eyebrow">{copyText("Bảng điều hành")}</span>
            <h1 className="scope-site-title">{account.site}</h1>
          </div>
        </div>

        <div className="cutoff-toolbar">
          <div className="cutoff-indicator">
            <Calendar size={16} aria-hidden="true" />
            <span>{copyText("Dữ liệu tính đến: ")}<strong>{formatTime(asOf)}</strong></span>
            <span className="cutoff-iso-badge" title={asOf}>UTC</span>
          </div>

          <div className="cutoff-actions">
            <button
              type="button"
              className="button-secondary btn-sm"
              onClick={setNowAsOf}
              disabled={loading}
              title={copyText("Xem dữ liệu tính đến thời điểm hiện tại")}
            >{copyText("Hiện tại ")}</button>
            <button
              type="button"
              className="button-secondary btn-sm"
              onClick={setStartOfDayAsOf}
              disabled={loading}
              title={copyText("Lấy mốc 00:00:00 UTC đầu ngày")}
            >{copyText("Đầu ngày UTC ")}</button>
            <button
              type="button"
              className="button-primary btn-sm"
              onClick={refreshDashboard}
              disabled={loading}
              title={copyText("Tải lại dữ liệu theo thời điểm đã chọn")}
            >
              <RefreshCw size={14} className={loading ? 'request-spinner' : ''} aria-hidden="true" />{copyText("Làm mới ")}</button>
          </div>
        </div>
      </section>

      {isOffline && (
        <div className="surface request-state request-error" role="alert">
          <WifiOff size={24} aria-hidden="true" />
          <div>
            <strong>{copyText("Đang ngoại tuyến")}</strong>
            <p>{copyText("Không thể xác nhận KPI mới từ máy chủ. Dữ liệu cũ không được hiển thị như một snapshot hiện tại.")}</p>
          </div>
          <button type="button" className="button-secondary" onClick={refreshDashboard} disabled={loading}>
            <RefreshCw size={14} aria-hidden="true" />{copyText("Kiểm tra lại ")}</button>
        </div>
      )}

      {/* Error state: RULE: NO SILENT FALLBACK TO MOCK */}
      {error && (
        <div ref={errorRef} className="surface request-state request-error" role="alert" tabIndex={-1}>
          <AlertCircle size={28} aria-hidden="true" />
          <div className="error-body">
            <strong>{copyText("Không thể tải bảng điều hành KPI")}</strong>
            <p>{copyText(error.message)}</p>
            {error.correlationId && (
              <span className="helper-text">{copyText("Mã đối chiếu: ")}<code>{error.correlationId}</code></span>
            )}
          </div>
          <button type="button" className="button-secondary" onClick={refreshDashboard}>
            <RefreshCw size={14} aria-hidden="true" />{copyText("Thử lại ")}</button>
        </div>
      )}

      {/* Loading state */}
      {loading && !error && (
        <div className="surface request-state request-loading" role="status" aria-busy="true">
          <LoaderCircle size={28} className="request-spinner" aria-hidden="true" />
          <span>{copyText("Đang tải số liệu tính đến ")}{formatTime(asOf)}…</span>
        </div>
      )}

      {!loading && !error && dashboard && (
        <section className="kpi-grid" aria-label={copyText("5 Chỉ số điều hành cốt lõi")}>
          {Object.entries(METRIC_CONFIG).map(([key, config]) => {
            const Icon = config.icon;
            const isDebt = key === 'ar_debt';
            const rawValue = isDebt
              ? (dashboard.ar_debt_vnd || 0)
              : key === 'open_incidents'
                ? (dashboard.open_incident_count || 0)
                : (dashboard[`${key}_count`] || 0);
            const displayValue = isDebt ? formatCurrencyVnd(rawValue) : rawValue;
            const isWarning = rawValue > 0;

            return (
              <button
                type="button"
                key={key}
                className={`kpi-card surface ${config.colorClass} ${isWarning ? 'is-alert' : 'is-clear'}`}
                onClick={() => handleOpenDrillDown(key)}
                aria-haspopup="dialog"
                aria-label={phrase("{0}: {1}. Nhấn để xem bản ghi nguồn.", config.title, displayValue)}
              >
                <div className="kpi-card-header">
                  <div className="kpi-icon-box">
                    <Icon size={20} aria-hidden="true" />
                  </div>
                  <span className={`kpi-status-tag ${isWarning ? 'status-rose' : 'status-emerald'}`}>
                    {isWarning ? copyText("Cần chú ý") : copyText("Đạt chuẩn")}
                  </span>
                </div>

                <div className="kpi-value-wrap">
                  <span className="kpi-number">{displayValue}</span>
                  {!isDebt && <span className="kpi-unit">{config.unit}</span>}
                </div>

                <h2 className="kpi-title">{config.title}</h2>
                <p className="kpi-desc">{copyText(config.description)}</p>

                <div className="kpi-footer">
                  <span className="kpi-link-text">{copyText("Đối soát bản ghi nguồn ")}<ArrowRight size={14} aria-hidden="true" />
                  </span>
                </div>
              </button>
            );
          })}
        </section>
      )}

      {isApiMode && client.getExecutiveBriefOptions && <ExecutiveBriefPanel client={client}
        onOpenSource={handleOpenDrillDown} optionsRevision={briefOptionsRevision} />}

      {/* Quick Navigation Footer */}
      <div className="dashboard-quick-footer surface">
        <div className="audit-entry-callout">
          <History size={20} aria-hidden="true" />
          <div>
            <strong>{copyText("Truy vết sự kiện kiểm toán (Audit Explorer)")}</strong>
            <p>{copyText("Tra cứu nguồn gốc, dòng thời gian và actor thay đổi dữ liệu theo Correlation ID.")}</p>
          </div>
        </div>
        <button
          type="button"
          className="button-secondary"
          onClick={() => handleOpenAudit()}
        >
          <Search size={14} aria-hidden="true" />{copyText("Mở Audit Explorer ")}</button>
      </div>

      {/* Drill-down Dialog Modal */}
      {drillDownOpen && (
        <div
          className="dialog-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="drilldown-title"
          onClick={e => { if (e.target === e.currentTarget) handleCloseDrillDown(); }}
        >
          <div ref={drillDownDialogRef} className="surface drilldown-dialog" tabIndex={-1}>
            <div className="drilldown-header">
              <div>
                <span className="dialog-eyebrow">{copyText("Đối soát bản ghi nguồn")}</span>
                <h2 id="drilldown-title">
                  {copyText(drillDownSource?.title || METRIC_CONFIG[activeMetric]?.title || "Chi tiết bản ghi")}
                </h2>
                {drillDownSource?.buildingName && <p>{drillDownSource.buildingName}</p>}
                <p className="dialog-cutoff-note">{copyText("Dữ liệu tính đến ")}<strong>
                  {formatTime(drillDownSource?.asOf, drillDownSource?.buildingId ? 'Asia/Ho_Chi_Minh' : undefined)}
                </strong>.
                </p>
              </div>
              <button
                type="button"
                className="button-text dialog-close-btn"
                onClick={handleCloseDrillDown}
                aria-label={copyText("Đóng bảng chi tiết")}
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>

            <div className="drilldown-content">
              {drillDownLoading && (
                <div className="request-state request-loading" role="status" aria-busy="true">
                  <LoaderCircle size={24} className="request-spinner" aria-hidden="true" />
                  <span>{copyText("Đang tải các bản ghi nguồn cấu thành chỉ số…")}</span>
                </div>
              )}

              {drillDownError && (
                <div className="surface request-state request-error" role="alert">
                  <AlertCircle size={24} aria-hidden="true" />
                  <div>
                    <strong>{copyText("Lỗi tải bản ghi đối soát")}</strong>
                    <p>{copyText(drillDownError.message)}</p>
                    {drillDownError.correlationId && (
                      <span className="helper-text">{phrase("Mã đối chiếu: {0}", drillDownError.correlationId)}</span>
                    )}
                  </div>
                </div>
              )}

              {!drillDownLoading && !drillDownError && drillDownData && (
                <>
                  <div className="drilldown-summary-strip">
                    <span>{copyText("Tổng số bản ghi đối soát: ")}<strong>{drillDownData.items.length}</strong></span>
                    {activeMetric === 'sla_overdue_rate' && <span>{phrase('{0} trên {1} phản ánh đang mở quá hạn',
                      drillDownData.numerator, drillDownData.denominator)}</span>}
                    {activeMetric === 'weekly_debt_recovery' && <span>{phrase('Đã thu {0} trên {1} đồng cần thu',
                      formatNumber(BigInt(drillDownData.numerator)), formatNumber(BigInt(drillDownData.denominator)))}</span>}
                    {activeMetric === 'ar_debt' && (
                      <span>{phrase("Tổng công nợ cộng gộp:{0} ", ' ')}<strong>
                          {formatCurrencyVnd(drillDownData.items.reduce((acc, cur) => acc + (cur.amount_vnd || 0), 0))}
                        </strong>
                      </span>
                    )}
                  </div>

                  <div className="table-wrapper">
                    <table className="data-table drilldown-table">
                      <thead>
                        <tr>
                          <th>{copyText("Mã tham chiếu")}</th>
                          <th>{copyText("Tiêu đề / Nội dung")}</th>
                          <th>{copyText("Loại tài nguyên")}</th>
                          <th>{copyText("Tình trạng tại mốc báo cáo")}</th>
                          <th>{copyText("Thời điểm mốc")}</th>
                          {['ar_debt', 'weekly_debt_recovery'].includes(activeMetric) && <th>{copyText(activeMetric === 'ar_debt' ? 'Số nợ (VND)' : 'Đã thu (đồng)')}</th>}
                          <th>{copyText("Hành động")}</th>
                        </tr>
                      </thead>
                      <tbody>
                        {drillDownData.items.map(item => (
                          <tr key={`${item.resource_type}-${item.resource_id}`}>
                            <td>
                              <strong>{item.reference}</strong>
                            </td>
                            <td>
                              <span>{item.title}</span>
                            </td>
                            <td>
                              <span className="resource-pill">{item.resource_type}</span>
                            </td>
                            <td>
                              <span className="status-badge status-blue">
                                {activeMetric === 'sla_overdue_rate' ? copyText(item.status === 'OVERDUE' ? 'Quá hạn' : 'Trong hạn')
                                  : activeMetric === 'weekly_high_incidents' ? copyText(item.status === 'CRITICAL' ? 'Khẩn cấp' : 'Mức cao')
                                  : activeMetric === 'weekly_debt_recovery' ? copyText('Có công nợ cần thu')
                                  : copyText(sourceStatus[activeMetric] || METRIC_CONFIG[activeMetric]?.sourceStatus) || '—'}
                              </span>
                            </td>
                            <td>
                              <span>{formatTime(item.occurred_at, drillDownSource?.buildingId ? 'Asia/Ho_Chi_Minh' : undefined)}</span>
                            </td>
                            {['ar_debt', 'weekly_debt_recovery'].includes(activeMetric) && (
                              <td>
                                <strong className="debt-amount">
                                  {formatCurrencyVnd(item.amount_vnd || 0)}
                                </strong>
                              </td>
                            )}
                            <td>
                              <div className="tasks-row-actions">
                                {activeMetric === 'weekly_cleaning_task_rework' && item.resource_type === 'CleaningTask' && onNavigate && (
                                  <button type="button" className="button-text btn-xs" onClick={() => {
                                    handleCloseDrillDown();
                                    onNavigate('cleaning', item.resource_id);
                                  }}>{copyText('Mở công việc Vệ sinh')}</button>
                                )}
                                {item.resource_type === 'ServiceRequest' && onOpenRequest && (
                                  <button
                                    type="button"
                                    className="button-text btn-xs"
                                    onClick={() => {
                                      handleCloseDrillDown();
                                      onOpenRequest({
                                        recordId: item.resource_id,
                                        id: item.reference,
                                        title: item.title,
                                      });
                                    }}
                                    aria-label={copyText("Xem biểu đồ luồng của yêu cầu này")}
                                    title={copyText("Xem biểu đồ luồng")}
                                  >
                                    <GitBranch size={13} aria-hidden="true" />{copyText("Luồng")}
                                  </button>
                                )}
                                <button
                                  type="button"
                                  className="button-text btn-xs"
                                  onClick={() => handleOpenAudit({
                                    resourceType: item.resource_type,
                                    resourceId: item.resource_id,
                                    cutoff: drillDownSource?.asOf,
                                  })}
                                  aria-label={copyText("Xem lịch sử thay đổi của tài nguyên này")}
                                  title={copyText("Xem lịch sử thay đổi của tài nguyên này")}
                                >
                                  <History size={13} aria-hidden="true" />{copyText("Audit ")}</button>
                              </div>
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>

                    {drillDownData.items.length === 0 && (
                      <div className="empty-state">
                        <CheckCircle2 size={36} className="text-emerald" aria-hidden="true" />
                        <h3>{copyText("Không có bản ghi tồn đọng")}</h3>
                        <p>{copyText("Toàn bộ mục trong danh mục này đều đạt chuẩn tại mốc cutoff ")}
                          {formatTime(drillDownSource?.asOf, drillDownSource?.buildingId ? 'Asia/Ho_Chi_Minh' : undefined)}.</p>
                      </div>
                    )}
                  </div>
                </>
              )}
            </div>

            <div className="drilldown-footer">
              <span className="helper-text">{copyText("Nhấn Esc hoặc bấm nút Đóng để quay lại Dashboard")}</span>
              <button type="button" className="button-secondary" onClick={handleCloseDrillDown}>{copyText("Đóng ")}</button>
            </div>
          </div>
        </div>
      )}

      {/* Audit Explorer Dialog Modal */}
      {auditOpen && (
        <div
          className="dialog-backdrop"
          role="dialog"
          aria-modal="true"
          aria-labelledby="audit-title"
          onClick={e => { if (e.target === e.currentTarget) handleCloseAudit(); }}
        >
          <div ref={auditDialogRef} className="surface audit-dialog" tabIndex={-1}>
            <div className="audit-header">
              <div>
                <span className="dialog-eyebrow">{copyText("DÒNG THỜI GIAN & ĐỐI SOÁT GIAO DỊCH")}</span>
                <h2 id="audit-title">{copyText("Nhật ký kiểm toán (Audit Explorer)")}</h2>
                <p className="dialog-cutoff-note">{copyText("Truy vết minh bạch từng thay đổi và lệnh nghiệp vụ theo chuẩn bảo mật SEC-04. ")}</p>
              </div>
              <button
                type="button"
                className="button-text dialog-close-btn"
                onClick={handleCloseAudit}
                aria-label={copyText("Đóng cửa sổ kiểm toán")}
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>

            <div className="audit-filter-bar">
              <div className="search-input-wrap">
                <Search size={16} aria-hidden="true" />
                <label className="sr-only" htmlFor={auditSearchId}>{copyText("Lọc Audit Explorer theo Correlation ID")}</label>
                <input
                  id={auditSearchId}
                  type="text"
                  placeholder={copyText("Lọc theo Correlation ID (UUID)…")}
                  value={auditCorrelationId}
                  onChange={e => setAuditCorrelationId(e.target.value)}
                  className="input-search"
                />
              </div>
              <button
                type="button"
                className="button-primary btn-sm"
                onClick={() => handleOpenAudit({ correlationId: auditCorrelationId.trim() })}
                disabled={auditLoading}
              >{copyText("Tìm kiếm ")}</button>
            </div>

            {auditResource && (
              <p className="helper-text">{copyText("Đang truy vết tài nguyên: ")}<code>{auditResource.resourceType}</code> · <code>{auditResource.resourceId}</code>
              </p>
            )}

            <div className="audit-content">
              {auditLoading && (
                <div className="request-state request-loading" role="status" aria-busy="true">
                  <LoaderCircle size={24} className="request-spinner" aria-hidden="true" />
                  <span>{copyText("Đang tải chuỗi sự kiện kiểm toán…")}</span>
                </div>
              )}

              {auditError && (
                <div className="surface request-state request-error" role="alert">
                  <AlertCircle size={24} aria-hidden="true" />
                  <div>
                    <strong>{copyText("Không thể tải sự kiện audit")}</strong>
                    <p>{copyText(auditError.message)}</p>
                    {auditError.correlationId && (
                      <span className="helper-text">{phrase("Mã đối chiếu: {0}", auditError.correlationId)}</span>
                    )}
                  </div>
                </div>
              )}

              {!auditLoading && !auditError && (
                <div className="audit-timeline-stream">
                  {auditEvents.map(event => (
                    <div key={event.id} className="audit-timeline-card">
                      <div className="timeline-badge-column">
                        <span className="timeline-dot" />
                        <span className="timeline-line" />
                      </div>
                      <div className="timeline-card-content surface">
                        <div className="timeline-card-head">
                          <div className="timeline-action-group">
                            <strong className="timeline-event-type">{codeLabel(event.event_type)}</strong>
                            <span className="timeline-action-tag">{codeLabel(event.action)}</span>
                          </div>
                          <span className="timeline-time">{formatTime(event.created_at)}</span>
                        </div>

                        <div className="timeline-meta-row">
                          <span>{copyText("Tài nguyên: ")}<code>{event.resource_type}</code></span>
                          <span>{copyText("ID: ")}<code>{event.resource_id?.slice?.(0, 8)}…</code></span>
                          {event.actor_account_id && (
                            <span>{copyText("Actor: ")}<code>{event.actor_account_id?.slice?.(0, 8)}…</code></span>
                          )}
                        </div>

                        <div className="timeline-corr-row">
                          <span className="corr-label">{copyText("Correlation ID:")}</span>
                          <code>{event.correlation_id}</code>
                          <button
                            type="button"
                            className="button-text btn-copy"
                            onClick={() => {
                              navigator.clipboard?.writeText?.(event.correlation_id);
                              onToast?.('Đã sao chép Correlation ID.');
                            }}
                            title={copyText("Sao chép Correlation ID")}
                          >
                            <Copy size={12} aria-hidden="true" />
                          </button>
                        </div>

                        {event.reason && (
                          <div className="timeline-reason">
                            <span>{phrase("Lý do: {0}", event.reason)}</span>
                          </div>
                        )}
                      </div>
                    </div>
                  ))}

                  {auditEvents.length === 0 && (
                    <div className="empty-state">
                      <History size={36} aria-hidden="true" />
                      <h3>{copyText("Không tìm thấy sự kiện kiểm toán")}</h3>
                      <p>{copyText("Chưa có sự kiện nào phù hợp với bộ lọc Correlation ID hiện tại.")}</p>
                    </div>
                  )}
                </div>
              )}
            </div>

            <div className="audit-footer">
              <span className="helper-text">{copyText("Nhấn Esc hoặc bấm nút Đóng để quay lại")}</span>
              <button type="button" className="button-secondary" onClick={handleCloseAudit}>{copyText("Đóng ")}</button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
