import { message as copyText, phrase } from "../preferences/messages.js";
import { ContentExecution } from './SadCompletionPanels';
import { AccountProfilePanel } from './AccountControlPanels';
import { DisplaySettings } from '../preferences/Preferences.jsx';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { ArrowLeft, Banknote, ClipboardCopy, CreditCard, Download, QrCode, RefreshCw, Search } from 'lucide-react';
import { normalizeSearch } from '../data/searchUtils';
import { PortalAdjustmentPanel } from './PortalAdjustmentPanel';
import { ParameterAction, CommunityParticipation, NotificationPreferences, ResidentOperationalDossiers } from './OperationalWorkspacePanel';
import { FeeCalculationDetails } from './FeeCalculationDetails';
import { ServiceInvoiceDetails } from './ServiceInvoiceDetails';
import { Action, Badge, Field, Page, Records, State, money, usePortalCommand, usePortalData, when } from './PortalPanels';
import { TranslatedRecord } from './TranslationControls';
import { PortalContentCover } from './PortalContentCover';

export function ServicesPanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/enrollments', { unit_id: unitId });
  const catalog = usePortalData(client, '/resources', { kind: 'SERVICE', unit_id: unitId });
  const command = usePortalCommand(client, state.refresh); const [resourceId, setResourceId] = useState('');
  return <Page title={copyText("Dịch vụ bổ sung")} description={copyText("Đăng ký dịch vụ và theo dõi phí đã công bố.")} onRefresh={state.refresh}><State state={state} /><State state={command} />
    {!manager && <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); await command.run('/enrollments', { unit_id: unitId, resource_id: resourceId }); }}><State state={catalog} /><Field label={copyText("Dịch vụ")}><select value={resourceId} onChange={e => setResourceId(e.target.value)} required><option value="">{copyText("Chọn dịch vụ")}</option>{catalog.data?.items?.filter(r => r.status === 'OPEN').map(r => <option key={r.id} value={r.id}>{r.name} · {money(r.fee_vnd)}{r.policy.recurring ? copyText("/kỳ") : copyText("/lượt")}</option>)}</select></Field><button className="resident-primary" disabled={command.busy}>{copyText("Đồng ý phí và gửi đăng ký")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{catalog.data?.items?.find(c => c.id === r.resource_id)?.name || copyText("Đăng ký dịch vụ")}</h2><Badge status={r.status} /></div><p>{copyText("Phí ")}{money(r.policy_snapshot.fee_vnd)}{r.policy_snapshot.recurring ? copyText("/kỳ") : copyText("/lượt")}</p><div className="portal-actions">{manager && r.status === 'PENDING' && <><Action row={r} action="APPROVE" effectiveDate label={copyText("Phê duyệt")} command={command} path={`/enrollments/${r.id}/actions`} /><Action row={r} action="REJECT" label={copyText("Từ chối")} command={command} path={`/enrollments/${r.id}/actions`} /></>}{r.policy_snapshot.recurring && r.status === 'ACTIVE' && <Action row={r} action="PAUSE" effectiveDate label={copyText("Tạm dừng dịch vụ và thu phí")} command={command} path={`/enrollments/${r.id}/actions`} />}{r.policy_snapshot.recurring && r.status === 'PAUSED' && <Action row={r} action="RESUME" effectiveDate label={copyText("Tiếp tục dịch vụ và thu phí")} command={command} path={`/enrollments/${r.id}/actions`} />}{['PENDING', 'ACTIVE', 'PAUSED'].includes(r.status) && <Action row={r} action="END" effectiveDate label={copyText("Chấm dứt đăng ký")} command={command} path={`/enrollments/${r.id}/actions`} />}</div></>}</Records>}
  </Page>;
}

function FeeSourcePreview({ client, row, periodId, command }) {
  const preview = usePortalData(client, `/fee-sources/${row.id}/preview`, { period_id: periodId }, !!periodId);
  if (!periodId) return <p>{copyText("Chọn kỳ kế toán để xem trước phí.")}</p>;
  return <div><State state={preview} />{preview.data && <>
    <FeeCalculationDetails calculation={preview.data.calculation} />
    <p>{copyText("Số tiền vào kỳ đã chọn: ")}{money(preview.data.calculation.amount_vnd)}.</p>
    <button className="button-secondary" disabled={command.busy || preview.loading} onClick={preview.refresh}>{copyText("Tính lại số tiền")}</button>
    {preview.data.posted_invoice_id ? <p>{copyText("Đã lập hóa đơn cho nguồn phí trong kỳ này.")}</p> : <button className="button-secondary"
      disabled={command.busy || preview.loading || !!preview.error || preview.data.calculation.amount_vnd <= 0}
      onClick={() => command.run(`/fee-sources/${row.id}/post`, { period_id: periodId,
        expected_version: preview.data.source_version, calculation_hash: preview.data.calculation_hash })}>{copyText("Xác nhận số tiền và lập hóa đơn ")}</button>}
  </>}</div>;
}

function PeriodSelector({ client, value, onChange, buildingId }) {
  const [state, setState] = useState({ items: [], loading: true, error: null });
  useEffect(() => { const c = new AbortController(); client.listAccountingPeriods({ signal: c.signal }).then(r => setState({ items: r.items, loading: false })).catch(error => { if (error.name !== 'AbortError') setState({ items: [], error, loading: false }); }); return () => c.abort(); }, [client]);
  const matching = (state.items || []).filter(r => (!buildingId || !r.building_id || r.building_id === buildingId) && ['OPEN', 'CLOSING'].includes(r.status));
  useEffect(() => {
    if (value && state.items?.length > 0 && !matching.some(r => r.id === value)) onChange('');
  }, [buildingId, value, state.items]);
  return <><State state={state} /><Field label={copyText("Kỳ kế toán đang mở")}><select value={value} onChange={e => onChange(e.target.value)} required><option value="">{copyText("Chọn kỳ")}</option>{matching.map(r => <option key={r.id} value={r.id}>{r.period_start} → {r.period_end}</option>)}</select></Field></>;
}

function CounterPaymentReference({ invoiceNumber, primary = false }) {
  const [feedback, setFeedback] = useState('');
  return <div className={`portal-payment-card${primary ? ' is-primary' : ''}`}>
    <div className="portal-payment-card-heading">
      <Banknote size={19} aria-hidden="true" />
      <strong>{copyText('Thanh toán tại quầy')}</strong>
    </div>
    <p>{phrase('Cung cấp mã hóa đơn {0} cho kế toán.', invoiceNumber)}</p>
    <button type="button" className={`portal-payment-action ${primary ? 'resident-primary' : 'button-secondary'}`} onClick={async () => {
      try {
        await navigator.clipboard.writeText(invoiceNumber);
        setFeedback('Đã sao chép mã hóa đơn.');
      } catch {
        setFeedback('Chọn mã hóa đơn trên màn hình để sao chép thủ công.');
      }
    }}><ClipboardCopy size={17} aria-hidden="true" />{copyText('Sao chép mã hóa đơn')}</button>
    {feedback && <p role="status">{copyText(feedback)}</p>}
  </div>;
}

function VietQrCheckout({ client, checkout, invoice, invoiceLabel = '', onShowCode, onSettled, busy }) {
  const [latest, setLatest] = useState(null);
  const [retry, setRetry] = useState(0);
  const [connectionIssue, setConnectionIssue] = useState(false);
  const onSettledRef = useRef(onSettled);
  const headingRef = useRef(null);
  const { id, qr_image: image, focus } = checkout;
  const alreadyPaid = checkout.status === 'PAID';
  onSettledRef.current = onSettled;
  useEffect(() => {
    if (focus || image) headingRef.current?.focus();
  }, [focus, image]);
  useEffect(() => {
    if (alreadyPaid) return undefined;
    const controller = new AbortController();
    let nextCheck;
    let checking = false;
    let pending = true;
    async function check() {
      clearTimeout(nextCheck);
      if (checking || controller.signal.aborted || document.hidden) return;
      checking = true;
      try {
        const result = await client.portalGet(`/payment-intents/${id}`, {}, { signal: controller.signal });
        if (controller.signal.aborted) return;
        setConnectionIssue(false);
        setLatest(result);
        pending = result.status === 'PENDING';
        if (pending) nextCheck = setTimeout(check, 4000);
        else onSettledRef.current(result);
      } catch (error) {
        if (controller.signal.aborted) return;
        setConnectionIssue(true);
        pending = ![401, 403, 404].includes(error.status);
        if (pending) nextCheck = setTimeout(check, 8000);
      } finally {
        checking = false;
      }
    }
    function checkOnReturn() {
      if (!document.hidden && pending) check();
    }
    document.addEventListener('visibilitychange', checkOnReturn);
    nextCheck = setTimeout(check, retry ? 0 : 2000);
    return () => {
      controller.abort();
      clearTimeout(nextCheck);
      document.removeEventListener('visibilitychange', checkOnReturn);
    };
  }, [client, id, retry, alreadyPaid]);

  const status = latest ?? checkout;
  const pending = status.status === 'PENDING' && !connectionIssue;
  const payable = pending && status.payable === true;
  const invoiceNumber = invoiceLabel || checkout.invoiceLabel || invoice?.invoice_number || checkout.invoiceNumber;
  return <section className="surface portal-vietqr" aria-label={copyText('Thanh toán VietQR')}>
    <h2 ref={headingRef} tabIndex={-1}>{invoiceNumber ? phrase('Thanh toán VietQR · {0}', invoiceNumber) : copyText('Thanh toán VietQR')}</h2>
    {payable && image && <div className="portal-vietqr-details">
      <img src={image} width="216" height="216" alt={copyText('Mã VietQR chuyển khoản')} />
      <div>
        <p>{copyText('Số tiền chuyển')} <strong>{money(checkout.amount_vnd)}</strong></p>
        <p>{copyText('Nội dung chuyển tiền')} <strong>{checkout.transfer_content}</strong></p>
        <p>{copyText('Quét mã bằng ứng dụng ngân hàng. Nếu dùng cùng điện thoại, tải ảnh rồi chọn ảnh trong ứng dụng ngân hàng nếu có hỗ trợ.')}</p>
        <a className="button-secondary portal-payment-action portal-qr-download" href={image} download={`VietQR-${checkout.reference || checkout.id}.png`}>
          <Download size={17} aria-hidden="true" />{copyText('Tải mã VietQR')}
        </a>
      </div>
    </div>}
    <div role="status">
      {connectionIssue ? <p>{copyText('Chưa kiểm tra được kết quả. Nếu đã chuyển tiền, vui lòng đợi xác nhận trước khi chuyển lại.')}</p>
        : pending ? <p>{copyText(status.payable === false
          ? 'Số dư hóa đơn đã thay đổi. Nếu đã chuyển tiền, vui lòng đợi hệ thống xác nhận.'
          : 'Đang chờ ngân hàng xác nhận tiền vào. Kết quả sẽ tự cập nhật.')}</p>
        : status.status === 'PAID' ? <p><strong>{copyText('Đã nhận tiền')}</strong> · {money(status.provider_amount_vnd || checkout.amount_vnd)}</p>
        : status.status === 'RECONCILIATION' ? <p>{copyText('Khoản chuyển khoản đang chờ Ban quản lý kiểm tra lại. Bạn chưa cần chuyển thêm.')}</p>
        : <p>{copyText('Mã đã hết hiệu lực. Nếu đã chuyển tiền, hãy kiểm tra kết quả trước khi tạo mã mới.')}</p>}
    </div>
    <div className="portal-actions">
      {payable && !image && onShowCode && <button type="button" className="resident-primary portal-payment-action" disabled={busy}
        onClick={() => onShowCode(invoice, checkout)}><QrCode size={17} aria-hidden="true" />{copyText('Hiển thị lại mã VietQR')}</button>}
      {status.status !== 'PAID' && <button type="button" className="button-secondary portal-payment-action"
        onClick={() => setRetry(value => value + 1)}><RefreshCw size={16} aria-hidden="true" />{copyText('Kiểm tra kết quả')}</button>}
    </div>
  </section>;
}

