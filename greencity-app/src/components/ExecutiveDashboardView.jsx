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
  Headphones,
  History,
  Info,
  LoaderCircle,
  MapPin,
  MessageSquare,
  PhoneMissed,
  RefreshCw,
  Search,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Star,
  Wrench,
  WifiOff,
  X,
} from 'lucide-react';

const VN_TIMEZONE = 'Asia/Ho_Chi_Minh';

const formatTime = (value, timeZone = VN_TIMEZONE) => {
  if (!value) return '—';
  const date = new Date(value);
  return Number.isNaN(date.valueOf())
    ? '—'
    : new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short', timeZone }).format(date);
};

const startOfVietnamDayIso = (reference = new Date()) => {
  const parts = new Intl.DateTimeFormat('en-CA', {
    timeZone: VN_TIMEZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
  }).formatToParts(reference);
  const pick = type => parts.find(part => part.type === type)?.value;
  return new Date(`${pick('year')}-${pick('month')}-${pick('day')}T00:00:00+07:00`).toISOString();
};

const formatCurrencyVnd = amount => {
  if (typeof amount !== 'number') return '0\u00A0₫';
  return `${new Intl.NumberFormat(messageLocale()).format(amount)}\u00A0₫`;
};

const formatShortDay = value => {
  if (!value) return '';
  const parsed = new Date(`${value}T00:00:00+07:00`);
  if (Number.isNaN(parsed.valueOf())) return String(value);
  return new Intl.DateTimeFormat(messageLocale(), {
    day: '2-digit',
    month: '2-digit',
    timeZone: VN_TIMEZONE,
  }).format(parsed);
};

const TREND_SERIES = [
  { key: 'requests_opened', label: 'Phản ánh phát sinh', className: 'is-opened' },
  { key: 'requests_resolved', label: 'Phản ánh đã giải quyết', className: 'is-resolved' },
  { key: 'incidents_opened', label: 'Sự cố mở mới', className: 'is-incident' },
  { key: 'cleaning_reworks', label: 'Ca vệ sinh làm lại', className: 'is-rework' },
];

const METRIC_CONFIG = {
  sla_overdue: {
    title: 'Phản ánh quá hạn xử lý',
    sourceStatus: 'Quá hạn xử lý',
    shortTitle: 'Quá hạn xử lý',
    description: 'Phản ánh cư dân đang mở đã vượt thời hạn cam kết xử lý.',
    formulaNote: 'Đếm yêu cầu dịch vụ đang mở tại mốc báo cáo có hạn xử lý cam kết (đã trừ thời gian tạm dừng hợp lệ) nhỏ hơn hoặc bằng mốc chọn.',
    icon: Clock,
    colorClass: 'metric-sla',
    unit: 'vụ',
  },
  maintenance_due: {
    title: 'Bảo trì kỹ thuật đến hạn',
    sourceStatus: 'Đến hạn, chưa hoàn thành',
    shortTitle: 'Bảo trì đến hạn',
    description: 'Hạng mục bảo trì định kỳ kỹ thuật đã tới lịch nhưng chưa nghiệm thu.',
    formulaNote: 'Đếm lượt bảo trì định kỳ có hạn thực hiện nhỏ hơn hoặc bằng mốc báo cáo và chưa ghi nhận hoàn tất tại mốc đó.',
    icon: Wrench,
    colorClass: 'metric-maintenance',
    unit: 'hạng mục',
  },
  cleaning_rework: {
    title: 'Vệ sinh cần làm lại',
    sourceStatus: 'Cần làm lại',
    shortTitle: 'Vệ sinh làm lại',
    description: 'Ca vệ sinh kiểm tra chưa đạt chuẩn, đang chờ thực hiện lại.',
    formulaNote: 'Đếm công việc vệ sinh theo ca đã kiểm tra và chuyển trạng thái yêu cầu làm lại trước hoặc tại mốc báo cáo.',
    icon: Sparkles,
    colorClass: 'metric-cleaning',
    unit: 'ca',
  },
  open_incidents: {
    title: 'Sự cố an ninh đang mở',
    sourceStatus: 'Chưa xử lý xong',
    shortTitle: 'Sự cố đang mở',
    description: 'Sự cố an ninh, PCCC đang xử lý và chưa đóng hồ sơ.',
    formulaNote: 'Đếm sự cố an ninh/PCCC phát sinh trước hoặc tại mốc báo cáo chưa có thời điểm giải quyết hoặc đóng hồ sơ.',
    icon: ShieldAlert,
    colorClass: 'metric-security',
    unit: 'vụ',
  },
  ar_debt: {
    title: 'Tổng dư nợ phải thu',
    sourceStatus: 'Còn dư nợ',
    shortTitle: 'Dư nợ phải thu',
    description: 'Tổng số dư phải thu trên sổ công nợ (gồm cả khoản trong hạn và quá hạn).',
    formulaNote: 'Tổng chênh lệch phát sinh nợ trừ phát sinh có theo từng tài khoản phí tính đến mốc báo cáo; phần hóa đơn quá hạn được tách riêng theo ngày đến hạn hóa đơn.',
    icon: Coins,
    colorClass: 'metric-finance',
    unit: 'VND',
  },
};