function TimoDemoCheckout({ client, unitId, invoiceId, onClose }) {
  const state = usePortalData(client, `/payment-demo/${invoiceId}`, { unit_id: unitId });
  const [reviewed, setReviewed] = useState(false);
  const heading = useRef(null);
  useEffect(() => { heading.current?.focus(); }, [reviewed]);

  return <section className="surface portal-vietqr portal-timo-demo" aria-label={copyText('Thông tin thanh toán Timo')}>
    <h3 ref={heading} tabIndex={-1}>{copyText('Thanh toán qua Timo by BVBank')}</h3>
    {!reviewed && <p>{copyText('Mã QR chỉ dùng để xem thông tin thanh toán.')}</p>}
    <State state={state} />
    {state.data && (reviewed
      ? <p role="status">
        <strong>{copyText('Đã xem thông tin thanh toán')}</strong> · {money(state.data.amount_vnd)}
        <br />{copyText('Chưa ghi nhận khoản thu. Công nợ giữ nguyên.')}</p>
      : <div className="portal-vietqr-details">
        <img src={state.data.qr_image} width="216" height="216" alt={copyText('Mã QR thông tin thanh toán Timo')} />
        <div>
          <p>{copyText('Số tiền')} <strong>{money(state.data.amount_vnd)}</strong></p>
          <p>{copyText('Mã tham chiếu')} <strong>{state.data.reference}</strong></p>
          <button type="button" className="resident-primary portal-payment-action"
            onClick={() => setReviewed(true)}>{copyText('Đã xem thông tin')}</button>
        </div>
      </div>)}
    <div className="portal-actions">
      <button type="button" className="button-secondary portal-payment-action"
        onClick={onClose}>{copyText('Đóng')}</button>
    </div>
  </section>;
}

const PAYMENT_INTENT_FILTERS = [
  ['ALL', 'Tất cả'],
  ['RECONCILIATION', 'Chờ đối soát'],
  ['PENDING', 'Chờ xử lý'],
  ['PAID', 'Đã thanh toán'],
  ['OTHER', 'Hết hạn / Lỗi'],
];

const DEFAULT_PAYMENT_INTENT_FILTER = { status: 'ALL', query: '' };

function matchesPaymentIntentFilter(row, statusFilter) {
  if (statusFilter === 'RECONCILIATION') return row.status === 'RECONCILIATION';
  if (statusFilter === 'PENDING') return row.status === 'PENDING';
  if (statusFilter === 'PAID') return row.status === 'PAID';
  if (statusFilter === 'OTHER') return ['EXPIRED', 'FAILED'].includes(row.status);
  return true;
}

function isPayable(invoice) {
  return ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0;
}

export function PaymentsPanel({ client, unitId, units = [], buildings = [], manager = false, paymentOnly = false,
  focusedInvoiceId = '', focusedIntentId = '', intentFilter, onIntentFilterChange, onSelectIntent, onBackToOverview,
  onIntentUpdated, trackedPaymentId, onTrackPayment, onDebtChange }) {
  const invoices = usePortalData(client, paymentOnly ? '/payable-invoices' : '/invoices', { unit_id: unitId }, !!unitId);
  const intents = usePortalData(client, '/payment-intents', { unit_id: unitId });
  const sources = usePortalData(client, '/fee-sources', { unit_id: unitId }, !paymentOnly && !(manager && focusedIntentId));
  const focusedIntentDetail = usePortalData(
    client,
    focusedIntentId ? `/payment-intents/${focusedIntentId}` : '/payment-intents',
    {},
    Boolean(manager && focusedIntentId),
  );
  const intentRows = intents.data?.items || [];
  const focusedIntentFromList = focusedIntentId ? intentRows.find(row => row.id === focusedIntentId) : null;
  const focusedIntent = focusedIntentDetail.data || focusedIntentFromList || null;
  const focusedUnitId = manager && focusedIntentId ? (focusedIntent?.unit_id || '') : '';
  const focusedInvoices = usePortalData(
    client,
    '/invoices',
    { unit_id: focusedUnitId },
    Boolean(manager && focusedUnitId && focusedUnitId !== unitId),
  );
  const refresh = () => {
    invoices.refresh();
    intents.refresh();
    if (!paymentOnly && !(manager && focusedIntentId)) sources.refresh();
    if (manager && focusedIntentId) focusedIntentDetail.refresh();
    if (manager && focusedUnitId && focusedUnitId !== unitId) focusedInvoices.refresh();
  };
  const command = usePortalCommand(client, result => {
    refresh();
    onIntentUpdated?.(result);
  });
  const onlineCommand = usePortalCommand(client, intents.refresh);
  const [localIntentFilter, setLocalIntentFilter] = useState(DEFAULT_PAYMENT_INTENT_FILTER);
  const activeIntentFilter = onIntentFilterChange ? (intentFilter || DEFAULT_PAYMENT_INTENT_FILTER) : localIntentFilter;
  const updateIntentFilter = patch => {
    const next = { ...activeIntentFilter, ...patch };
    if (onIntentFilterChange) onIntentFilterChange(next);
    else setLocalIntentFilter(next);
  };
  const [periodId, setPeriodId] = useState('');
  const [paymentIssue, setPaymentIssue] = useState('');
  const [vietqrCheckout, setVietqrCheckout] = useState(null);
  const [demoInvoiceId, setDemoInvoiceId] = useState('');
  const [selectedIds, setSelectedIds] = useState(null);
  const [partialAmount, setPartialAmount] = useState('');
  const [flexOpen, setFlexOpen] = useState(false);
  const demoTrigger = useRef(null);
  const focusedIntentHeading = useRef(null);
  const lastFocusedIntent = useRef('');
  const vietqrConfigured = Boolean(intents.data?.vietqr_configured);
  const timoDemo = !manager && !vietqrConfigured && !intents.data?.configured && !!intents.data?.timo_demo_configured;
  const invoiceRows = invoices.data?.items || [];
  const focusedInvoiceRows = focusedUnitId && focusedUnitId !== unitId ? (focusedInvoices.data?.items || []) : invoiceRows;
  const payableInvoices = invoiceRows.filter(isPayable);
  const multiplePayable = payableInvoices.length > 1;
  const selectedUnitRecord = units.find(item => item.id === unitId);
  const activePeriodBuildingId = (manager && focusedIntentId ? focusedIntent?.building_id : '') || selectedUnitRecord?.building_id || '';
  const unitLabelFor = targetUnitId => {
    if (!targetUnitId) return '';
    const unit = units.find(item => item.id === targetUnitId);
    if (!unit) return '';
    const building = buildings.find(item => item.id === unit.building_id);
    return building ? `${unit.unit_number} · ${building.name}` : unit.unit_number;
  };
  const hasFocusedIntent = Boolean(manager && focusedIntentId && focusedIntent);
  useEffect(() => {
    if (hasFocusedIntent && lastFocusedIntent.current !== focusedIntentId) {
      focusedIntentHeading.current?.focus({ preventScroll: true });
      focusedIntentHeading.current?.scrollIntoView({ block: 'start' });
      lastFocusedIntent.current = focusedIntentId;
    } else if (!focusedIntentId) {
      lastFocusedIntent.current = '';
    }
  }, [focusedIntentId, hasFocusedIntent]);
  useEffect(() => {
    setSelectedIds(null);
    setPartialAmount('');
  }, [unitId]);
  useEffect(() => {
    setFlexOpen(multiplePayable);
  }, [unitId, multiplePayable]);
  const effectiveSelectedIds = selectedIds === null
    ? payableInvoices.map(row => row.id)
    : selectedIds.filter(id => payableInvoices.some(row => row.id === id));
  const intentCovers = (intent, invId) => intent?.invoice_ids?.length
    ? intent.invoice_ids.includes(invId) : intent?.invoice_id === invId;
  const focusedInvoice = invoiceRows.find(row => row.id === focusedInvoiceId);
  const focusedHeading = useRef(null);
  const lastFocusedInvoice = useRef('');
  const hasFocusedInvoice = Boolean(focusedInvoice);
  useEffect(() => {
    if (hasFocusedInvoice && lastFocusedInvoice.current !== focusedInvoiceId) {
      focusedHeading.current?.focus();
      lastFocusedInvoice.current = focusedInvoiceId;
    }
  }, [focusedInvoiceId, hasFocusedInvoice]);
  const eligibleVietQr = intentRows.filter(row => row.provider === 'VIETQR'
    && (!focusedInvoiceId || intentCovers(row, focusedInvoiceId)));
  const resumableVietQr = eligibleVietQr.find(row => row.id === trackedPaymentId)
    ?? eligibleVietQr.find(row => row.status === 'PENDING' && Date.parse(row.expires_at) > Date.now());
  useEffect(() => {
    if (!manager && resumableVietQr) setVietqrCheckout(current => current ?? resumableVietQr);
  }, [manager, resumableVietQr]);
  const checkoutId = vietqrCheckout?.id;
  useEffect(() => {
    if (checkoutId) onTrackPayment?.({ unitId, id: checkoutId });
  }, [unitId, checkoutId, onTrackPayment]);

  function openPaymentDestination(result, meta = {}) {
    if (vietqrConfigured) {
      if (result.provider === 'VIETQR' && /^data:image\/png;base64,[A-Za-z0-9+/=]+$/.test(result.qr_image || '')) {
        setFlexOpen(false);
        setVietqrCheckout({ ...result, ...meta });
      } else {
        setPaymentIssue('Chưa hiển thị được mã VietQR. Bạn có thể thử lại hoặc thanh toán tại quầy.');
      }
      return;
    }
    try {
      const destination = new URL(result.payment_url);
      if (destination.protocol === 'https:' && !destination.username && !destination.password
          && ['sandbox.vnpayment.vn', 'pay.vnpay.vn'].includes(destination.host)) {
        window.location.assign(destination.href);
        return;
      }
    } catch { /* The error message covers missing or malformed destinations. */ }
    setPaymentIssue('Chưa mở được trang VNPay. Hãy thử lại hoặc thanh toán tại quầy.');
  }

  async function payOnline(invoice) {
    setPaymentIssue('');
    const result = await onlineCommand.run('/payment-intents', {
      unit_id: unitId,
      invoice_id: invoice.id,
      ...(vietqrConfigured ? { provider: 'VIETQR', expected_amount_vnd: invoice.outstanding_vnd } : {}),
    });
    if (!result) return;
    if (result.amount_vnd !== invoice.outstanding_vnd) {
      setPaymentIssue('Số tiền còn phải trả vừa thay đổi. Hãy kiểm tra số tiền mới trước khi thanh toán.');
      return;
    }
    openPaymentDestination(result, { invoice_id: invoice.id, invoiceNumber: invoice.invoice_number });
  }

  const selectedInvoices = payableInvoices.filter(row => effectiveSelectedIds.includes(row.id));
  const selectedTotal = selectedInvoices.reduce((sum, row) => sum + row.outstanding_vnd, 0);

  async function paySelected(targetInvoices = selectedInvoices, rawAmount = partialAmount) {
    setPaymentIssue('');
    if (!targetInvoices.length) {
      setPaymentIssue('Chọn ít nhất một hóa đơn còn phải trả để thanh toán.');
      return;
    }
    const totalOutstanding = targetInvoices.reduce((sum, row) => sum + row.outstanding_vnd, 0);
    const trimmed = String(rawAmount ?? '').trim();
    const customVnd = trimmed === '' ? null : Number(trimmed);
    if (customVnd !== null && (!Number.isSafeInteger(customVnd) || customVnd <= 0 || customVnd > totalOutstanding)) {
      setPaymentIssue('Số tiền thanh toán phải là số nguyên dương và không vượt tổng còn phải trả đã chọn.');
      return;
    }
    const expectedPayVnd = customVnd ?? totalOutstanding;
    if (targetInvoices.length === 1 && expectedPayVnd === targetInvoices[0].outstanding_vnd) {
      await payOnline(targetInvoices[0]);
      return;
    }
    const result = await onlineCommand.run('/payment-intents', {
      unit_id: unitId,
      invoice_ids: targetInvoices.map(row => row.id),
      ...(vietqrConfigured ? { provider: 'VIETQR' } : {}),
      expected_amount_vnd: totalOutstanding,
      ...(customVnd !== null && customVnd < totalOutstanding ? { amount_vnd: customVnd } : {}),
    });
    if (!result) return;
    if (result.amount_vnd !== expectedPayVnd) {
      setPaymentIssue('Số tiền còn phải trả vừa thay đổi. Hãy kiểm tra số tiền mới trước khi thanh toán.');
      return;
    }
    setPartialAmount('');
    openPaymentDestination(result, {
      invoice_id: targetInvoices[0].id,
      invoice_ids: targetInvoices.map(row => row.id),
      invoiceLabel: targetInvoices.map(row => row.invoice_number || row.id).join(', '),
    });
  }

  const checkoutInvoice = invoiceRows.find(row => row.id === vietqrCheckout?.invoice_id);
  const checkoutInvoices = vietqrCheckout?.invoice_ids?.length
    ? vietqrCheckout.invoice_ids.map(id => invoiceRows.find(row => row.id === id)).filter(Boolean)
    : (checkoutInvoice ? [checkoutInvoice] : []);
  const checkoutInvoiceLabel = checkoutInvoices.map(row => row.invoice_number || row.id).join(', ');
  const canReplayCheckout = vietqrConfigured && checkoutInvoices.length > 0 && checkoutInvoices.every(isPayable);
  const openInvoices = invoiceRows.filter(row => row.id !== focusedInvoiceId
    && (isPayable(row) || intentCovers(vietqrCheckout, row.id)));
  const closedInvoices = invoiceRows.filter(row => row.id !== focusedInvoiceId
    && !isPayable(row) && !intentCovers(vietqrCheckout, row.id));
  const onlineAvailable = vietqrConfigured || intents.data?.configured || timoDemo;
  const gatewayConfigured = vietqrConfigured || Boolean(intents.data?.configured);
  const onlineLabel = copyText(timoDemo ? 'Thanh toán qua Timo' : vietqrConfigured ? 'Quét mã VietQR' : 'Thanh toán qua VNPay');
  const OnlineIcon = vietqrConfigured || timoDemo ? QrCode : CreditCard;

  function renderInvoice(r) {
    const focused = r.id === focusedInvoiceId;
    const alreadyTracking = vietqrCheckout?.status === 'PENDING' && intentCovers(vietqrCheckout, r.id);
    const payable = isPayable(r);
    const demoOpen = timoDemo && demoInvoiceId === r.id;
    const onlineOption = !alreadyTracking && <div className={`portal-payment-card ${onlineAvailable ? 'is-primary' : 'is-unavailable'}`}>
      <div className="portal-payment-card-heading">
        <OnlineIcon size={19} aria-hidden="true" />
        <strong>{copyText('Thanh toán trực tuyến')}</strong>
      </div>
      {onlineAvailable ? <>
        {timoDemo ? <p>{copyText('Xem số tiền và mã tham chiếu thanh toán.')}</p>
          : vietqrConfigured ? <p>{copyText('Mã có sẵn số tiền và nội dung chuyển khoản.')}</p>
          : <p>{copyText('GreenCity ghi nhận khoản thu sau khi VNPay xác nhận giao dịch.')}</p>}
        <button type="button" className="resident-primary portal-payment-action" disabled={onlineCommand.busy}
          aria-busy={onlineCommand.busy} aria-expanded={timoDemo ? demoOpen : undefined} onClick={event => {
            if (timoDemo) {
              demoTrigger.current = event.currentTarget;
              setDemoInvoiceId(demoOpen ? '' : r.id);
            } else {
              payOnline(r);
            }
          }}>{onlineLabel}</button>
      </> : <p>{copyText(intents.loading ? 'Đang kiểm tra phương thức trực tuyến…' : 'Thanh toán trực tuyến chưa khả dụng.')}</p>}
    </div>;
    return <>
      <div className="portal-record-head">
        <h2 ref={focused ? focusedHeading : null} tabIndex={focused ? -1 : undefined}>{r.invoice_number || r.id}</h2>
        <Badge status={r.status} />
      </div>
      {(paymentOnly || (!manager && payable)) && <p className="portal-payment-balance">
        <span>{copyText('Còn phải trả')}</span><strong>{money(r.outstanding_vnd)}</strong>
      </p>}
      {paymentOnly && r.due_on && <p>{phrase('Hạn thanh toán {0}', r.due_on)}</p>}
      {!manager && payable && <section className="portal-payment-methods" aria-label={copyText('Phương thức thanh toán')}>
        <h3>{copyText('Phương thức thanh toán')}</h3>
        <div className="portal-payment-options">
          {onlineAvailable && onlineOption}
          <CounterPaymentReference invoiceNumber={r.invoice_number} primary={!onlineAvailable} />
          {!onlineAvailable && onlineOption}
        </div>
      </section>}
      {payable && demoOpen && <TimoDemoCheckout key={r.id} client={client} unitId={unitId}
        invoiceId={r.id} onClose={() => { setDemoInvoiceId(''); demoTrigger.current?.focus(); }} />}
      {!paymentOnly && <ServiceInvoiceDetails invoice={r} initiallyOpen={focused || payable} />}
      {!paymentOnly && <InvoiceDownloads client={client} invoice={r} unitId={unitId} />}
    </>;
  }

  const intentStatusFilter = activeIntentFilter.status || 'ALL';
  const intentQueryFilter = activeIntentFilter.query || '';
  const normalizedIntentQuery = normalizeSearch(intentQueryFilter);
  const hasIntentFilter = intentStatusFilter !== 'ALL' || Boolean(normalizedIntentQuery);
  const intentFilterCounts = useMemo(() => {
    const counts = { ALL: intentRows.length, RECONCILIATION: 0, PENDING: 0, PAID: 0, OTHER: 0 };
    for (const row of intentRows) {
      if (row.status === 'RECONCILIATION') counts.RECONCILIATION += 1;
      else if (row.status === 'PENDING') counts.PENDING += 1;
      else if (row.status === 'PAID') counts.PAID += 1;
      else counts.OTHER += 1;
    }
    return counts;
  }, [intentRows]);
  const visibleIntentRows = useMemo(() => {
    if (!manager) return intentRows;
    return intentRows.filter(row => {
      if (!matchesPaymentIntentFilter(row, intentStatusFilter)) return false;
      if (!normalizedIntentQuery) return true;
      return normalizeSearch(`${row.reference || ''} ${row.provider_transaction || ''} ${row.provider || ''} ${unitLabelFor(row.unit_id)}`).includes(normalizedIntentQuery);
    });
  }, [manager, intentRows, intentStatusFilter, normalizedIntentQuery, units, buildings]);
  const focusedCoveredCodes = focusedIntent
    ? focusedInvoiceRows.filter(inv => intentCovers(focusedIntent, inv.id)).map(inv => inv.invoice_number).filter(Boolean).join(', ')
    : '';
  const focusedUnitLabel = focusedIntent ? unitLabelFor(focusedIntent.unit_id) : '';
  const showingFocusedIntent = Boolean(manager && focusedIntentId);

  const history = <Records items={visibleIntentRows}>{r => {
      const coveredCodes = invoiceRows.filter(inv => intentCovers(r, inv.id)).map(inv => inv.invoice_number).filter(Boolean).join(', ');
      const rowUnitLabel = manager && !unitId ? unitLabelFor(r.unit_id) : '';
      return <>
      <div className="portal-record-head"><h3>{money(r.amount_vnd)}</h3><Badge status={r.status} /></div>
      {rowUnitLabel && <p>{phrase('Căn hộ: {0}', rowUnitLabel)}</p>}
      {coveredCodes && <p><strong>{phrase('Hóa đơn: {0}', coveredCodes)}</strong>{r.allow_partial ? copyText(' · Thanh toán một phần') : ''}</p>}
      <p>{r.provider === 'VIETQR' ? 'VietQR' : 'VNPay'} · {phrase(manager ? "Mã đối chiếu {0} · " : "Mã giao dịch {0} · ", r.reference)}{when(r.created_at)}
        {r.provider_transaction ? phrase(" · Giao dịch {0}", r.provider_transaction) : ''}</p>
      {r.provider === 'VIETQR' && !manager && ['PENDING', 'EXPIRED', 'RECONCILIATION'].includes(r.status)
        && r.id !== vietqrCheckout?.id && <button type="button" className="button-secondary"
          onClick={() => setVietqrCheckout({ ...r, focus: true })}>{copyText('Theo dõi giao dịch')}</button>}
      {r.payment_id && <p>{phrase("Biên nhận: {0} · Nhận tiền ", r.payment_id)}{when(r.provider_received_at)}</p>}
      <div className="portal-actions">
        {manager && onSelectIntent && <button type="button" className="button-secondary" onClick={() => onSelectIntent(r.id)}>{copyText('Mở giao dịch')}</button>}
        {!r.payment_id && r.provider !== 'VIETQR' && ['PENDING', 'EXPIRED', 'FAILED', 'RECONCILIATION'].includes(r.status) && intents.data?.configured &&
          <Action row={r} action="QUERY" label={copyText("Truy vấn kết quả VNPay")} command={command} path={`/payment-intents/${r.id}/query`} />}
        {manager && r.status === 'RECONCILIATION' && <Action row={r} action="RECONCILE" label={copyText("Đối soát vào kỳ đã chọn")} command={command}
          data={{ period_id: periodId }} path={`/payment-intents/${r.id}/reconcile`} />}
      </div>
    </>;
    }}</Records>;

  return <Page className="resident-payment-page" heading={manager ? 'h2' : 'h1'} title={manager ? copyText("Phí và đối soát thanh toán") : copyText("Thanh toán")}
    description={copyText(manager ? 'Đối soát khoản thu trực tuyến theo hóa đơn.'
      : paymentOnly ? 'Các hóa đơn cần thanh toán của căn hộ bạn được ủy quyền.' : 'Chọn cách thanh toán phù hợp cho từng hóa đơn.')}
    onRefresh={() => { setPaymentIssue(''); refresh(); onDebtChange?.(); }}><State state={command} />
    {!showingFocusedIntent && <><State state={invoices} /><State state={intents} /></>}
    <State state={{ error: onlineCommand.error }} />
    {paymentIssue && <p role="alert" className="portal-error">{copyText(paymentIssue)}</p>}
    {manager && (onBackToOverview || (showingFocusedIntent && onSelectIntent)) && <div className="portal-actions">
      {onBackToOverview && <button type="button" className="button-secondary" onClick={onBackToOverview}><ArrowLeft size={16} aria-hidden="true" />{copyText('Quay lại Tổng quan')}</button>}
      {showingFocusedIntent && onSelectIntent && <button type="button" className="button-secondary" onClick={() => onSelectIntent('')}>{copyText('Quay lại danh sách giao dịch')}</button>}
    </div>}
    {showingFocusedIntent && <>
      {!focusedIntent && (focusedIntentDetail.loading || focusedIntentDetail.error) && <State state={focusedIntentDetail} />}
      {!focusedIntent && !focusedIntentDetail.loading && !focusedIntentDetail.error && !intents.loading && (
        <p role="status" className="surface portal-empty">{copyText('Không tìm thấy giao dịch trong phạm vi được cấp quyền.')}</p>
      )}
      {focusedIntent && <section className="surface portal-record portal-focused-record" aria-label={copyText('Giao dịch thanh toán đang chọn')}>
        <div className="portal-record-head">
          <div>
            <p className="resident-eyebrow">{copyText('Giao dịch thanh toán trực tuyến')}</p>
            <h3 ref={focusedIntentHeading} tabIndex={-1}>{phrase('Giao dịch đối soát · {0}', focusedIntent.reference)}</h3>
          </div>
          <Badge status={focusedIntent.status} />
        </div>
        <dl className="portal-facts">
          <div><dt>{copyText('Số tiền')}</dt><dd>{money(focusedIntent.amount_vnd)}</dd></div>
          <div><dt>{copyText('Phương thức')}</dt><dd>{focusedIntent.provider === 'VIETQR' ? 'VietQR' : 'VNPay'}</dd></div>
          {focusedUnitLabel && <div><dt>{copyText('Căn hộ')}</dt><dd>{focusedUnitLabel}</dd></div>}
          {focusedCoveredCodes && <div><dt>{copyText('Hóa đơn')}</dt><dd>{focusedCoveredCodes}{focusedIntent.allow_partial ? copyText(' · Thanh toán một phần') : ''}</dd></div>}
          <div><dt>{copyText('Mã đối chiếu')}</dt><dd>{focusedIntent.reference}</dd></div>
          <div><dt>{copyText('Thời điểm tạo')}</dt><dd>{when(focusedIntent.created_at)}</dd></div>
          {focusedIntent.provider_transaction && <div><dt>{copyText('Mã giao dịch cổng')}</dt><dd>{focusedIntent.provider_transaction}</dd></div>}
          {focusedIntent.provider_amount_vnd != null && <div><dt>{copyText('Số tiền cổng ghi nhận')}</dt><dd>{money(focusedIntent.provider_amount_vnd)}</dd></div>}
          {focusedIntent.provider_received_at && <div><dt>{copyText('Thời điểm nhận tiền')}</dt><dd>{when(focusedIntent.provider_received_at)}</dd></div>}
          {focusedIntent.payment_id && <div><dt>{copyText('Biên nhận')}</dt><dd>{focusedIntent.payment_id}</dd></div>}
        </dl>
        {focusedIntent.status === 'RECONCILIATION' && <>
          <PeriodSelector client={client} value={periodId} onChange={setPeriodId} buildingId={activePeriodBuildingId} />
          <div className="portal-actions">
            <Action row={focusedIntent} action="RECONCILE" label={copyText("Đối soát vào kỳ đã chọn")} command={command}
              data={{ period_id: periodId }} path={`/payment-intents/${focusedIntent.id}/reconcile`} />
            {!focusedIntent.payment_id && focusedIntent.provider !== 'VIETQR' && intents.data?.configured &&
              <Action row={focusedIntent} action="QUERY" label={copyText("Truy vấn kết quả VNPay")} command={command} path={`/payment-intents/${focusedIntent.id}/query`} />}
          </div>
        </>}
        {focusedIntent.status !== 'RECONCILIATION' && !focusedIntent.payment_id && focusedIntent.provider !== 'VIETQR'
          && ['PENDING', 'EXPIRED', 'FAILED'].includes(focusedIntent.status) && intents.data?.configured && (
          <div className="portal-actions">
            <Action row={focusedIntent} action="QUERY" label={copyText("Truy vấn kết quả VNPay")} command={command} path={`/payment-intents/${focusedIntent.id}/query`} />
          </div>
        )}
        {focusedIntent.status === 'PAID' && (
          <p role="status" className="portal-notice">{copyText('Giao dịch đã được đối soát và ghi nhận khoản thu.')}</p>
        )}
      </section>}
    </>}
    {!showingFocusedIntent && vietqrCheckout && <VietQrCheckout key={vietqrCheckout.id} client={client} checkout={vietqrCheckout} invoice={checkoutInvoice}
      invoiceLabel={checkoutInvoiceLabel}
      busy={onlineCommand.busy} onShowCode={canReplayCheckout ? (_inv, current) => {
        if (current?.allow_partial || (current?.invoice_ids && current.invoice_ids.length > 1)) {
          paySelected(checkoutInvoices, current.allow_partial ? String(current.amount_vnd) : '');
        } else if (checkoutInvoice) {
          payOnline(checkoutInvoice);
        }
      } : undefined}
      onSettled={result => {
        setVietqrCheckout(current => current?.id === result.id ? {
          ...current, status: result.status, provider_amount_vnd: result.provider_amount_vnd,
        } : current);
        refresh();
        if (result.status === 'PAID') onDebtChange?.();
      }} />}
    {!showingFocusedIntent && !manager && gatewayConfigured && payableInvoices.length > 0 && <details className="surface portal-payment-history portal-flexible-payment" open={flexOpen}
      onToggle={event => setFlexOpen(event.currentTarget.open)}>
      <summary>{copyText(payableInvoices.length > 1 ? 'Thanh toán gộp nhiều hóa đơn hoặc trả một phần' : 'Tùy chọn thanh toán một phần hóa đơn')}</summary>
      <div className="portal-form">
        {payableInvoices.length > 1 && <fieldset className="portal-permissions">
          <legend>{copyText('Chọn các hóa đơn muốn gộp thanh toán')}</legend>
          {payableInvoices.map(item => <label key={item.id}>
            <input type="checkbox" checked={effectiveSelectedIds.includes(item.id)} onChange={event => {
              const checked = event.target.checked;
              setSelectedIds( checked ? [...new Set([...effectiveSelectedIds, item.id])] : effectiveSelectedIds.filter(id => id !== item.id));
            }} />
            <span>{item.invoice_number || item.id} · {money(item.outstanding_vnd)}</span>
          </label>)}
        </fieldset>}
        <p>{phrase('Đã chọn {0} hóa đơn · Tổng còn phải trả: ', selectedInvoices.length)}<strong>{money(selectedTotal)}</strong></p>
        <Field label={copyText('Số tiền muốn thanh toán (VND, để trống nếu trả đủ)')} type="number" min="1" max={selectedTotal || undefined}
          step="1" value={partialAmount} onChange={event => setPartialAmount(event.target.value)} />
        <button type="button" className="resident-primary portal-payment-action" disabled={onlineCommand.busy || selectedInvoices.length === 0}
          aria-busy={onlineCommand.busy} onClick={() => paySelected()}>
          <OnlineIcon size={18} aria-hidden="true" />
          {copyText(vietqrConfigured ? 'Tạo mã thanh toán theo lựa chọn' : 'Chuyển đến cổng thanh toán')}
        </button>
      </div>
    </details>}
    {!showingFocusedIntent && manager && <PeriodSelector client={client} value={periodId} onChange={setPeriodId} buildingId={activePeriodBuildingId} />}
    {!showingFocusedIntent && !invoices.loading && !invoices.error && (manager
      ? <Records items={invoiceRows} empty={copyText(!unitId ? 'Chọn căn hộ để xem hóa đơn.' : 'Chưa có hóa đơn được phát hành.')}>{renderInvoice}</Records>
      : <>
        {focusedInvoice && <Records items={[focusedInvoice]}>{renderInvoice}</Records>}
        {openInvoices.length > 0 && <Records items={openInvoices}>{renderInvoice}</Records>}
        {!focusedInvoice && openInvoices.length === 0 && <p className="surface portal-empty">{copyText('Căn hộ hiện không còn hóa đơn nào cần thanh toán.')}</p>}
        {closedInvoices.length > 0 && <details className="portal-payment-history">
          <summary>{phrase('Hóa đơn đã kết thúc ({0})', closedInvoices.length)}</summary>
          <Records items={closedInvoices}>{renderInvoice}</Records>
        </details>}
      </>)}
    {!showingFocusedIntent && !intents.loading && !intents.error && (manager
      ? <>
        <h2>{copyText('Lịch sử lệnh thanh toán')}</h2>
        {(intentRows.length > 0 || hasIntentFilter) && <div className="surface portal-intent-filters">
          <div className="resident-filter-chips" role="group" aria-label={copyText('Lọc trạng thái giao dịch thanh toán')}>
            {PAYMENT_INTENT_FILTERS.map(([key, label]) => (
              <button
                key={key}
                type="button"
                className={`capabilities-filter-chip${intentStatusFilter === key ? ' is-selected' : ''}`}
                aria-pressed={intentStatusFilter === key}
                onClick={() => updateIntentFilter({ status: key })}
              >
                {copyText(label)} ({intentFilterCounts[key] ?? 0})
              </button>
            ))}
          </div>
          <div className="resident-filter-search-row">
            <label className="resident-filter-search">
              <Search size={15} aria-hidden="true" />
              <input
                type="search"
                aria-label={copyText('Tìm giao dịch theo mã đối chiếu hoặc mã giao dịch')}
                placeholder={copyText('Tìm mã đối chiếu, mã giao dịch…')}
                value={intentQueryFilter}
                onChange={event => updateIntentFilter({ query: event.target.value })}
              />
            </label>
            {hasIntentFilter && <button type="button" className="button-text" onClick={() => updateIntentFilter(DEFAULT_PAYMENT_INTENT_FILTER)}>{copyText('Xóa bộ lọc')}</button>}
          </div>
        </div>}
        {intentRows.length > 0 && visibleIntentRows.length === 0
          ? <div className="surface portal-empty"><p>{copyText(intentStatusFilter === 'RECONCILIATION' ? 'Không còn giao dịch cần đối soát trong phạm vi đang lọc.' : 'Không có giao dịch phù hợp bộ lọc đang chọn.')}</p><button type="button" className="button-secondary" onClick={() => updateIntentFilter(DEFAULT_PAYMENT_INTENT_FILTER)}>{copyText('Xem tất cả giao dịch')}</button></div>
          : history}
      </>
      : intentRows.length > 0 && <details className="portal-payment-history">
        <summary>{phrase('Lịch sử giao dịch trực tuyến ({0})', intentRows.length)}</summary>
        {history}
      </details>)}
    {!showingFocusedIntent && !paymentOnly && <><h2>{copyText(manager ? "Nguồn phí đã đăng ký" : "Các khoản phí định kỳ của căn hộ")}</h2><State state={sources} />{!sources.loading && !sources.error && <Records items={sources.data?.items}>{r => <><h3>{copyText(r.description)}</h3><Badge status={r.status} /><p>{money(r.amount_vnd)}{r.recurring ? copyText("/kỳ") : copyText("/lượt")}{copyText(" · Hiệu lực ")}{r.valid_from}{r.valid_to ? ` → ${r.valid_to}` : ''}</p><p>{copyText(manager ? "Đã lập " : "Đã xuất ")}{r.postings?.length || 0}{copyText(" hóa đơn.")}</p>{r.recurring && <ul>{r.intervals?.map(interval => <li key={interval.id}>{copyText("Thu phí từ ")}{interval.starts_on}{interval.ends_on ? phrase(" đến trước {0}", interval.ends_on) : copyText(" đến khi có thay đổi")} · {money(interval.amount_vnd)}{copyText("/kỳ.")}</li>)}</ul>}{manager && <FeeSourcePreview key={`${r.id}:${r.version}:${periodId}`} client={client} row={r} periodId={periodId} command={command} />}</>}</Records>}
      <PortalAdjustmentPanel client={client} unitId={unitId} invoices={invoices.data?.items} intents={intents.data?.items} periodId={periodId} manager={manager} />
    </>}
  </Page>;
}