const EXTRA_DRILLDOWN_TITLES = {
  ar_overdue: 'Hóa đơn quá hạn thanh toán',
};

const sourceStatus = {
  weekly_cleaning_task_rework: 'Cần làm lại',
  weekly_cleaning_request_rework: 'Được yêu cầu xử lý lại trong tuần',
  weekly_request_increase: 'Phát sinh trong kỳ báo cáo',
  ar_overdue: 'Đã quá hạn thanh toán',
};

export function ExecutiveDashboardView({ account, client, onToast, onNavigate, onOpenRequest, initialAsOf, onAsOfChange }) {
  const isApiMode = Boolean(client?.getDashboard && client?.hasSession?.());
  const [asOf, setAsOf] = useState(() => initialAsOf || new Date().toISOString());
  const [selectedBuildingId, setSelectedBuildingId] = useState('');
  const [knownBuildings, setKnownBuildings] = useState([]);
  const [lastLoadedAt, setLastLoadedAt] = useState(null);
  const [lastConfirmedMeta, setLastConfirmedMeta] = useState(null);
  const [customAsOf, setCustomAsOf] = useState('');
  const [hiddenTrendKeys, setHiddenTrendKeys] = useState([]);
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
  const [drillDownPage, setDrillDownPage] = useState(1);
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
  const customPickerRef = useRef(null);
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

  const loadDashboard = useCallback(async (cutoffToUse, buildingToUse = selectedBuildingId) => {
    const requestId = dashboardRequestRef.current + 1;
    dashboardRequestRef.current = requestId;
    setLoading(true);
    setError(null);
    try {
      if (!isApiMode) {
        throw new Error('Kết nối hệ thống chưa sẵn sàng hoặc phiên đăng nhập đã hết hạn.');
      }
      const data = await client.getDashboard({
        asOf: cutoffToUse,
        buildingId: buildingToUse || undefined,
        includeContext: true,
      });
      if (requestId !== dashboardRequestRef.current) return;
      setDashboard(data);
      if (Array.isArray(data.buildings) && data.buildings.length) {
        setKnownBuildings(data.buildings);
      }
      const loadedIso = new Date().toISOString();
      setLastLoadedAt(loadedIso);
      setLastConfirmedMeta({ asOf: data.as_of || cutoffToUse, loadedAt: loadedIso });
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
  }, [client, isApiMode, selectedBuildingId]);

  useEffect(() => {
    loadDashboard(asOf, selectedBuildingId);
  }, [asOf, selectedBuildingId, loadDashboard]);

  const refreshDashboard = () => {
    setBriefOptionsRevision(value => value + 1);
    loadDashboard(asOf, selectedBuildingId);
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
    setAsOf(startOfVietnamDayIso(new Date()));
    setCustomAsOf('');
  };

  const handleApplyCustomAsOf = e => {
    e.preventDefault();
    const raw = customAsOf.trim();
    if (!raw) return;
    const normalized = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$/.test(raw)
      ? `${raw}:00+07:00`
      : (/^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}$/.test(raw) ? `${raw}+07:00` : raw);
    const parsed = new Date(normalized);
    if (Number.isNaN(parsed.valueOf())) {
      onToast?.('Định dạng thời gian không hợp lệ. Vui lòng thử lại.');
      return;
    }
    setAsOf(parsed.toISOString());
    customPickerRef.current?.removeAttribute('open');
  };

  const trendSummary = useMemo(() => {
    const points = Array.isArray(dashboard?.trend) ? dashboard.trend : [];
    if (!points.length) return null;
    const activeSeries = TREND_SERIES.filter(series => !hiddenTrendKeys.includes(series.key));
    const effectiveSeries = activeSeries.length ? activeSeries : TREND_SERIES;
    let maxDaily = 1;
    const totals = {
      requests_opened: 0,
      requests_resolved: 0,
      incidents_opened: 0,
      cleaning_reworks: 0,
    };
    for (const point of points) {
      for (const series of TREND_SERIES) {
        const val = Number(point[series.key] || 0);
        totals[series.key] += val;
      }
      for (const series of effectiveSeries) {
        const val = Number(point[series.key] || 0);
        if (val > maxDaily) maxDaily = val;
      }
    }
    return { points, maxDaily, totals, visibleSeries: effectiveSeries };
  }, [dashboard?.trend, hiddenTrendKeys]);

  const toggleTrendSeries = key => {
    setHiddenTrendKeys(previous => {
      if (previous.includes(key)) return previous.filter(item => item !== key);
      if (previous.length >= TREND_SERIES.length - 1) return [];
      return [...previous, key];
    });
  };

  // Open Drill-Down
  useEffect(() => () => drillDownRequest.current?.abort(), [client]);
  const handleOpenDrillDown = async (
    metricKey,
    source = {
      asOf,
      buildingId: selectedBuildingId || undefined,
      buildingName: knownBuildings.find(item => item.id === selectedBuildingId)?.name,
    },
    requestedPage = 1,
  ) => {
    drillDownRequest.current?.abort();
    const controller = new AbortController();
    drillDownRequest.current = controller;
    if (!drillDownOpen) lastActiveElementRef.current = document.activeElement;
    setActiveMetric(metricKey);
    setDrillDownSource(source);
    setDrillDownPage(requestedPage);
    setDrillDownOpen(true);
    setDrillDownLoading(true);
    setDrillDownError(null);
    setDrillDownData(null);
    try {
      const response = await client.getDashboardDrillDown(metricKey, {
        asOf: source.asOf,
        buildingId: source.buildingId,
        categoryId: source.categoryId,
        page: requestedPage > 1 ? requestedPage : undefined,
        signal: controller.signal,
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
          {knownBuildings.length > 0 && (
            <label className="cutoff-scope-select">
              <span>{copyText('Phạm vi')}</span>
              <select
                aria-label={copyText('Phạm vi tòa nhà điều hành')}
                value={selectedBuildingId}
                onChange={event => setSelectedBuildingId(event.target.value)}
                disabled={loading}
              >
                <option value="">{copyText('Toàn khu đô thị')}</option>
                {knownBuildings.map(item => (
                  <option key={item.id} value={item.id}>{item.code} · {item.name}</option>
                ))}
              </select>
            </label>
          )}
          <div className="cutoff-indicator">
            <Calendar size={16} aria-hidden="true" />
            <span>{copyText("Dữ liệu tính đến: ")}<strong>{formatTime(dashboard?.as_of || asOf)}</strong></span>
            <span className="cutoff-iso-badge" title={asOf}>Giờ VN (GMT+7)</span>
            {lastLoadedAt && !loading && (
              <span className="cutoff-loaded-note">
                · {copyText('Tải thành công lúc')} {formatTime(lastLoadedAt)}
              </span>
            )}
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
              title={copyText("Lấy mốc 00:00 đầu ngày theo giờ Việt Nam (GMT+7)")}
            >{copyText("Đầu ngày (GMT+7)")}</button>
            <details ref={customPickerRef} className="cutoff-custom-picker">
              <summary className="button-secondary btn-sm">
                {copyText('Chọn mốc khác')}
              </summary>
              <form className="cutoff-custom-popover surface" onSubmit={handleApplyCustomAsOf}>
                <label className="cutoff-custom-label">
                  <span>{copyText('Mốc thời gian tùy chỉnh (GMT+7)')}</span>
                  <input
                    type="datetime-local"
                    aria-label={copyText('Mốc thời gian tùy chỉnh (GMT+7)')}
                    value={customAsOf}
                    onChange={event => setCustomAsOf(event.target.value)}
                  />
                </label>
                <button type="submit" className="button-primary btn-sm" disabled={!customAsOf.trim() || loading}>
                  {copyText('Áp dụng')}
                </button>
              </form>
            </details>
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
            <p>{copyText("Chưa cập nhật được chỉ số mới từ máy chủ. Số liệu cũ được tạm ẩn để tránh nhầm lẫn.")}</p>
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
            {lastConfirmedMeta && (
              <p className="helper-text">
                {phrase(
                  'Lần xác nhận gần nhất lúc {0} (mốc {1}) — thẻ KPI tạm ẩn để tránh nhầm với số liệu hiện tại.',
                  formatTime(lastConfirmedMeta.loadedAt),
                  formatTime(lastConfirmedMeta.asOf),
                )}
              </p>
            )}
            {error.correlationId && (
              <span className="helper-text">{copyText("Mã đối chiếu: ")}<code>{error.correlationId}</code></span>
            )}
          </div>
          <button type="button" className="button-secondary" onClick={refreshDashboard}>
            <RefreshCw size={14} aria-hidden="true" />{copyText("Thử lại ")}</button>
        </div>
      )}

      {/* Loading state: 5-card skeleton matching KPI grid dimensions */}
      {loading && !error && (
        <section
          className="kpi-skeleton-section"
          role="status"
          aria-busy="true"
          aria-label={copyText('Đang tải 5 chỉ số điều hành')}
        >
          <div className="kpi-skeleton-caption">
            <LoaderCircle size={18} className="request-spinner" aria-hidden="true" />
            <span>{copyText("Đang tải số liệu tính đến ")}{formatTime(asOf)}…</span>
          </div>
          <div className="kpi-skeleton-grid" aria-hidden="true">
            {Object.keys(METRIC_CONFIG).map(key => (
              <div key={key} className="kpi-skeleton-card surface">
                <div className="kpi-skeleton-row">
                  <span className="kpi-skeleton-block is-icon" />
                  <span className="kpi-skeleton-block is-pill" />
                </div>
                <span className="kpi-skeleton-block is-number" />
                <span className="kpi-skeleton-block is-title" />
                <span className="kpi-skeleton-block is-desc" />
                <span className="kpi-skeleton-block is-footer" />
              </div>
            ))}
          </div>
        </section>
      )}

      {!loading && !error && dashboard && (
        <section className="kpi-grid" aria-label={copyText("5 Chỉ số điều hành cốt lõi")}>
          {Object.entries(METRIC_CONFIG).map(([key, config]) => {
            const Icon = config.icon;
            const isDebt = key === 'ar_debt';
            const fieldName = isDebt ? 'ar_debt_vnd' : key === 'open_incidents' ? 'open_incident_count' : `${key}_count`;
            const rawValue = dashboard[fieldName] || 0;
            const prevValue = dashboard.previous?.[fieldName];
            const delta = typeof prevValue === 'number' ? rawValue - prevValue : null;
            const displayValue = isDebt ? formatCurrencyVnd(rawValue) : rawValue;

            const hasOverdueInvoices = isDebt && Number(dashboard.overdue_invoice_debt_vnd || 0) > 0;
            const hasHighIncidents = key === 'open_incidents' && Number(dashboard.high_incident_count || 0) > 0;
            const stateLevel = rawValue === 0
              ? 'clear'
              : isDebt
                ? (hasOverdueInvoices ? 'alert' : 'watch')
                : (key === 'sla_overdue' || hasHighIncidents ? 'alert' : 'watch');
            const badgeClass = stateLevel === 'alert'
              ? 'status-rose'
              : stateLevel === 'watch'
                ? 'status-amber'
                : 'status-emerald';
            const badgeText = stateLevel === 'clear'
              ? copyText(isDebt ? 'Không dư nợ' : 'Ổn định')
              : isDebt
                ? copyText(hasOverdueInvoices ? 'Có nợ quá hạn' : 'Đang theo dõi')
                : copyText(stateLevel === 'alert' ? 'Cần xử lý ngay' : 'Cần theo dõi');

            let contextNote = null;
            if (key === 'sla_overdue' && typeof dashboard.open_request_count === 'number') {
              contextNote = phrase('Trên {0} phản ánh đang mở', dashboard.open_request_count);
            } else if (key === 'open_incidents' && typeof dashboard.high_incident_count === 'number') {
              contextNote = dashboard.high_incident_count > 0
                ? phrase('Trong đó {0} mức cao / khẩn cấp', dashboard.high_incident_count)
                : copyText('Chưa có sự cố mức cao / khẩn cấp');
            } else if (isDebt && typeof dashboard.overdue_invoice_debt_vnd === 'number') {
              const accountsNote = typeof dashboard.debtor_account_count === 'number'
                ? phrase('{0} tài khoản · ', dashboard.debtor_account_count)
                : '';
              contextNote = `${accountsNote}${phrase('Quá hạn hóa đơn: {0}', formatCurrencyVnd(dashboard.overdue_invoice_debt_vnd))}`;
            }

            const deltaText = delta === null
              ? null
              : delta === 0
                ? copyText('Bằng cùng mốc 7 ngày trước')
                : isDebt
                  ? phrase('{0} {1} so với 7 ngày trước', delta > 0 ? '+' : '−', formatCurrencyVnd(Math.abs(delta)))
                  : phrase('{0} so với 7 ngày trước', delta > 0 ? `+${delta}` : String(delta));

            return (
              <button
                type="button"
                key={key}
                className={`kpi-card surface ${config.colorClass} is-${stateLevel}`}
                onClick={() => handleOpenDrillDown(key)}
                aria-haspopup="dialog"
                aria-label={phrase("{0}: {1}. Nhấn để xem bản ghi nguồn.", copyText(config.title), displayValue)}
              >
                <div className="kpi-card-header">
                  <div className="kpi-icon-box">
                    <Icon size={20} aria-hidden="true" />
                  </div>
                  <span className={`kpi-status-tag ${badgeClass}`}>
                    {badgeText}
                  </span>
                </div>

                <div className="kpi-value-wrap">
                  <span className="kpi-number">{displayValue}</span>
                  {!isDebt && <span className="kpi-unit">{config.unit}</span>}
                </div>

                <h2 className="kpi-title">{copyText(config.title)}</h2>
                <p className="kpi-desc">{copyText(config.description)}</p>
                {(contextNote || deltaText) && (
                  <div className="kpi-context-meta">
                    {contextNote && <span>{contextNote}</span>}
                    {deltaText && <span className={delta > 0 ? 'kpi-delta-up' : delta < 0 ? 'kpi-delta-down' : ''}>{deltaText}</span>}
                  </div>
                )}

                <div className="kpi-footer">
                  <span className="kpi-link-text">{copyText("Đối soát bản ghi nguồn ")}<ArrowRight size={14} aria-hidden="true" />
                  </span>
                </div>
              </button>
            );
          })}
        </section>
      )}

      {!loading && !error && dashboard?.support_care && (
        <section
          className="surface executive-support-panel"
          aria-labelledby="executive-support-heading"
        >
          <div className="executive-trend-header">
            <div>
              <span className="dialog-eyebrow">
                {phrase('Chất lượng hỗ trợ · {0} ngày gần nhất', dashboard.support_care.window_days)}
              </span>
              <h2 id="executive-support-heading">
                <Headphones size={18} aria-hidden="true" />{' '}
                {copyText('Chăm sóc khách hàng & Lịch hẹn sửa chữa')}
              </h2>
              <p className="executive-trend-subtitle">
                {copyText('Theo dõi tốc độ phản hồi hội thoại trực tiếp, tỷ lệ chuyển thành yêu cầu dịch vụ, cuộc gọi nhỡ, mức độ hài lòng cư dân và lịch hẹn vào căn hộ.')}
              </p>
            </div>
            {onNavigate && (
              <button
                type="button"
                className="button-secondary btn-sm"
                onClick={() => onNavigate('support-chat')}
              >
                {copyText('Mở Hỗ trợ trực tiếp')} <ArrowRight size={14} aria-hidden="true" />
              </button>
            )}
          </div>
          <div className="executive-support-grid">
            <article className="executive-support-tile">
              <div className="executive-support-tile-head">
                <MessageSquare size={16} aria-hidden="true" />
                <span>{copyText('Hội thoại hỗ trợ')}</span>
              </div>
              <strong className="executive-support-value">
                {formatNumber(dashboard.support_care.total_chats)}
              </strong>
              <span className="executive-support-meta">
                {phrase('{0} đang mở · {1} đã kết thúc', dashboard.support_care.open_chats, dashboard.support_care.closed_chats)}
              </span>
            </article>
            <article className="executive-support-tile">
              <div className="executive-support-tile-head">
                <Clock size={16} aria-hidden="true" />
                <span>{copyText('Phản hồi đầu tiên TB')}</span>
              </div>
              <strong className="executive-support-value">
                {dashboard.support_care.avg_first_response_minutes !== null && dashboard.support_care.avg_first_response_minutes !== undefined
                  ? phrase('{0} phút', dashboard.support_care.avg_first_response_minutes)
                  : '—'}
              </strong>
              <span className="executive-support-meta">
                {copyText('Từ lúc cư dân nhắn đến phản hồi đầu tiên')}
              </span>
            </article>
            <article className="executive-support-tile">
              <div className="executive-support-tile-head">
                <CheckCircle2 size={16} aria-hidden="true" />
                <span>{copyText('Chuyển thành yêu cầu')}</span>
              </div>
              <strong className="executive-support-value">
                {formatNumber(dashboard.support_care.converted_request_count)}
              </strong>
              <span className="executive-support-meta">
                {dashboard.support_care.conversion_rate_pct !== null && dashboard.support_care.conversion_rate_pct !== undefined
                  ? phrase('Tỷ lệ chuyển đổi {0}%', dashboard.support_care.conversion_rate_pct)
                  : copyText('Chưa phát sinh hội thoại')}
              </span>
            </article>
            <article className={`executive-support-tile${dashboard.support_care.missed_calls > 0 ? ' is-warn' : ''}`}>
              <div className="executive-support-tile-head">
                <PhoneMissed size={16} aria-hidden="true" />
                <span>{copyText('Cuộc gọi thoại nhỡ')}</span>
              </div>
              <strong className="executive-support-value">
                {formatNumber(dashboard.support_care.missed_calls)}
              </strong>
              <span className="executive-support-meta">
                {phrase('Trên tổng {0} cuộc gọi thoại', dashboard.support_care.total_calls)}
              </span>
            </article>
            <article className="executive-support-tile">
              <div className="executive-support-tile-head">
                <Star size={16} aria-hidden="true" />
                <span>{copyText('Hài lòng cư dân (CSAT)')}</span>
              </div>
              <strong className="executive-support-value">
                {dashboard.support_care.avg_csat_score !== null && dashboard.support_care.avg_csat_score !== undefined
                  ? phrase('{0}/5 sao', dashboard.support_care.avg_csat_score)
                  : '—'}
              </strong>
              <span className="executive-support-meta">
                {phrase('{0} lượt đánh giá · {1} lịch hẹn đã chốt ({2} chờ)', dashboard.support_care.csat_count, dashboard.support_care.confirmed_appointments_count, dashboard.support_care.pending_appointments_count)}
              </span>
            </article>
          </div>
        </section>
      )}

      {!loading && !error && dashboard && trendSummary && (
        <section
          className="surface executive-trend-panel"
          aria-labelledby="executive-trend-heading"
        >
          <div className="executive-trend-header">
            <div>
              <span className="dialog-eyebrow">{copyText('Xu hướng 7 ngày gần nhất (giờ Việt Nam)')}</span>
              <h2 id="executive-trend-heading">{copyText('Xu hướng vận hành 7 ngày gần nhất')}</h2>
              <p className="executive-trend-subtitle">
                {copyText('Đối chiếu nhịp phát sinh và xử lý thực tế từng ngày tính đến mốc báo cáo.')}
              </p>
            </div>
            <ul className="executive-trend-legend" aria-label={copyText('Tổng hợp 7 ngày')}>
              {TREND_SERIES.map(series => {
                const isVisible = trendSummary.visibleSeries.some(item => item.key === series.key);
                return (
                  <li key={series.key}>
                    <button
                      type="button"
                      className={`executive-trend-legend-item${isVisible ? '' : ' is-muted'}`}
                      aria-pressed={isVisible}
                      onClick={() => toggleTrendSeries(series.key)}
                      title={copyText('Bấm để lọc chuỗi dữ liệu trên biểu đồ')}
                    >
                      <span className={`executive-trend-swatch ${series.className}`} aria-hidden="true" />
                      <span>{copyText(series.label)}</span>
                      <strong>{formatNumber(trendSummary.totals[series.key])}</strong>
                    </button>
                  </li>
                );
              })}
            </ul>
          </div>

          <div
            className="executive-trend-chart"
            role="img"
            aria-label={copyText('Biểu đồ cột xu hướng vận hành 7 ngày gần nhất')}
          >
            {trendSummary.points.map(point => (
              <div key={point.date} className="executive-trend-day">
                <div
                  className="executive-trend-bars"
                  style={{ gridTemplateColumns: `repeat(${trendSummary.visibleSeries.length}, minmax(0, 1fr))` }}
                >
                  {trendSummary.visibleSeries.map(series => {
                    const count = Number(point[series.key] || 0);
                    const pct = count > 0 ? Math.max(12, Math.round((count / trendSummary.maxDaily) * 100)) : 4;
                    return (
                      <div
                        key={series.key}
                        className="executive-trend-bar-slot"
                        title={`${formatShortDay(point.date)} · ${copyText(series.label)}: ${count}`}
                      >
                        {count > 0 && <span className="executive-trend-bar-val">{count}</span>}
                        <span
                          className={`executive-trend-bar ${series.className}${count === 0 ? ' is-zero' : ''}`}
                          style={{ height: `${pct}%` }}
                        />
                      </div>
                    );
                  })}
                </div>
                <span className="executive-trend-day-label">{formatShortDay(point.date)}</span>
              </div>
            ))}
          </div>

          <details className="executive-trend-table-wrap">
            <summary>{copyText('Xem bảng số liệu 7 ngày')}</summary>
            <div className="table-scroll">
              <table className="data-table compact-table">
                <thead>
                  <tr>
                    <th scope="col">{copyText('Ngày (GMT+7)')}</th>
                    {TREND_SERIES.map(series => (
                      <th key={series.key} scope="col">{copyText(series.label)}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {trendSummary.points.map(point => (
                    <tr key={point.date}>
                      <td>{formatShortDay(point.date)}</td>
                      {TREND_SERIES.map(series => (
                        <td key={series.key}>{formatNumber(Number(point[series.key] || 0))}</td>
                      ))}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </details>
        </section>
      )}

      {isApiMode && client.getExecutiveBriefOptions && <ExecutiveBriefPanel client={client}
        onOpenSource={handleOpenDrillDown} optionsRevision={briefOptionsRevision}
        externalBuildingId={selectedBuildingId} />}

      <div className="dashboard-quick-footer surface">
        <div className="audit-entry-callout">
          <History size={20} aria-hidden="true" />
          <div>
            <strong>{copyText("Nhật ký hoạt động hệ thống")}</strong>
            <p>{copyText("Tra cứu nguồn gốc, dòng thời gian và tài khoản thực hiện thay đổi dữ liệu.")}</p>
          </div>
        </div>
        <button
          type="button"
          className="button-secondary"
          onClick={() => handleOpenAudit()}
        >
          <Search size={14} aria-hidden="true" />{copyText("Mở nhật ký hoạt động ")}</button>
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
                  {copyText(drillDownSource?.title || METRIC_CONFIG[activeMetric]?.title || EXTRA_DRILLDOWN_TITLES[activeMetric] || "Chi tiết bản ghi")}
                </h2>
                {drillDownSource?.buildingName && <p>{drillDownSource.buildingName}</p>}
                <p className="dialog-cutoff-note">{copyText("Dữ liệu tính đến ")}<strong>
                  {formatTime(drillDownSource?.asOf)}
                </strong> {copyText("(Giờ VN · GMT+7)")}.
                </p>
                {['ar_debt', 'ar_overdue'].includes(activeMetric) && !drillDownSource?.title && (
                  <div className="cutoff-actions" style={{ marginTop: 8 }}>
                    <button
                      type="button"
                      className={activeMetric === 'ar_debt' ? 'button-primary btn-sm' : 'button-secondary btn-sm'}
                      onClick={() => handleOpenDrillDown('ar_debt', drillDownSource, 1)}
                    >
                      {copyText('Tổng dư nợ phải thu')}
                    </button>
                    <button
                      type="button"
                      className={activeMetric === 'ar_overdue' ? 'button-primary btn-sm' : 'button-secondary btn-sm'}
                      onClick={() => handleOpenDrillDown('ar_overdue', drillDownSource, 1)}
                    >
                      {copyText('Chỉ hóa đơn đã quá hạn')}
                    </button>
                  </div>
                )}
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
                  <button
                    type="button"
                    className="button-secondary btn-sm"
                    onClick={() => handleOpenDrillDown(activeMetric, drillDownSource, drillDownPage)}
                  >
                    {copyText('Thử lại')}
                  </button>
                </div>
              )}

              {!drillDownLoading && !drillDownError && drillDownData && (
                <>
                  <div className="drilldown-summary-strip">
                    <span>{copyText("Tổng số bản ghi đối soát: ")}<strong>{drillDownData.total ?? drillDownData.items.length}</strong></span>
                    {activeMetric === 'sla_overdue_rate' && <span>{phrase('{0} trên {1} phản ánh đang mở quá hạn',
                      drillDownData.numerator, drillDownData.denominator)}</span>}
                    {activeMetric === 'weekly_debt_recovery' && <span>{phrase('Đã thu {0} trên {1} đồng cần thu',
                      formatNumber(BigInt(drillDownData.numerator)), formatNumber(BigInt(drillDownData.denominator)))}</span>}
                    {['ar_debt', 'ar_overdue'].includes(activeMetric) && (
                      <span>{phrase("Tổng số tiền trang hiện tại:{0} ", ' ')}<strong>
                          {formatCurrencyVnd(drillDownData.items.reduce((acc, cur) => acc + (cur.amount_vnd || 0), 0))}
                        </strong>
                      </span>
                    )}
                  </div>
                  {METRIC_CONFIG[activeMetric]?.formulaNote && (
                    <details className="drilldown-formula-details">
                      <summary>{copyText('Quy tắc tính chỉ số')}</summary>
                      <p>{copyText(METRIC_CONFIG[activeMetric].formulaNote)}</p>
                    </details>
                  )}

                  <div className="table-wrapper">
                    <table className="data-table drilldown-table">
                      <thead>
                        <tr>
                          <th>{copyText("Mã tham chiếu")}</th>
                          <th>{copyText("Tiêu đề / Nội dung")}</th>
                          <th>{copyText("Loại tài nguyên")}</th>
                          <th>{copyText("Tình trạng tại mốc báo cáo")}</th>
                          <th>{copyText("Thời điểm mốc")}</th>
                          {['ar_debt', 'ar_overdue', 'weekly_debt_recovery'].includes(activeMetric) && (
                            <th>{copyText(activeMetric === 'weekly_debt_recovery' ? 'Đã thu (đồng)' : 'Số tiền phải thu (VND)')}</th>
                          )}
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
                              <span className="resource-pill">{codeLabel(item.resource_type)}</span>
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
                              <span>{formatTime(item.occurred_at)}</span>
                            </td>
                            {['ar_debt', 'ar_overdue', 'weekly_debt_recovery'].includes(activeMetric) && (
                              <td>
                                <strong className="debt-amount">
                                  {formatCurrencyVnd(item.amount_vnd || 0)}
                                </strong>
                              </td>
                            )}
                            <td>
                              <div className="tasks-row-actions">
                                {item.resource_type === 'CleaningTask' && onNavigate && (!account?.menu || account.menu.includes('cleaning')) && (
                                  <button type="button" className="button-text btn-xs" onClick={() => {
                                    handleCloseDrillDown();
                                    onNavigate('cleaning', item.resource_id);
                                  }}>{copyText('Mở công việc Vệ sinh')}</button>
                                )}
                                {item.resource_type === 'MaintenanceOccurrence' && onNavigate && (!account?.menu || account.menu.includes('maintenance')) && (
                                  <button type="button" className="button-text btn-xs" onClick={() => {
                                    handleCloseDrillDown();
                                    onNavigate('maintenance', `${item.building_id}:${item.resource_id}`);
                                  }}>{copyText('Mở hạng mục bảo trì')}</button>
                                )}
                                {item.resource_type === 'SecurityIncident' && onNavigate && (!account?.menu || account.menu.includes('security')) && (
                                  <button type="button" className="button-text btn-xs" onClick={() => {
                                    handleCloseDrillDown();
                                    onNavigate('security', `incident:${item.resource_id}`);
                                  }}>{copyText('Mở sự cố')}</button>
                                )}
                                {['BillingAccount', 'BillingInvoice'].includes(item.resource_type) && onNavigate && (!account?.menu || account.menu.includes('finance') || account.menu.includes('billing')) && (
                                  <button type="button" className="button-text btn-xs" onClick={() => {
                                    handleCloseDrillDown();
                                    if (!account?.menu || account.menu.includes('finance')) {
                                      onNavigate('finance', 'receivables');
                                    } else {
                                      onNavigate('billing', '');
                                    }
                                  }}>{copyText('Mở sổ công nợ')}</button>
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
                        <p>{copyText("Toàn bộ mục trong danh mục này đều đạt chuẩn tại mốc báo cáo ")}
                          {formatTime(drillDownSource?.asOf)}.</p>
                      </div>
                    )}
                  </div>
                  {(drillDownPage > 1 || drillDownData.has_more) && (
                    <div className="drilldown-pagination">
                      <button
                        type="button"
                        className="button-secondary btn-sm"
                        disabled={drillDownPage <= 1}
                        onClick={() => handleOpenDrillDown(activeMetric, drillDownSource, drillDownPage - 1)}
                      >
                        {copyText('Trang trước')}
                      </button>
                      <span>{phrase('Trang {0}', drillDownPage)}</span>
                      <button
                        type="button"
                        className="button-secondary btn-sm"
                        disabled={!drillDownData.has_more}
                        onClick={() => handleOpenDrillDown(activeMetric, drillDownSource, drillDownPage + 1)}
                      >
                        {copyText('Trang sau')}
                      </button>
                    </div>
                  )}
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
                <span className="dialog-eyebrow">{copyText("DÒNG THỜI GIAN VÀ ĐỐI SOÁT GIAO DỊCH")}</span>
                <h2 id="audit-title">{copyText("Nhật ký hoạt động hệ thống")}</h2>
                <p className="dialog-cutoff-note">{copyText("Theo dõi từng thay đổi và thao tác nghiệp vụ theo dòng thời gian hệ thống.")}</p>
              </div>
              <button
                type="button"
                className="button-text dialog-close-btn"
                onClick={handleCloseAudit}
                aria-label={copyText("Đóng nhật ký hoạt động")}
              >
                <X size={20} aria-hidden="true" />
              </button>
            </div>

            <div className="audit-filter-bar">
              <div className="search-input-wrap">
                <Search size={16} aria-hidden="true" />
                <label className="sr-only" htmlFor={auditSearchId}>{copyText("Lọc nhật ký theo mã đối chiếu")}</label>
                <input
                  id={auditSearchId}
                  type="text"
                  placeholder={copyText("Nhập mã đối chiếu…")}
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
              <p className="helper-text">{copyText("Đang truy vết hồ sơ: ")}<code>{auditResource.resourceType}</code> · <code>{auditResource.resourceId}</code>
              </p>
            )}

            <div className="audit-content">
              {auditLoading && (
                <div className="request-state request-loading" role="status" aria-busy="true">
                  <LoaderCircle size={24} className="request-spinner" aria-hidden="true" />
                  <span>{copyText("Đang tải nhật ký hoạt động…")}</span>
                </div>
              )}

              {auditError && (
                <div className="surface request-state request-error" role="alert">
                  <AlertCircle size={24} aria-hidden="true" />
                  <div>
                    <strong>{copyText("Không thể tải nhật ký hoạt động")}</strong>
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
                          <span>{copyText("Mã hồ sơ: ")}<code>{event.resource_id?.slice?.(0, 8)}…</code></span>
                          {event.actor_account_id && (
                            <span>{copyText("Người thực hiện: ")}<code>{event.actor_account_id?.slice?.(0, 8)}…</code></span>
                          )}
                        </div>

                        <div className="timeline-corr-row">
                          <span className="corr-label">{copyText("Mã đối chiếu:")}</span>
                          <code>{event.correlation_id}</code>
                          <button
                            type="button"
                            className="button-text btn-copy"
                            onClick={() => {
                              navigator.clipboard?.writeText?.(event.correlation_id);
                              onToast?.('Đã sao chép mã đối chiếu.');
                            }}
                            title={copyText("Sao chép mã đối chiếu")}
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
                      <h3>{copyText("Chưa có hoạt động phù hợp")}</h3>
                      <p>{copyText("Chưa có hoạt động nào khớp với mã đối chiếu đang tìm.")}</p>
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