export function DepositsPanel({ client, unitId, manager = false }) {
  const state = usePortalData(client, '/deposits', { unit_id: unitId }); const command = usePortalCommand(client, state.refresh);
  const dossiers = usePortalData(client, '/dossiers', { unit_id: unitId }, manager);
  const [setup, setSetup] = useState({ dossier_id: '', required_vnd: '', reason: '' }); const [move, setMove] = useState({ action: 'RECEIVE', amount_vnd: '', reference: '', reason: '' });
  return <Page title={copyText("Hồ sơ cọc")} description={copyText(manager ? "Tiền đặt cọc được giữ bảo đảm cho hợp đồng thuê, cải tạo hoặc đặt tiện ích. Theo dõi tiền thực nhận, khấu trừ, giải tỏa và hoàn trả theo chứng từ." : "Tiền đặt cọc được giữ bảo đảm khi thuê căn hộ, cải tạo hoặc đặt tiện ích và hoàn lại sau khi nghiệm thu. Theo dõi số tiền đã nộp, khấu trừ và phần được hoàn.")} onRefresh={state.refresh}><State state={state} /><State state={command} />
    {manager && <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); const row = dossiers.data?.items?.find(r => r.id === setup.dossier_id); if (row) await command.run(`/dossiers/${row.id}/deposit`, { action: 'CONFIGURE', expected_version: row.version, reason: setup.reason, data: { required_vnd: Number(setup.required_vnd) } }); }}><h2>{copyText("Thiết lập cọc cải tạo")}</h2><State state={dossiers} /><div className="portal-grid"><Field label={copyText("Hồ sơ cải tạo")}><select value={setup.dossier_id} onChange={e => setSetup(v => ({ ...v, dossier_id: e.target.value }))} required><option value="">{copyText("Chọn hồ sơ")}</option>{dossiers.data?.items?.filter(r => r.kind === 'RENOVATION' && ['SUBMITTED', 'WAITING_INFO'].includes(r.status)).map(r => <option key={r.id} value={r.id}>{r.title}</option>)}</select></Field><Field label={copyText("Số tiền cọc yêu cầu (VND)")} type="number" min="0" max="9999999999" value={setup.required_vnd} onChange={e => setSetup(v => ({ ...v, required_vnd: e.target.value }))} required /><Field label={copyText("Căn cứ áp dụng")} minLength={3} value={setup.reason} onChange={e => setSetup(v => ({ ...v, reason: e.target.value }))} required /></div><button className="resident-primary" disabled={command.busy}>{copyText("Thiết lập cọc")}</button></form>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{({ LEASE: 'Cọc hợp đồng thuê', RENOVATION: 'Cọc cải tạo', BOOKING: 'Cọc tiện ích', SERVICE: 'Cọc dịch vụ' })[r.source_kind] || copyText("Hồ sơ cọc")}</h2><Badge status={r.status} /></div><p>{copyText("Yêu cầu ")}{money(r.required_vnd)}{copyText(" · Đang giữ ")}{money(r.balance_vnd)}{copyText(" · Được hoàn ")}{money(r.refundable_vnd)}</p><ol className="portal-history">{r.movements?.map(m => <li key={m.id}><strong>{when(m.created_at)} · {m.reference}</strong><span>{{ RECEIVE: 'Nhận cọc', DEDUCT: 'Khấu trừ', RELEASE: 'Giải tỏa', REFUND: 'Hoàn trả' }[m.kind]} {money(m.amount_vnd)} · {m.reason}</span></li>)}</ol>{manager && r.status !== 'CLOSED' && <form className="portal-action-form" onSubmit={async e => { e.preventDefault(); await command.run(`/deposits/${r.id}/actions`, { ...move, amount_vnd: Number(move.amount_vnd), expected_version: r.version }); }}><div className="portal-grid"><Field label={copyText("Nghiệp vụ")}><select value={move.action} onChange={e => setMove(v => ({ ...v, action: e.target.value }))}>{[['RECEIVE', 'Nhận cọc']].map(([key, title]) => <option key={key} value={key}>{copyText(title)}</option>)}</select></Field><Field label={copyText("Số tiền (VND)")} type="number" min="1" value={move.amount_vnd} onChange={e => setMove(v => ({ ...v, amount_vnd: e.target.value }))} required /><Field label={copyText("Mã chứng từ")} minLength={3} maxLength={150} value={move.reference} onChange={e => setMove(v => ({ ...v, reference: e.target.value }))} required /><Field label={copyText("Lý do / căn cứ")} minLength={3} value={move.reason} onChange={e => setMove(v => ({ ...v, reason: e.target.value }))} required /></div><button className="resident-primary" disabled={command.busy}>{copyText("Ghi nhận nghiệp vụ")}</button></form>}</>}</Records>}
  </Page>;
}

function saveDownload(result) { const url = URL.createObjectURL(result.blob); const link = document.createElement('a'); link.href = url; link.download = result.filename; link.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }

export function InvoiceDownloads({ client, invoice, unitId = invoice.unit_id }) {
  if (invoice.electronic_invoice_available) {
    return <div className="portal-actions" role="group" aria-label={copyText('Tải hóa đơn điện tử')}>
      <InvoiceDownloadButton client={client} invoiceId={invoice.id} unitId={unitId}
        fileFormat="pdf" label="Tải hóa đơn điện tử (PDF)" primary />
      <InvoiceDownloadButton client={client} invoiceId={invoice.id} unitId={unitId}
        fileFormat="xml" label="Tải tệp gốc (XML)" />
    </div>;
  }
  if (!invoice.download_available) return null;
  return <div className="portal-actions">
    <InvoiceDownloadButton client={client} invoiceId={invoice.id} unitId={unitId}
      fileFormat="docx" label="Tải bảng đối chiếu thanh toán (Word)" />
    <p>{copyText('Chưa có tệp hóa đơn điện tử để tải.')}</p>
  </div>;
}

function InvoiceDownloadButton({ client, invoiceId, unitId, fileFormat, label, primary }) {
  const request = useRef(null);
  const [state, setState] = useState({});
  useEffect(() => () => request.current?.abort(), []);

  const download = async () => {
    if (request.current) return;
    const controller = new AbortController();
    request.current = controller;
    setState({ loading: true });
    try {
      const file = await client.downloadInvoice(invoiceId, unitId, { fileFormat, signal: controller.signal });
      if (!controller.signal.aborted) {
        saveDownload(file);
        setState({});
      }
    } catch (error) {
      if (!controller.signal.aborted) setState({ error });
    } finally {
      request.current = null;
    }
  };

  return <div>
    <button type="button" className={primary ? 'button-primary' : 'button-secondary'} onClick={download}
      disabled={state.loading} aria-busy={!!state.loading}>
      {copyText(state.loading ? 'Đang tải…' : label)}
    </button>
    <State state={{ error: state.error }} />
  </div>;
}

export function DocumentsPanel({ client, unitId, buildingId, manager = false }) {
  const state = usePortalData(client, '/documents', { unit_id: unitId }); const command = usePortalCommand(client, state.refresh);
  const [selected, setSelected] = useState([]);
  const [file, setFile] = useState(null); const [title, setTitle] = useState(''); const [replaces, setReplaces] = useState(''); const [downloadError, setDownloadError] = useState(null);
  const [fileError, setFileError] = useState(null); const [downloadBusy, setDownloadBusy] = useState(false);
  const fileInput = useRef(null); const pendingDownload = useRef(null);
  useEffect(() => () => pendingDownload.current?.abort(), [client, unitId, buildingId]);
  const selectFile = e => {
    const selectedFile = e.target.files?.[0]; setFileError(null); setFile(null);
    if (!selectedFile) return;
    if (!['application/pdf', 'image/png', 'image/jpeg'].includes(selectedFile.type) || selectedFile.size <= 0 || selectedFile.size > 10 * 1024 * 1024) {
      setFileError(new Error('Chọn tệp PDF, PNG hoặc JPEG không rỗng, tối đa 10 MB.')); e.target.value = ''; return;
    }
    setFile(selectedFile);
  };
  const download = async load => {
    if (pendingDownload.current) return;
    const controller = new AbortController(); pendingDownload.current = controller; setDownloadBusy(true); setDownloadError(null);
    try { const result = await load(controller.signal); if (!controller.signal.aborted) saveDownload(result); }
    catch (error) { if (!controller.signal.aborted && error.name !== 'AbortError') setDownloadError(error); }
    finally { if (pendingDownload.current === controller) { pendingDownload.current = null; if (!controller.signal.aborted) setDownloadBusy(false); } }
  };
  return <Page title={copyText("Tài liệu")} description={copyText(manager ? "Tài liệu riêng theo căn hộ, có lịch sử phiên bản và quyền tải xuống." : "Lưu trữ giấy tờ của căn hộ và tải xuống bất cứ lúc nào.")} onRefresh={state.refresh}><State state={state} /><State state={command} /><State state={{ error: downloadError }} /><State state={{ error: fileError }} /><button className="button-secondary" disabled={downloadBusy || !selected.length} onClick={() => download(signal => client.downloadDocumentBundle(selected, unitId, { signal }))}>{copyText("Xuất bộ hồ sơ đã chọn")}</button>
    <form className="surface portal-form" onSubmit={async e => { e.preventDefault(); if (file && await command.run('/documents', { title, unit_id: unitId, building_id: unitId ? undefined : buildingId, replaces_id: replaces || undefined }, file)) { setFile(null); if (fileInput.current) fileInput.current.value = ''; setTitle(''); setReplaces(''); } }}><div className="portal-grid"><Field label={copyText("Tên tài liệu")} value={title} onChange={e => setTitle(e.target.value)} minLength={3} maxLength={200} required /><Field label={copyText("Tệp PDF / PNG / JPEG (tối đa 10 MB)")}><input ref={fileInput} type="file" accept="application/pdf,image/png,image/jpeg" onChange={selectFile} required /></Field><Field label={copyText(manager ? "Thay phiên bản của" : "Cập nhật thay cho tài liệu cũ")}><select value={replaces} onChange={e => setReplaces(e.target.value)}><option value="">{copyText("Tài liệu mới")}</option>{state.data?.items?.map(r => <option key={r.id} value={r.id}>{phrase(manager ? "{0} · phiên bản {1}" : "{0} (bản cập nhật {1})", r.title, r.content_version)}</option>)}</select></Field></div><button className="resident-primary" disabled={command.busy || !file || (!unitId && !buildingId)}>{copyText("Tải tài liệu")}</button></form>
    {!state.loading && !state.error && <Records items={state.data?.items}>{r => <><div className="portal-record-head"><h2>{r.title}</h2><label><input type="checkbox" checked={selected.includes(r.id)} onChange={e => setSelected(v => e.target.checked ? [...v, r.id] : v.filter(id => id !== r.id))} />{copyText(" Chọn xuất hồ sơ")}</label><Badge status={r.revoked_at ? 'REVOKED' : r.published ? 'PUBLISHED' : 'DRAFT'} /></div><p>{phrase(manager ? "Phiên bản {0} · " : "Bản cập nhật {0} · ", r.content_version)}{Math.ceil(r.size_bytes / 1024)} KB · {when(r.created_at)}</p><div className="portal-actions"><button type="button" className="button-secondary" disabled={downloadBusy} onClick={() => download(signal => client.downloadPortalDocument(r.id, unitId, { signal }))}>{copyText("Tải xuống")}</button>{manager && !r.revoked_at && <><Action row={r} action={r.published ? 'WITHDRAW' : 'PUBLISH'} label={r.published ? copyText("Ngừng công bố") : copyText("Công bố")} path={`/documents/${r.id}/actions`} command={command} /><Action row={r} action="REVOKE" label={copyText("Thu hồi tài liệu")} path={`/documents/${r.id}/actions`} command={command} /><ParameterAction row={r} verb="VERIFY" label={copyText("Xác minh & thời hạn")} path={`/documents/${r.id}/actions`} command={command} fields={[["expires_on", "date", false], ["retain_until", "date", false]]} /><Action row={r} action="INCOMPLETE" label={copyText("Yêu cầu bổ sung")} path={`/documents/${r.id}/actions`} command={command} /><Action row={r} action="ARCHIVE" label={copyText("Kết thúc lưu giữ")} path={`/documents/${r.id}/actions`} command={command} /></>}</div></>}</Records>}
  </Page>;
}

const initialContentForm = {
  kind: 'NOTICE', title: '', body: '', publish_at: '', starts_at: '', ends_at: '', document_id: '',
  options: '', confirmed_rule_reference: '', capacity: '', assistant_knowledge: false,
};

const contentKinds = [
  ['NOTICE', 'Thông báo'], ['OUTAGE', 'Mất điện / nước'], ['MAINTENANCE', 'Bảo trì'],
  ['EVENT', 'Hoạt động cộng đồng'], ['SURVEY', 'Khảo sát'], ['VOTE', 'Biểu quyết'],
  ['MEETING', 'Biên bản & quyết định họp'], ['GUIDE', 'Cẩm nang'],
];

function ContentCoverEditor({ row, command, actionPath }) {
  const [file, setFile] = useState(null);
  const [alt, setAlt] = useState(row.image_alt || '');
  const valid = file && ['image/jpeg', 'image/png'].includes(file.type) && file.size > 0 && file.size <= 5 * 1024 * 1024;
  return <div className="content-cover-editor">
    <form className="portal-action-form" onSubmit={event => {
      event.preventDefault();
      if (valid) void command.run('/content/image', { contentId: row.id, expected_version: row.version, alt }, file);
    }}>
      <Field label={copyText('Ảnh bìa bản tin')}><input type="file" accept="image/png,image/jpeg" disabled={command.busy}
        onChange={event => { setFile(event.target.files?.[0] || null); command.clearFeedback(); }} /></Field>
      <p className="portal-help">{copyText('Chọn một ảnh PNG hoặc JPEG tối đa 5 MB.')}</p>
      {file && !valid && <p className="portal-error" role="alert">{copyText('Hãy chọn ảnh PNG hoặc JPEG hợp lệ, tối đa 5 MB.')}</p>}
      <Field label={copyText('Mô tả ảnh')} value={alt} maxLength={200} disabled={command.busy}
        onChange={event => setAlt(event.target.value)} />
      <button type="submit" className="button-secondary" disabled={!valid || command.busy}>{copyText('Lưu ảnh bìa')}</button>
    </form>
    {row.image_mime_type && <Action row={row} action="REMOVE_IMAGE" label={copyText('Gỡ ảnh bìa')} command={command} path={actionPath} />}
  </div>;
}

export function ContentPanel({ client, unitId, buildingId, manager = false, canApprove = false, accountId }) {
  const state = usePortalData(client, '/content', { unit_id: unitId, building_id: manager ? buildingId : undefined });
  const command = usePortalCommand(client, state.refresh, (file, { contentId, ...params }, options) =>
    client.uploadPortalContentImage(contentId, file, params, options));
  const docs = usePortalData(client, '/documents', { unit_id: unitId }, manager);
  const [form, setForm] = useState(initialContentForm);
  const [onlyPending, setOnlyPending] = useState(false);
  const [draftId, setDraftId] = useState(null);
  const draftHeading = useRef(null);
  const set = field => event => setForm(values => ({ ...values, [field]: event.target.value }));
  const requiresBuildingScope = manager && !canApprove && !buildingId && !unitId;
  const pendingCount = state.data?.items?.filter(row => row.status === 'SUBMITTED').length || 0;
  const items = state.data?.items?.filter(row => !onlyPending || row.status === 'SUBMITTED');

  useEffect(() => {
    if (draftId && draftHeading.current) {
      draftHeading.current.focus();
      setDraftId(null);
    }
  }, [draftId, state.data]);

  async function saveDraft(event) {
    event.preventDefault();
    const policy = {
      ...(['SURVEY', 'VOTE'].includes(form.kind) ? { options: form.options.split('\n').map(value => value.trim()).filter(Boolean) } : {}),
      ...(form.confirmed_rule_reference ? { confirmed_rule_reference: form.confirmed_rule_reference } : {}),
      ...(form.capacity ? { capacity: Number(form.capacity) } : {}),
      ...(form.kind === 'GUIDE' && !unitId && form.assistant_knowledge ? { assistant_knowledge: true } : {}),
    };
    const row = await command.run('/content', {
      kind: form.kind, title: form.title, body: form.body, policy, unit_id: unitId || null,
      building_id: buildingId || null, document_id: form.document_id || null,
      publish_at: new Date(form.publish_at).toISOString(),
      starts_at: form.starts_at ? new Date(form.starts_at).toISOString() : null,
      ends_at: form.ends_at ? new Date(form.ends_at).toISOString() : null,
    });
    if (row?.id) {
      setOnlyPending(false);
      setDraftId(row.id);
      setForm(initialContentForm);
    }
  }

  return <Page title={copyText(manager ? 'Nội dung cư dân' : 'Cẩm nang & lịch')}
    description={copyText(manager
      ? 'Soạn thông báo, bản tin và lịch hoạt động trong phạm vi được giao.'
      : 'Sổ tay cư dân, lịch sinh hoạt cộng đồng và thông báo bảo trì, tạm ngưng điện nước.')}
    onRefresh={state.refresh}>
    <State state={state} /><State state={command} />
    {!manager && <ResidentOperationalDossiers client={client} unitId={unitId} />}
    {manager && <form className="surface portal-form" onSubmit={saveDraft}>
      <h2>{copyText('Soạn bản tin')}</h2>
      <div className="portal-grid">
        <Field label={copyText('Loại nội dung')}><select value={form.kind} onChange={set('kind')}>
          {contentKinds.map(([value, label]) => <option key={value} value={value}>{copyText(label)}</option>)}
        </select></Field>
        <Field label={copyText('Tiêu đề')} value={form.title} onChange={set('title')} minLength={3} maxLength={200} required />
        <Field label={copyText('Công bố từ')} type="datetime-local" value={form.publish_at} onChange={set('publish_at')} required />
        <Field label={copyText('Lịch bắt đầu')} type="datetime-local" value={form.starts_at} onChange={set('starts_at')} />
        <Field label={copyText('Lịch kết thúc')} type="datetime-local" value={form.ends_at} onChange={set('ends_at')} />
        <Field label={copyText('Tài liệu đính kèm')}><select value={form.document_id} onChange={set('document_id')}>
          <option value="">{copyText('Không đính kèm')}</option>
          {docs.data?.items?.filter(row => row.published).map(row => <option key={row.id} value={row.id}>{row.title}</option>)}
        </select></Field>
      </div>
      {form.kind === 'GUIDE' && !unitId && <label>
        <input type="checkbox" checked={form.assistant_knowledge}
          onChange={event => setForm(values => ({ ...values, assistant_knowledge: event.target.checked }))} /> {copyText('Dùng làm nguồn cho GreenAssistant')}
      </label>}
      {['SURVEY', 'VOTE'].includes(form.kind) && <Field label={copyText('Lựa chọn (mỗi dòng một lựa chọn)')}>
        <textarea value={form.options} onChange={set('options')} required />
      </Field>}
      {form.kind === 'VOTE' && <Field label={copyText('Căn cứ quy trình biểu quyết đã xác nhận')} value={form.confirmed_rule_reference} onChange={set('confirmed_rule_reference')} minLength={3} maxLength={300} required />}
      {form.kind === 'EVENT' && <Field label={copyText('Số người tối đa')} type="number" min="1" value={form.capacity} onChange={set('capacity')} />}
      <Field label={copyText('Nội dung')}><textarea rows={5} minLength={3} maxLength={20000} value={form.body} onChange={set('body')} required /></Field>
      <p className="portal-help">{copyText(requiresBuildingScope
        ? 'Chọn tòa nhà hoặc căn hộ trong phạm vi trước khi lưu nội dung.'
        : 'Sau khi lưu bản nháp, bạn có thể thêm ảnh bìa trước khi trình Giám đốc duyệt.')}</p>
      <button className="resident-primary" disabled={command.busy || requiresBuildingScope}>{copyText('Lưu bản nháp')}</button>
    </form>}
    {manager && canApprove && <div className="portal-actions" role="group" aria-label={copyText('Lọc bản tin theo trạng thái')}>
      <button type="button" className="button-secondary" aria-pressed={!onlyPending} onClick={() => setOnlyPending(false)}>{copyText('Tất cả nội dung')}</button>
      <button type="button" className="button-secondary" aria-pressed={onlyPending} onClick={() => setOnlyPending(true)}>
        {phrase('Chờ Giám đốc duyệt ({0})', pendingCount)}
      </button>
    </div>}
    {!state.loading && !state.error && <Records items={items}>{row => {
      const actionPath = '/content/' + row.id + '/actions';
      const recordVersion = row.id + ':' + row.version;
      const editable = ['DRAFT', 'REJECTED'].includes(row.status);
      const independentReviewer = canApprove && row.account_id !== accountId;
      return <TranslatedRecord client={client} resourceType="PORTAL_CONTENT" resourceId={row.id} version={row.version || 1}
        unitId={unitId} original={{ title: row.title, body: row.body }}>
        {({ values, controls }) => <>
          <div className="portal-record-head">
            <h2 ref={draftId === row.id ? draftHeading : null} tabIndex={draftId === row.id ? -1 : undefined}>{values.title}</h2>
            {manager && <Badge status={row.status} />}
          </div>
          <p>{when(row.publish_at)}{row.starts_at ? phrase(' · Lịch: {0} → {1}', when(row.starts_at), when(row.ends_at)) : ''}</p>
          {controls}
          {row.image_mime_type && (manager || row.status !== 'WITHDRAWN') && <PortalContentCover
            key={'cover:' + recordVersion} client={client} row={row} unitId={unitId} />}
          <p className="portal-content-body">{values.body}</p>
          {manager && row.status === 'REJECTED' && row.change_reason && <p className="portal-help">{phrase('Lý do trả lại: {0}', row.change_reason)}</p>}
          {row.document_id && <p>{copyText('Xem tài liệu đính kèm trong mục Tài liệu.')}</p>}
          {manager && editable && <ContentCoverEditor key={'editor:' + recordVersion} row={row} command={command} actionPath={actionPath} />}
          {manager && <div className="portal-actions">
            {editable && <Action row={row} action="SUBMIT" label={copyText('Trình Giám đốc duyệt')} command={command} path={actionPath} />}
            {independentReviewer && row.status === 'SUBMITTED' && <>
              <Action row={row} action="APPROVE" label={copyText('Duyệt bản tin')} command={command} path={actionPath} />
              <Action row={row} action="REJECT" label={copyText('Trả lại để chỉnh sửa')} command={command} path={actionPath} />
            </>}
            {row.status === 'APPROVED' && <Action row={row} action="PUBLISH" label={copyText('Công bố')} command={command} path={actionPath} />}
            {independentReviewer && row.status === 'APPROVED' && <Action row={row} action="APPROVE" label={copyText('Duyệt lại')} command={command} path={actionPath} />}
            {row.status === 'PUBLISHED' && <>
              <Action row={row} action="WITHDRAW" label={copyText('Ngừng công bố')} command={command} path={actionPath} />
              <Action row={row} action="CLOSE" label={copyText('Kết thúc tiếp nhận')} command={command} path={actionPath} />
            </>}
          </div>}
          <ContentExecution key={recordVersion} client={client} row={row} unitId={unitId} manager={manager} canApprove={canApprove} onDone={state.refresh} />
          {['EVENT', 'SURVEY', 'VOTE'].includes(row.kind) && <CommunityParticipation client={client} row={row} unitId={unitId} buildingId={buildingId} manager={manager} />}
        </>}
      </TranslatedRecord>;
    }}</Records>}
  </Page>;
}

export function SettingsPanel({ client, onChangePassword, onLogoutAll, children }) {
  const [form, setForm] = useState({ currentPassword: '', newPassword: '', confirm: '' }); const [state, setState] = useState({});
  return <Page title={copyText("Tài khoản")} description={copyText("Quản lý thông tin đăng nhập, ngôn ngữ và chế độ hiển thị.")}>{children}<DisplaySettings /><State state={state} /><AccountProfilePanel client={client} onSessionEnded={onLogoutAll} /><NotificationPreferences client={client} /><form className="surface portal-form" onSubmit={async e => { e.preventDefault(); if (form.newPassword !== form.confirm) { setState({ error: new Error('Mật khẩu nhập lại chưa khớp.') }); return; } setState({ loading: true }); try { await onChangePassword(form); setState({}); } catch (error) { setState({ error }); } }}><div className="portal-grid"><Field label={copyText("Mật khẩu hiện tại")} type="password" autoComplete="current-password" value={form.currentPassword} onChange={e => setForm(v => ({ ...v, currentPassword: e.target.value }))} required /><Field label={copyText("Mật khẩu mới (ít nhất 12 ký tự)")} type="password" autoComplete="new-password" minLength={12} maxLength={128} value={form.newPassword} onChange={e => setForm(v => ({ ...v, newPassword: e.target.value }))} required /><Field label={copyText("Nhập lại mật khẩu mới")} type="password" autoComplete="new-password" value={form.confirm} onChange={e => setForm(v => ({ ...v, confirm: e.target.value }))} required /></div><button className="resident-primary" aria-busy={state.loading} disabled={state.loading}>{copyText(state.loading ? "Đang lưu…" : "Đổi mật khẩu")}</button></form><button className="button-secondary" disabled={state.loading} onClick={async () => { setState({ loading: true }); try { await client.logoutAllSessions(); onLogoutAll(); } catch (error) { setState({ error }); } }}>{copyText("Đăng xuất tất cả thiết bị")}</button></Page>;
}

export function RecoveryForm({ client }) {
  const [mode, setMode] = useState('request'); const [form, setForm] = useState({ username: '', request_id: '', token: '', new_password: '', confirm: '' }); const [state, setState] = useState({}); const set = field => e => setForm(v => ({ ...v, [field]: e.target.value }));
  return <section className="portal-recovery"><div className="portal-tabs"><button type="button" className="button-secondary" onClick={() => setMode('request')}>{copyText("Yêu cầu khôi phục")}</button><button type="button" className="button-secondary" onClick={() => setMode('complete')}>{copyText("Đã có mã khôi phục")}</button></div><State state={state} /><form className="portal-action-form" onSubmit={async e => { e.preventDefault(); setState({ loading: true }); try { if (mode === 'complete' && form.new_password !== form.confirm) throw new Error('Mật khẩu nhập lại chưa khớp.'); const result = mode === 'request' ? await client.requestAccountRecovery(form.username) : await client.completeAccountRecovery({ request_id: form.request_id, token: form.token, new_password: form.new_password }); setState({ notice: result.message }); setForm(v => ({ ...v, token: '', new_password: '', confirm: '' })); } catch (error) { setState({ error }); } }}>{mode === 'request' ? <Field label={copyText("Tên đăng nhập")} autoComplete="username" value={form.username} onChange={set('username')} required /> : <><Field label={copyText("Mã yêu cầu khôi phục")} value={form.request_id} onChange={set('request_id')} required /><Field label={copyText("Mã khôi phục một lần")} type="password" autoComplete="off" value={form.token} onChange={set('token')} required /><Field label={copyText("Mật khẩu mới (ít nhất 12 ký tự)")} type="password" autoComplete="new-password" minLength={12} maxLength={128} value={form.new_password} onChange={set('new_password')} required /><Field label={copyText("Nhập lại mật khẩu mới")} type="password" autoComplete="new-password" value={form.confirm} onChange={set('confirm')} required /></>}<button className="button-primary" disabled={state.loading}>{mode === 'request' ? copyText("Gửi yêu cầu") : copyText("Khôi phục tài khoản")}</button></form></section>;
}

export function RecoveryManagementPanel({ client }) {
  const state = usePortalData(client, '/recovery-requests');
  const [form, setForm] = useState({ reference: '', current_password: '' });
  const [result, setResult] = useState(null);
  const [command, setCommand] = useState({});

  async function verify(event, identifier) {
    event.preventDefault();
    setCommand({ loading: true });
    setResult(null);
    try {
      const response = await client.verifyAccountRecovery(identifier, form);
      setForm({ reference: '', current_password: '' });
      setResult(response);
      setCommand({});
      state.refresh();
    } catch (error) {
      setCommand({ error });
    }
  }

  return <Page title={copyText("Khôi phục tài khoản nhân viên và cư dân")} description={copyText("Xác minh danh tính để gửi mã đến địa chỉ thư điện tử đã xác minh của chủ tài khoản.")} onRefresh={state.refresh}>
    <State state={state} /><State state={command} />
    {result && <div className="portal-terms">
      <p>{phrase("Mã yêu cầu: {0} · Hết hạn ", result.request_id)}{when(result.expires_at)}</p>
      <p>{copyText(result.message)}</p>
      <button className="button-secondary" onClick={() => setResult(null)}>{copyText("Ẩn kết quả")}</button>
    </div>}
    {!state.loading && !state.error && <Records items={state.data?.items}>{row => <>
      <div className="portal-record-head"><h2>{row.username}</h2><Badge status={row.status} /></div>
      <form className="portal-action-form" onSubmit={event => verify(event, row.id)}>
        <Field label={copyText("Mã hồ sơ / căn cứ xác minh danh tính")} minLength={10} maxLength={300} value={form.reference} onChange={event => setForm(values => ({ ...values, reference: event.target.value }))} required />
        <Field label={copyText("Mật khẩu xác thực lại của người xử lý")} type="password" autoComplete="current-password" value={form.current_password} onChange={event => setForm(values => ({ ...values, current_password: event.target.value }))} required />
        <button className="resident-primary" disabled={command.loading}>{copyText("Xác minh và gửi mã")}</button>
      </form>
    </>}</Records>}
  </Page>;
}
