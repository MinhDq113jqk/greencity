import { messageLocale, codeLabel, errorMessage, message as copyText, phrase } from "../preferences/messages.js";
import { FeeVersionDrafts } from './FeeVersionDrafts';
import { FinancialControlPanel } from './FinancialControlPanel';
import { FeePublicationPanel } from './OperationalWorkspacePanel';
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { FeeSettingsOverview } from './FeeSettingsOverview';
import { PaymentMatchSuggestions } from './PaymentMatchSuggestions';
import { AlertCircle, Banknote, CircleDollarSign, FileText, Link2, LoaderCircle, Play, PlusCircle, ReceiptText, RefreshCw, RotateCcw, Settings2 } from 'lucide-react';

const commandKey = prefix => `${prefix}-${globalThis.crypto?.randomUUID?.() || `${Date.now()}-${Math.random().toString(16).slice(2)}`}`;
const formatVnd = value => new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND', maximumFractionDigits: 0 }).format(value || 0);
const formatTime = value => value ? new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short' }).format(new Date(value)) : '—';
const toIso = value => { const parsed = new Date(value); return Number.isNaN(parsed.valueOf()) ? '' : parsed.toISOString(); };
const toPaymentTime = value => {
  const parts = /^(\d{2})\/(\d{2})\/(\d{4})\s+(\d{2}):(\d{2})$/.exec(value.trim());
  if (!parts) return '';
  const [, day, month, year, hour, minute] = parts;
  const localTime = new Date(`${year}-${month}-${day}T${hour}:${minute}`);
  if (localTime.getDate() !== Number(day) || localTime.getHours() !== Number(hour)) return '';
  return localTime.toISOString();
};
const errorCopy = error => {
  if (error?.code === 'ERR-RUN-DUPLICATE') return 'Kỳ thu và biểu phí này đã có đợt tính phí trước đó. Hãy tải lại danh sách trước khi thao tác tiếp.';
  if (error?.code === 'ERR-POLICY-EFFECTIVE-NEXT-PERIOD') return 'Kỳ đang chốt giữ nguyên dữ liệu đã tính; hãy chọn ngày hiệu lực từ kỳ kế tiếp.';
  if (error?.code === 'ERR-PERIOD-PENDING') return copyText('Còn bản tính phí hoặc hồ sơ tài chính đang chờ xử lý trước khi chốt kỳ.');
  if (error?.code === 'ERR-CREDIT-USE-IN-PROGRESS') return copyText('Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.');
  if (error?.code === 'ERR-ALLOCATION-IN-PROGRESS') return copyText('Biên lai đã có đề nghị phân bổ đang xử lý. Hãy mở hồ sơ hiện có.');
  if (error?.code === 'ERR-DUPLICATE-PAYMENT') return copyText('Khoản thu này trùng số biên lai hoặc trùng mã tham chiếu của cùng phương thức thanh toán.');
  if (error?.code === 'ERR-PAYMENT-UNMATCHED') return copyText('Cần gắn khoản thu với tài khoản phí trước khi phân bổ.');
  if (error?.code === 'ERR-SCOPE-NOTFOUND') return 'Dữ liệu không còn trong phạm vi phiên hiện tại. Hãy tải lại.';
  return error?.message || 'Máy chủ chưa thể hoàn tất thao tác này.';
};
const status = (value, labels) => <span className={`status-badge status-${labels[value]?.[1] || 'blue'}`}>{copyText(labels[value]?.[0]) || value}</span>;
const RunStatus = ({ status: value }) => status(value, { POSTED: ['Đã phát hành', 'emerald'], FAILED: ['Cần thử lại', 'rose'], CALCULATING: ['Đang tính', 'amber'], DRAFT: ['Nháp', 'blue'], REVIEW: ['Chờ duyệt', 'amber'], CANCELLED: ['Đã hủy', 'rose'] });
const PaymentStatus = ({ status: value }) => status(value, { RECEIVED: ['Chờ phân bổ', 'blue'], UNMATCHED: ['Thiếu mã tài khoản phí', 'rose'], ALLOCATED: ['Đã phân bổ', 'emerald'], OVERPAID: ['Có tiền thu thừa', 'amber'], REVERSED: ['Đã đảo khoản thu', 'rose'], OPEN: ['Đang mở', 'amber'], EXHAUSTED: ['Đã dùng hết', 'emerald'], VOID: ['Đã hủy', 'rose'] });

const PeriodStatus = ({ status: value }) => status(value, { OPEN: ['Đang mở', 'emerald'], CLOSING: ['Đang chốt kỳ', 'amber'], CLOSED: ['Đã đóng', 'blue'], LOCKED: ['Đã khóa', 'rose'] });

const EMPTY_BILLING_PAGE = { items: [], total: 0, hasMore: false, offset: 0, filterKey: '' };

function billingListFilters(query, status) {
  const q = query.trim();
  return {
    key: JSON.stringify([q, status]),
    options: { ...(q ? { q } : {}), ...(status ? { status } : {}) },
  };
}

function billingPage(response, filterKey, previous) {
  const items = previous
    ? [...new Map([...previous.items, ...response.items].map(item => [item.id, item])).values()]
    : response.items;
  const offset = (previous?.offset ?? 0) + response.items.length;
  return {
    items,
    offset,
    filterKey,
    total: typeof response.total === 'number' ? response.total : offset,
    hasMore: Boolean(response.has_more),
  };
}

export function BillingDesktopView({ account, client, onToast, showSettings = false, buildingId, buildings: propBuildings = [], parkingRevision, onOpenParking, counterHandoff, onCounterHandoff, onBackToCounter, onOpenReview, onOpenDebtReduction, onOpenRefund, onStartRefund, initialFocusSection, initialRecordId }) {
  const [state, setState] = useState({
    accounts: [], policies: [], periods: [], runs: [],
    payments: EMPTY_BILLING_PAGE, unmatched: EMPTY_BILLING_PAGE,
    credits: [], loading: true, error: null,
  });
  const [busy, setBusy] = useState({});
  const [paymentQuery, setPaymentQuery] = useState('');
  const [paymentStatus, setPaymentStatus] = useState('');
  const [unmatchedQuery, setUnmatchedQuery] = useState('');
  const [unmatchedStatus, setUnmatchedStatus] = useState('');
  const paymentFilters = billingListFilters(paymentQuery, paymentStatus);
  const unmatchedFilters = billingListFilters(unmatchedQuery, unmatchedStatus);
  const filtersRef = useRef({ payments: paymentFilters, unmatched: unmatchedFilters });
  filtersRef.current = { payments: paymentFilters, unmatched: unmatchedFilters };
  const initialLoadCompleteRef = useRef(false);
  const listRequests = useRef({ payments: null, unmatched: null });
  const linkedUnmatchedRequest = useRef(null);
  const [financeRevision, setFinanceRevision] = useState(0);
  const [allocationDraft, setAllocationDraft] = useState(null);
  const [creditDraft, setCreditDraft] = useState(null);
  const [trackedProposal, setTrackedProposal] = useState(null);
  const [fromCounter, setFromCounter] = useState(false);
  const financeControlRef = useRef(null);
  const unmatchedRef = useRef(null);
  const feePublicationRef = useRef(null);
  const initialFocusDone = useRef(false);
  const newPolicyRef = useRef(null);
  const feeVersionRef = useRef(null);
  const [feeDraft, setFeeDraft] = useState(null);
  const [formError, setFormError] = useState('');
  const errorRef = useRef(null);
  const [policyForm, setPolicyForm] = useState({ code: '', name: '', effective_from: '', area_field: 'area_m2', unit_rate_vnd: '', rounding_unit_vnd: '1', basis: 'UNIT_AREA_M2', commodity: 'WATER', uom: 'm3' });
  const [periodForm, setPeriodForm] = useState({ building_id: '', period_key: '', period_start: '', period_end: '', cutoff_at: '' });
  const [runForm, setRunForm] = useState({ accounting_period_id: '', fee_policy_version_id: '' });
  const [isUnmatched, setIsUnmatched] = useState(false);
  const [manualOpen, setManualOpen] = useState(false);
  const [paymentForm, setPaymentForm] = useState({ billing_account_id: '', building_id: '', accounting_period_id: '', payment_source: 'BANK_TRANSFER', source_reference: '', receipt_number: '', amount_vnd: '', received_at: '' });
  const [matchAccountById, setMatchAccountById] = useState({});
  const [paymentMatchOptions, setPaymentMatchOptions] = useState(null);
  const intentsRef = useRef(new Map());
  const loadRequest = useRef(null);
  const allocationRequest = useRef(null);
  const settingsMode = useRef(showSettings);
  settingsMode.current = showSettings;
  const intentFor = (name, payload, create = () => ({})) => {
    const fingerprint = JSON.stringify(payload);
    const existing = intentsRef.current.get(name);
    if (existing?.fingerprint === fingerprint) return existing;
    const next = { fingerprint, idempotencyKey: commandKey(`billing-${name}`), ...create() };
    intentsRef.current.set(name, next);
    return next;
  };
  const clearIntent = name => intentsRef.current.delete(name);
  const changePayment = key => event => {
    const value = event.target.value;
    setPaymentForm(previous => ({ ...previous, [key]: value }));
  };

  const cancelListRequests = () => {
    for (const request of Object.values(listRequests.current)) request?.abort();
    listRequests.current = { payments: null, unmatched: null };
    linkedUnmatchedRequest.current?.abort();
  };

  const load = async () => {
    loadRequest.current?.abort();
    cancelListRequests();
    const controller = new AbortController();
    loadRequest.current = controller;
    const { signal } = controller;
    setBusy(previous => ({ ...previous, paymentsMore: false, unmatchedMore: false }));
    setState(previous => ({ ...previous, loading: true, error: null }));
    try {
      if (settingsMode.current) {
        const [policies, periods] = await Promise.all([
          client.listBillingFeePolicies({ signal }), client.listAccountingPeriods({ signal }),
        ]);
        if (!signal.aborted) setState(previous => ({ ...previous, policies: policies.items, periods: periods.items, loading: false }));
        return;
      }
      const filters = filtersRef.current;
      const [accounts, policies, periods, runs, payments, unmatched, credits] = await Promise.all([
        client.listBillingAccounts({ signal }),
        client.listBillingFeePolicies({ signal }),
        client.listAccountingPeriods({ signal }),
        client.listBillingRuns({ signal }),
        client.listBillingPayments({ ...filters.payments.options, signal }),
        client.listUnmatchedPayments({ ...filters.unmatched.options, signal }),
        client.listOverpaymentCredits({ signal }),
      ]);
      if (!signal.aborted) {
        initialLoadCompleteRef.current = true;
        setState(previous => ({
          ...previous,
          accounts: accounts.items,
          policies: policies.items,
          periods: periods.items,
          runs: runs.items,
          payments: filtersRef.current.payments.key === filters.payments.key
            ? billingPage(payments, filters.payments.key) : previous.payments,
          unmatched: filtersRef.current.unmatched.key === filters.unmatched.key
            ? billingPage(unmatched, filters.unmatched.key) : previous.unmatched,
          credits: credits.items,
          loading: false,
          error: null,
        }));
      }
    } catch (error) { if (!signal.aborted && error?.name !== 'AbortError') setState(previous => ({ ...previous, loading: false, error })); }
  };

  useEffect(() => {
    initialLoadCompleteRef.current = false;
    setBusy(previous => previous.invoiceLookup ? { ...previous, invoiceLookup: false } : previous);
    load();
    return () => {
      loadRequest.current?.abort();
      allocationRequest.current?.abort();
      cancelListRequests();
    };
  }, [client, showSettings]);

  const fetchBillingList = (list, options) => list === 'payments'
    ? client.listBillingPayments(options)
    : client.listUnmatchedPayments(options);

  const loadFilteredList = list => {
    if (showSettings || !initialLoadCompleteRef.current) return undefined;
    listRequests.current[list]?.abort();
    const controller = new AbortController();
    listRequests.current[list] = controller;
    const { signal } = controller;
    const filters = filtersRef.current[list];
    const busyKey = list + 'More';
    setBusy(previous => previous[busyKey] ? { ...previous, [busyKey]: false } : previous);
    const timer = setTimeout(async () => {
      if (signal.aborted) return;
      try {
        const response = await fetchBillingList(list, { ...filters.options, signal });
        setState(previous => signal.aborted || filtersRef.current[list].key !== filters.key
          ? previous
          : { ...previous, [list]: billingPage(response, filters.key) });
      } catch (error) {
        if (!signal.aborted && filtersRef.current[list].key === filters.key && error?.name !== 'AbortError') {
          setFormError(errorCopy(error));
        }
      } finally {
        if (listRequests.current[list] === controller) listRequests.current[list] = null;
      }
    }, filters.options.q ? 220 : 0);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  };

  useEffect(() => loadFilteredList('payments'), [client, showSettings, paymentFilters.key]);
  useEffect(() => loadFilteredList('unmatched'), [client, showSettings, unmatchedFilters.key]);

  useEffect(() => {
    if (showSettings || state.loading || initialFocusSection !== 'unmatched' || !initialRecordId) return undefined;
    if (unmatchedFilters.options.q || unmatchedFilters.options.status) return undefined;
    if (state.unmatched.filterKey !== unmatchedFilters.key) return undefined;
    if (state.unmatched.items.some(item => item.id === initialRecordId)) return undefined;
    const controller = new AbortController();
    linkedUnmatchedRequest.current = controller;
    const { signal } = controller;
    client.listUnmatchedPayments({ unmatchedId: initialRecordId, signal }).then(response => {
      const linkedRecord = response.items.find(item => item.id === initialRecordId);
      if (!linkedRecord) return;
      setState(previous => {
        const page = previous.unmatched;
        if (signal.aborted || filtersRef.current.unmatched.key !== unmatchedFilters.key
            || page.filterKey !== unmatchedFilters.key || page.items.some(item => item.id === linkedRecord.id)) return previous;
        return { ...previous, unmatched: { ...page, items: [linkedRecord, ...page.items] } };
      });
    }).catch(() => {});
    return () => controller.abort();
  }, [client, showSettings, state.loading, initialFocusSection, initialRecordId, state.unmatched, unmatchedFilters.key]);

  const loadMore = async list => {
    const page = state[list];
    const filters = filtersRef.current[list];
    if (!page.hasMore || page.filterKey !== filters.key || listRequests.current[list]) return;
    const controller = new AbortController();
    listRequests.current[list] = controller;
    const { signal } = controller;
    const busyKey = list + 'More';
    setBusy(previous => ({ ...previous, [busyKey]: true }));
    try {
      const response = await fetchBillingList(list, { ...filters.options, offset: page.offset, signal });
      setState(previous => {
        if (signal.aborted || filtersRef.current[list].key !== filters.key || previous[list].filterKey !== filters.key) return previous;
        return { ...previous, [list]: billingPage(response, filters.key, previous[list]) };
      });
    } catch (error) {
      if (!signal.aborted && filtersRef.current[list].key === filters.key && error?.name !== 'AbortError') {
        setFormError(errorCopy(error));
      }
    } finally {
      if (listRequests.current[list] === controller) {
        listRequests.current[list] = null;
        setBusy(previous => ({ ...previous, [busyKey]: false }));
      }
    }
  };
  useEffect(() => {
    if (showSettings) return undefined;
    const controller = new AbortController();
    client.getPaymentMatchOptions({ signal: controller.signal }).then(options => {
      if (!controller.signal.aborted) setPaymentMatchOptions({ client, enabled: options.enabled });
    }).catch(() => {
      if (!controller.signal.aborted) setPaymentMatchOptions(null);
    });
    return () => controller.abort();
  }, [client, showSettings]);
  useEffect(() => {
    if (initialFocusDone.current || state.loading) return;
    const target = showSettings ? (initialRecordId ? feePublicationRef.current : null)
      : initialFocusSection === 'unmatched' ? document.getElementById(`match-row-${initialRecordId}`) || unmatchedRef.current
        : ['reviews', 'commands', 'ar', 'control'].includes(initialFocusSection) ? financeControlRef.current : null;
    if (target) {
      initialFocusDone.current = true;
      target.focus({ preventScroll: true });
      target.scrollIntoView({ block: 'start' });
    }
  }, [initialFocusSection, initialRecordId, showSettings, state.loading, buildingId]);
  useEffect(() => { if (formError) errorRef.current?.focus(); }, [formError]);
  const buildings = useMemo(() => {
    const map = new Map();
    for (const item of propBuildings) {
      if (item?.id) map.set(item.id, { building_id: item.id, name: item.name, account_number: item.code || item.name });
    }
    for (const item of state.accounts) {
      const existing = map.get(item.building_id);
      map.set(item.building_id, {
        building_id: item.building_id,
        name: existing?.name || phrase("Tòa nhà · tài khoản {0}", item.account_number),
        account_number: item.account_number,
      });
    }
    for (const period of state.periods) {
      if (!map.has(period.building_id)) {
        map.set(period.building_id, { building_id: period.building_id, name: phrase("Tòa nhà · kỳ {0}", period.period_key), account_number: period.period_key });
      }
    }
    return [...map.values()];
  }, [propBuildings, state.accounts, state.periods]);
  const buildingNames = useMemo(() => new Map(buildings.map(item => [item.building_id, item.name])), [buildings]);
  const accountById = useMemo(() => new Map(state.accounts.map(item => [item.id, item])), [state.accounts]);
  const paymentById = useMemo(() => new Map(state.payments.items.map(item => [item.id, item])), [state.payments.items]);
  const creditReceiptNumber = credit => credit.source_receipt_number ?? paymentById.get(credit.payment_id)?.receipt_number;
  const runVersions = useMemo(() => state.policies.flatMap(policy => policy.versions.map(version => ({ ...version, policyCode: policy.code, building_id: policy.building_id }))), [state.policies]);
  const selectedPeriod = state.periods.find(period => period.id === runForm.accounting_period_id);
  const validVersions = runVersions.filter(version => version.published_at && ['UNIT_AREA_M2', 'FIXED_UNIT'].includes(version.basis) && (!selectedPeriod || version.building_id === selectedPeriod.building_id));
  const paymentAccounts = state.accounts.filter(item => item.status === 'ACTIVE');
  const selectedPaymentAccount = paymentAccounts.find(item => item.id === paymentForm.billing_account_id);
  const paymentBuilding = isUnmatched ? paymentForm.building_id : selectedPaymentAccount?.building_id;
  const validPaymentPeriods = state.periods.filter(period => ['OPEN', 'CLOSING'].includes(period.status) && period.building_id === paymentBuilding);
  const refresh = () => { setFinanceRevision(value => value + 1); return load(); };
  const submit = async (name, action, success) => {
    setBusy(previous => ({ ...previous, [name]: true })); setFormError('');
    try { const result = await action(); await refresh(); onToast?.(success(result)); return result; }
    catch (error) {
      if (error?.name !== 'AbortError') {
        const paymentCommand = name === 'payment' || name.startsWith('match:') || name === 'auto-match' || name.startsWith('alloc-quick:') || name.startsWith('credit-quick:');
        const knownPaymentError = ['ERR-DUPLICATE-PAYMENT', 'ERR-PAYMENT-UNMATCHED', 'ERR-ALLOCATION-IN-PROGRESS', 'ERR-CREDIT-USE-IN-PROGRESS'].includes(error?.code);
        const message = paymentCommand && !knownPaymentError ? errorMessage(error) : errorCopy(error);
        setFormError(message + (error?.correlationId ? phrase(' Mã đối chiếu: {0}', error.correlationId) : ''));
      }
      return null;
    }
    finally { setBusy(previous => ({ ...previous, [name]: false })); }
  };
  const createPolicy = event => {
    event.preventDefault();
    if (!buildingId || !policyForm.unit_rate_vnd.trim() || !policyForm.code || !policyForm.name || !policyForm.effective_from || !Number.isInteger(Number(policyForm.unit_rate_vnd)) || Number(policyForm.unit_rate_vnd) < 0 || !Number.isInteger(Number(policyForm.rounding_unit_vnd)) || Number(policyForm.rounding_unit_vnd) < 1) return setFormError('Chọn tòa nhà và nhập mã, tên, ngày hiệu lực, đơn giá VND nguyên, đơn vị làm tròn dương.');
    const command = { ...policyForm, building_id: buildingId, unit_rate_vnd: Number(policyForm.unit_rate_vnd), rounding_unit_vnd: Number(policyForm.rounding_unit_vnd) };
    const intent = intentFor('policy', command);
    submit('policy', () => client.createBillingFeePolicy(command, { idempotencyKey: intent.idempotencyKey }), result => phrase('Đã lưu bản nháp {0}. Tiếp tục xem tác động và công bố biểu phí bên dưới.', result.code)).then(result => { if (result) { clearIntent('policy'); setPolicyForm(previous => ({ ...previous, code: '', name: '', unit_rate_vnd: '', rounding_unit_vnd: '1' })); } });
  };
  const createPeriod = event => {
    event.preventDefault(); const cutoff = toIso(periodForm.cutoff_at);
    if (!periodForm.building_id || !periodForm.period_key || !periodForm.period_start || !periodForm.period_end || periodForm.period_end < periodForm.period_start || !cutoff) return setFormError('Chọn tòa nhà, nhập mã kỳ, khoảng ngày hợp lệ và thời điểm chốt số liệu.');
    const command = { ...periodForm, cutoff_at: cutoff };
    const intent = intentFor('period', command);
    submit('period', () => client.createAccountingPeriod(command, { idempotencyKey: intent.idempotencyKey }), result => `Đã mở kỳ ${result.period_key}.`).then(result => { if (result) { clearIntent('period'); setPeriodForm(previous => ({ ...previous, period_key: '', period_start: '', period_end: '', cutoff_at: '' })); } });
  };
  const startRun = event => {
    event.preventDefault(); if (!selectedPeriod || !['OPEN', 'CLOSING'].includes(selectedPeriod.status) || !validVersions.some(version => version.id === runForm.fee_policy_version_id)) return setFormError('Chọn kỳ đang mở và biểu phí đã công bố của cùng tòa nhà trước khi tính phí.');
    const intent = intentFor('run', runForm, () => ({ run_key: commandKey('billing-run') }));
    submit('run', () => client.startBillingRun({ ...runForm, run_key: intent.run_key }, { idempotencyKey: intent.idempotencyKey }),
      result => result.status === 'REVIEW' ? 'Đã lập bản tính phí định kỳ.' : `Chưa thể lập bản tính. ${result.failure_detail || result.failure_code || ''}`)
      .then(result => {
        if (!result) return;
        clearIntent('run');
        if (result.status === 'REVIEW' && result.billing_review_id) onOpenReview?.(result.billing_review_id);
      });
  };
  const receivePayment = event => {
    event.preventDefault();
    if (busy.payment) return;
    const receivedAt = toPaymentTime(paymentForm.received_at);
    const sourceReference = paymentForm.source_reference.trim();
    const receiptNumber = paymentForm.receipt_number.trim();
    const amount = Number(paymentForm.amount_vnd);
    if (!paymentBuilding || !validPaymentPeriods.some(period => period.id === paymentForm.accounting_period_id) ||
        !sourceReference || !receiptNumber || !Number.isSafeInteger(amount) || amount < 1) {
      return setFormError(copyText('Chọn tài khoản phí hoặc tòa nhà, chọn kỳ kế toán và nhập mã tham chiếu, số biên lai, số tiền nguyên dương.'));
    }
    if (!receivedAt) return setFormError(copyText('Nhập ngày và giờ hợp lệ theo mẫu, ví dụ 18/11/2026 14:30.'));
    const command = { accounting_period_id: paymentForm.accounting_period_id, payment_source: paymentForm.payment_source, source_reference: sourceReference, receipt_number: receiptNumber, amount_vnd: amount, received_at: receivedAt, ...(isUnmatched ? { building_id: paymentForm.building_id } : { billing_account_id: paymentForm.billing_account_id }) };
    const intent = intentFor('payment', command);
    submit('payment', () => client.createBillingPayment(command, { idempotencyKey: intent.idempotencyKey }), result => copyText(
      result.status === 'UNMATCHED' ? 'Đã ghi nhận khoản thu chờ xác định tài khoản phí. Công nợ chưa thay đổi.' : 'Đã ghi nhận khoản thu. Bạn có thể lập đề nghị phân bổ công nợ.'
    )).then(result => { if (result) { clearIntent('payment'); setPaymentForm(previous => ({ ...previous, source_reference: '', receipt_number: '', amount_vnd: '', received_at: '' })); } });
  };
  const openAllocation = async (payment, counterInvoices) => {
    allocationRequest.current?.abort();
    const controller = new AbortController();
    allocationRequest.current = controller;
    const { signal } = controller;
    setFormError('');
    let candidates = counterInvoices;
    try {
      if (!candidates) {
        if (!payment.billing_account_id) return setFormError(copyText('Cần gắn khoản thu với tài khoản phí trước khi phân bổ.'));
        setBusy(previous => ({ ...previous, invoiceLookup: true }));
        const result = await client.listBillingInvoices({ billingAccountId: payment.billing_account_id, outstandingOnly: true, signal });
        if (signal.aborted) return;
        candidates = result.items;
      }
    } catch (error) {
      if (!signal.aborted) setFormError(errorCopy(error));
      return;
    } finally {
      if (allocationRequest.current === controller && !signal.aborted) {
        setBusy(previous => ({ ...previous, invoiceLookup: false }));
      }
    }
    const invoices = candidates.filter(invoice => invoice.billing_account_id === payment.billing_account_id
      && ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0)
      .sort((a, b) => (a.due_on || '9999').localeCompare(b.due_on || '9999') || a.invoice_number.localeCompare(b.invoice_number));
    const amounts = {};
    let remaining = Math.min(payment.amount_vnd, 9999999999);
    for (const invoice of invoices.slice(0, 100)) {
      if (!remaining) break;
      const amount = Math.min(remaining, invoice.outstanding_vnd);
      amounts[invoice.id] = amount;
      remaining -= amount;
    }
    setTrackedProposal(null);
    setCreditDraft(null);
    setAllocationDraft({ nonce: commandKey('alloc-draft'), payment, amounts, invoices });
    financeControlRef.current?.focus({ preventScroll: true });
    financeControlRef.current?.scrollIntoView({ block: 'start' });
  };
  const quickSubmitAllocation = payment => {
    if (!payment.billing_account_id) return setFormError(copyText('Cần gắn khoản thu với tài khoản phí trước khi phân bổ.'));
    const openPeriod = state.periods.find(period => period.id === payment.accounting_period_id && period.status === 'OPEN')
      || state.periods.find(period => period.building_id === payment.building_id && period.status === 'OPEN');
    if (!openPeriod) return setFormError(copyText('Cần có kỳ kế toán đang mở (OPEN) tại tòa nhà này để lập đề nghị phân bổ khoản thu.'));
    const name = `alloc-quick:${payment.id}`;
    submit(name, async () => {
      const invoiceList = await client.listBillingInvoices({ billingAccountId: payment.billing_account_id, outstandingOnly: true });
      const candidates = (invoiceList.items || []).filter(invoice => invoice.billing_account_id === payment.billing_account_id
        && ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0)
        .sort((a, b) => (a.due_on || '9999').localeCompare(b.due_on || '9999') || a.invoice_number.localeCompare(b.invoice_number));
      if (!candidates.length) {
        throw new Error(copyText('Tài khoản phí này hiện không có hóa đơn còn nợ để phân bổ.'));
      }
      const allocations = [];
      let remaining = Math.min(payment.amount_vnd, 9999999999);
      for (const invoice of candidates.slice(0, 100)) {
        if (!remaining) break;
        const amount = Math.min(remaining, invoice.outstanding_vnd);
        allocations.push({ invoice_id: invoice.id, amount_vnd: amount });
        remaining -= amount;
      }
      const totalVnd = allocations.reduce((sum, item) => sum + item.amount_vnd, 0);
      const receiptRef = payment.receipt_number && payment.receipt_number.length >= 3 ? payment.receipt_number : `RECEIPT-${payment.id.slice(0, 8)}`;
      const body = {
        kind: 'ALLOCATE',
        period_id: openPeriod.id,
        target_id: payment.id,
        amount_vnd: totalVnd,
        reason: copyText('Phân bổ theo biên lai đã ghi nhận theo thứ tự hạn thanh toán.'),
        evidence_reference: receiptRef,
        data: { allocations },
      };
      const preview = await client.portalCommand('/finance/commands/preview', body, { idempotencyKey: commandKey('alloc-preview') });
      const intent = intentFor(name, { ...body, expected_hash: preview.calculation_hash });
      const result = await client.portalCommand('/finance/commands', {
        ...body, expected_hash: preview.calculation_hash, submit_for_approval: true,
      }, { idempotencyKey: intent.idempotencyKey });
      clearIntent(name);
      return result;
    }, () => copyText('Đã lập và trình duyệt đề nghị phân bổ khoản thu.')).then(result => {
      if (result?.id) openTrackedProposal(result.id);
    });
  };
  const openCreditUse = async credit => {
    allocationRequest.current?.abort();
    const controller = new AbortController();
    allocationRequest.current = controller;
    const { signal } = controller;
    setFormError('');
    const openPeriod = state.periods.find(period => period.building_id === credit.building_id && period.status === 'OPEN');
    if (!openPeriod) return setFormError(copyText('Cần có kỳ kế toán đang mở (OPEN) tại tòa nhà này để lập đề nghị bù trừ tiền thừa.'));
    let candidates = [];
    try {
      setBusy(previous => ({ ...previous, invoiceLookup: true }));
      const result = await client.listBillingInvoices({ billingAccountId: credit.billing_account_id, outstandingOnly: true, signal });
      if (signal.aborted) return;
      candidates = result.items;
    } catch (error) {
      if (!signal.aborted) setFormError(errorCopy(error));
      return;
    } finally {
      if (allocationRequest.current === controller && !signal.aborted) {
        setBusy(previous => ({ ...previous, invoiceLookup: false }));
      }
    }
    const invoices = candidates.filter(invoice => invoice.billing_account_id === credit.billing_account_id
      && ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0)
      .sort((a, b) => (a.due_on || '9999').localeCompare(b.due_on || '9999') || a.invoice_number.localeCompare(b.invoice_number));
    const amounts = {};
    let remaining = Math.min(credit.remaining_vnd, 9999999999);
    for (const invoice of invoices.slice(0, 100)) {
      if (!remaining) break;
      const amount = Math.min(remaining, invoice.outstanding_vnd);
      amounts[invoice.id] = amount;
      remaining -= amount;
    }
    setTrackedProposal(null);
    setAllocationDraft(null);
    setCreditDraft({ nonce: commandKey('credit-draft'), credit, periodId: openPeriod.id, receiptNumber: creditReceiptNumber(credit) || '', amounts, invoices });
    financeControlRef.current?.focus({ preventScroll: true });
    financeControlRef.current?.scrollIntoView({ block: 'start' });
  };
  const quickSubmitCreditUse = credit => {
    const openPeriod = state.periods.find(period => period.building_id === credit.building_id && period.status === 'OPEN');
    if (!openPeriod) return setFormError(copyText('Cần có kỳ kế toán đang mở (OPEN) tại tòa nhà này để lập đề nghị bù trừ tiền thừa.'));
    const name = `credit-quick:${credit.id}`;
    submit(name, async () => {
      const invoiceList = await client.listBillingInvoices({ billingAccountId: credit.billing_account_id, outstandingOnly: true });
      const candidates = (invoiceList.items || []).filter(invoice => invoice.billing_account_id === credit.billing_account_id
        && ['ISSUED', 'PARTIALLY_PAID'].includes(invoice.status) && invoice.outstanding_vnd > 0)
        .sort((a, b) => (a.due_on || '9999').localeCompare(b.due_on || '9999') || a.invoice_number.localeCompare(b.invoice_number));
      if (!candidates.length) {
        const err = new Error(copyText('Tài khoản phí này hiện không có hóa đơn còn nợ để bù trừ.'));
        throw err;
      }
      const allocations = [];
      let remaining = Math.min(credit.remaining_vnd, 9999999999);
      for (const invoice of candidates.slice(0, 100)) {
        if (!remaining) break;
        const amount = Math.min(remaining, invoice.outstanding_vnd);
        allocations.push({ invoice_id: invoice.id, amount_vnd: amount });
        remaining -= amount;
      }
      const totalVnd = allocations.reduce((sum, item) => sum + item.amount_vnd, 0);
      const body = {
        kind: 'CREDIT_USE',
        period_id: openPeriod.id,
        target_id: credit.id,
        amount_vnd: totalVnd,
        reason: copyText('Bù trừ số dư tiền thừa vào hóa đơn theo thứ tự hạn thanh toán.'),
        evidence_reference: creditReceiptNumber(credit) || `CREDIT-${credit.id.slice(0, 8)}`,
        data: { allocations },
      };
      const preview = await client.portalCommand('/finance/commands/preview', body, { idempotencyKey: commandKey('credit-preview') });
      const intent = intentFor(name, { ...body, expected_hash: preview.calculation_hash });
      const result = await client.portalCommand('/finance/commands', {
        ...body, expected_hash: preview.calculation_hash, submit_for_approval: true,
      }, { idempotencyKey: intent.idempotencyKey });
      clearIntent(name);
      return result;
    }, () => copyText('Đã lập và trình duyệt đề nghị bù trừ tiền thừa.')).then(result => {
      if (result?.id) openTrackedProposal(result.id);
    });
  };
  const transitionPeriod = (period, nextStatus) => {
    const name = `period:${period.id}`;
    const intent = intentFor(name, { period_id: period.id, status: nextStatus, expected_version: period.version });
    submit(name, () => client.transitionAccountingPeriod(period.id, { status: nextStatus, expected_version: period.version }, { idempotencyKey: intent.idempotencyKey }),
      result => phrase('Đã chuyển kỳ {0} sang trạng thái {1}.', result.period_key, codeLabel(result.status)))
      .then(result => { if (result) clearIntent(name); });
  };
  const openTrackedProposal = id => {
    allocationRequest.current?.abort();
    setBusy(previous => ({ ...previous, invoiceLookup: false }));
    setAllocationDraft(null);
    setCreditDraft(null);
    setTrackedProposal({ id });
    financeControlRef.current?.focus({ preventScroll: true });
    financeControlRef.current?.scrollIntoView({ block: 'start' });
  };
  useEffect(() => {
    if (!counterHandoff || showSettings) return;
    if (counterHandoff.proposalId) openTrackedProposal(counterHandoff.proposalId);
    else openAllocation(counterHandoff.payment, counterHandoff.invoices);
    setFromCounter(true);
    onCounterHandoff?.();
  }, [counterHandoff, showSettings]);
  const selectMatchAccount = (item, accountId) => setMatchAccountById(previous => ({
    ...previous, [item.id]: { accountId, version: item.version, client },
  }));
  const selectedMatchAccount = (item, available) => {
    const choice = matchAccountById[item.id];
    return choice?.client === client && choice.version === item.version && available.has(choice.accountId) ? choice.accountId : '';
  };
  const match = (item, billingAccountId) => {
    if (!billingAccountId) return setFormError(copyText('Chọn tài khoản phí để gắn với khoản thu.'));
    const name = `match:${item.id}`;
    const intent = intentFor(name, { unmatched_payment_id: item.id, billing_account_id: billingAccountId });
    submit(name, () => client.matchUnmatchedPayment(item.id, billingAccountId, { idempotencyKey: intent.idempotencyKey }), () => copyText('Đã gắn khoản thu với tài khoản phí. Bạn có thể lập đề nghị phân bổ công nợ.')).then(result => { if (result) clearIntent(name); });
  };
  const autoMatchUnmatched = () => {
    const openIds = state.unmatched.items.filter(item => item.status === 'OPEN').map(item => `${item.id}:${item.version}`);
    const name = 'auto-match';
    const intent = intentFor(name, { open_ids: openIds });
    submit(name, () => client.autoMatchUnmatchedPayments({}, { idempotencyKey: intent.idempotencyKey }),
      result => result.matched_count > 0
        ? phrase('Đã tự động gắn {0} khoản thu khớp chuẩn (bỏ qua {1} khoản cần kiểm tra thủ công).', result.matched_count, result.skipped_count)
        : phrase('Chưa có khoản thu nào đủ căn cứ khớp tự động ({0} khoản cần kiểm tra thủ công).', result.skipped_count))
      .then(result => { if (result) clearIntent(name); });
  };
  const retryRun = run => {
    const name = `retry:${run.id}`;
    const intent = intentFor(name, { billing_run_id: run.id });
    submit(name, () => client.retryBillingRun(run.id, { idempotencyKey: intent.idempotencyKey }), result => result.status === 'POSTED' ? 'Retry đã phát hành đủ hóa đơn.' : `Retry chưa thành công: ${result.failure_detail || result.failure_code}.`).then(result => { if (result) clearIntent(name); });
  };

  if (showSettings && !buildingId) return null;

  return <div className="billing-page">
    <div className="page-heading"><button className="button-secondary" type="button" onClick={refresh} disabled={state.loading}><RefreshCw size={16} aria-hidden="true" />{copyText("Tải lại")}</button></div>
    {formError && <div ref={errorRef} className="billing-error-summary" role="alert" tabIndex={-1}><AlertCircle size={18} aria-hidden="true" /><span>{formError}</span></div>}
    {state.loading && <div className="surface request-state request-loading" role="status" aria-busy="true"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" />{copyText("Đang tải dữ liệu kế toán đúng phạm vi…")}</div>}
    {state.error && <div className="surface request-state request-error" role="alert"><AlertCircle size={21} aria-hidden="true" /><div><strong>{copyText("Không tải được dữ liệu kế toán")}</strong><p>{errorCopy(state.error)}</p></div><button type="button" className="button-secondary" onClick={refresh}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></div>}
    {!showSettings && !state.loading && !state.error && buildings.length === 0 && <section className="surface empty-state"><ReceiptText size={32} aria-hidden="true" /><h2>{copyText("Chưa có tài khoản phí nào trong phạm vi")}</h2><p>{copyText("Cần có tài khoản phí của căn hộ trước khi thiết lập phí hoặc ghi nhận thanh toán.")}</p></section>}
    {showSettings && !state.loading && !state.error && <>
      <FeeSettingsOverview key={buildingId + ':' + parkingRevision + ':' + financeRevision} client={client} buildingId={buildingId}
        policies={state.policies.filter(policy => policy.building_id === buildingId)}
        periods={state.periods.filter(period => period.building_id === buildingId)}
        onParking={onOpenParking} onDraft={selection => {
          if (selection.policyId) {
            setFeeDraft({ ...selection, buildingId });
            feeVersionRef.current?.focus();
          } else {
            setPolicyForm(previous => ({ ...previous, basis: 'SERVICE_UNIT', commodity: selection.commodity,
              uom: selection.commodity === 'ELECTRICITY' ? 'kWh' : 'm3' }));
            newPolicyRef.current?.focus();
          }
        }} />
      <section className="surface billing-setup billing-setup-single" ref={newPolicyRef} tabIndex={-1} aria-label={copyText("Chính sách phí cơ bản")}>
        <form onSubmit={createPolicy} noValidate>
          <h2><Settings2 size={18} aria-hidden="true" />{copyText("Chính sách phí cơ bản")}</h2>
          <p>{copyText("Lưu bản nháp, sau đó xem tác động và trình công bố biểu phí.")}</p>
          <label>{copyText("Mã biểu phí")}<input value={policyForm.code} onChange={event => setPolicyForm(previous => ({ ...previous, code: event.target.value.toUpperCase() }))} placeholder="PHI-QL" maxLength="50" /></label>
          <label>{copyText("Tên biểu phí")}<input value={policyForm.name} onChange={event => setPolicyForm(previous => ({ ...previous, name: event.target.value }))} placeholder={copyText("Phí quản lý vận hành")} maxLength="200" /></label>
          <label>{copyText("Hiệu lực từ")}<input type="date" value={policyForm.effective_from} onChange={event => setPolicyForm(previous => ({ ...previous, effective_from: event.target.value }))} /></label>
          <label>{copyText("Cách tính")}
            <select value={policyForm.basis} onChange={event => setPolicyForm(previous => ({ ...previous, basis: event.target.value }))}>
              <option value="UNIT_AREA_M2">{copyText("Theo diện tích")}</option>
              <option value="FIXED_UNIT">{copyText("Cố định mỗi căn")}</option>
              <option value="SERVICE_UNIT">{copyText("Theo sản lượng đồng hồ")}</option>
            </select>
          </label>
          {policyForm.basis === 'UNIT_AREA_M2' && <label>{copyText("Diện tích dùng tính phí")}
            <select value={policyForm.area_field} onChange={event => setPolicyForm(previous => ({ ...previous, area_field: event.target.value }))}>
              <option value="area_m2">{copyText("Diện tích quản lý")}</option>
              <option value="net_area_m2">{copyText("Diện tích thông thủy")}</option>
              <option value="gross_area_m2">{copyText("Diện tích tim tường")}</option>
            </select>
          </label>}
          {policyForm.basis === 'SERVICE_UNIT' && <label>{copyText("Loại đo")}
            <select value={policyForm.commodity} onChange={event => setPolicyForm(previous => ({ ...previous, commodity: event.target.value, uom: event.target.value === 'WATER' ? 'm3' : 'kWh' }))}>
              <option value="WATER">{copyText("Nước")}</option>
              <option value="ELECTRICITY">{copyText("Điện")}</option>
            </select>
          </label>}
          <label>{policyForm.basis === "SERVICE_UNIT" ? (policyForm.commodity === "WATER" ? copyText("Đơn giá (đồng/m³)") : copyText("Đơn giá (đồng/kWh)")) : (policyForm.basis === "FIXED_UNIT" ? copyText("Đơn giá (đồng/căn)") : copyText("Đơn giá (đồng/m²)"))}
            <input type="number" min="0" step="1" value={policyForm.unit_rate_vnd} onChange={event => setPolicyForm(previous => ({ ...previous, unit_rate_vnd: event.target.value }))} />
          </label>
          <label>{copyText("Làm tròn (VND)")}<input type="number" min="1" step="1" value={policyForm.rounding_unit_vnd} onChange={event => setPolicyForm(previous => ({ ...previous, rounding_unit_vnd: event.target.value }))} /></label>
          <button className="button-primary" type="submit" disabled={busy.policy}><PlusCircle size={16} aria-hidden="true" />{busy.policy ? copyText("Đang lưu…") : copyText("Lưu biểu phí nháp")}</button>
        </form>
      </section>
      <div ref={feeVersionRef} tabIndex={-1}>
        <FeeVersionDrafts key={buildingId} client={client} policies={state.policies.filter(policy => policy.building_id === buildingId)}
          onDone={() => { setFeeDraft(null); refresh(); }} selection={feeDraft?.buildingId === buildingId ? feeDraft : null} />
      </div>
    </>}
    {showSettings && <div ref={feePublicationRef} tabIndex={-1}>
      <FeePublicationPanel key={`${buildingId}:${financeRevision}`} client={client} buildingId={buildingId}
        roles={account?.roles || []} onChange={() => load()} initialRecordId={initialRecordId} />
    </div>}
    {!showSettings && !state.loading && !state.error && buildings.length > 0 && <>
      <section className="surface billing-setup billing-setup-single" aria-label={copyText("Mở kỳ kế toán")}>
        <form onSubmit={createPeriod} noValidate><h2><PlusCircle size={18} aria-hidden="true" />{copyText("Mở kỳ kế toán")}</h2><p>{copyText("Thời điểm chốt là mốc xác định các khoản phí thuộc kỳ này; khoản phí duyệt sau mốc sẽ tính vào kỳ tiếp theo.")}</p><label>{copyText("Tòa nhà")}<select value={periodForm.building_id} onChange={event => setPeriodForm(previous => ({ ...previous, building_id: event.target.value }))}><option value="">{copyText("Chọn tòa nhà được cấp quyền")}</option>{buildings.map(item => <option key={item.building_id} value={item.building_id}>{item.name}</option>)}</select></label><label>{copyText("Mã kỳ")}<input value={periodForm.period_key} onChange={event => setPeriodForm(previous => ({ ...previous, period_key: event.target.value }))} placeholder="2026-10" inputMode="numeric" /></label><label>{copyText("Bắt đầu")}<input type="date" value={periodForm.period_start} onChange={event => setPeriodForm(previous => ({ ...previous, period_start: event.target.value }))} /></label><label>{copyText("Kết thúc")}<input type="date" value={periodForm.period_end} onChange={event => setPeriodForm(previous => ({ ...previous, period_end: event.target.value }))} /></label><label>{copyText("Thời điểm chốt")}<input type="datetime-local" value={periodForm.cutoff_at} onChange={event => setPeriodForm(previous => ({ ...previous, cutoff_at: event.target.value }))} /></label><button className="button-primary" type="submit" disabled={busy.period}><PlusCircle size={16} aria-hidden="true" />{busy.period ? copyText("Đang mở…") : copyText("Mở kỳ")}</button></form>
      </section>
      {state.periods.length > 0 && <section className="surface billing-table-panel" aria-label={copyText("Kỳ kế toán hiện có")}>
        <header><div><h2><FileText size={18} aria-hidden="true" />{copyText("Kỳ kế toán hiện có")}</h2><p>{copyText("Quy trình chốt kỳ: Đang mở (ghi nhận phí, thu tiền) → Đang chốt kỳ (rà soát, cảnh báo điện nước) → Đã chốt (khóa sổ chính thức).")}</p></div><span className="subtle-badge">{phrase("{0} kỳ", state.periods.length)}</span></header>
        <div className="billing-table-wrap"><table><thead><tr><th>{copyText("Mã kỳ")}</th><th>{copyText("Khoảng ngày")}</th><th>{copyText("Trạng thái")}</th><th><span className="sr-only">{copyText("Thao tác")}</span></th></tr></thead><tbody>{state.periods.map(period => {
          const transitioning = busy[`period:${period.id}`];
          return <tr key={period.id}>
            <td><strong>{period.period_key}</strong><div className="billing-line">{buildingNames.get(period.building_id) || period.building_id}</div></td>
            <td>{period.period_start} → {period.period_end}</td>
            <td><PeriodStatus status={period.status} /></td>
            <td><div className="billing-match-actions">
              {period.status === 'OPEN' && <button type="button" className="button-secondary" disabled={transitioning} onClick={() => transitionPeriod(period, 'CLOSING')}>{copyText("Chuyển chốt kỳ")}</button>}
              {period.status === 'CLOSING' && <>
                <button type="button" className="button-primary" disabled={transitioning} onClick={() => transitionPeriod(period, 'CLOSED')}>{copyText("Chốt kỳ")}</button>
                <button type="button" className="button-secondary" disabled={transitioning} onClick={() => transitionPeriod(period, 'OPEN')}>{copyText("Mở lại kỳ")}</button>
              </>}
            </div></td>
          </tr>;
        })}</tbody></table></div>
      </section>}
      <section className="surface billing-run-panel" aria-label={copyText("Tính nháp định kỳ")}><div><h2><Play size={18} aria-hidden="true" />{copyText("Tính nháp định kỳ")}</h2><p>{copyText("Bản tính chưa ghi công nợ. Trình người khác duyệt tại Kiểm soát tài chính trước khi phát hành hóa đơn.")}</p></div><form onSubmit={startRun} noValidate><label htmlFor="billing-run-period">{copyText("Kỳ")}<select id="billing-run-period" aria-label={copyText("Kỳ")} value={runForm.accounting_period_id} onChange={event => setRunForm(previous => ({ ...previous, accounting_period_id: event.target.value, fee_policy_version_id: '' }))}><option value="">{copyText("Chọn kỳ đang mở hoặc đang chốt")}</option>{state.periods.filter(period => ['OPEN', 'CLOSING'].includes(period.status)).map(period => <option key={period.id} value={period.id}>{period.period_key} · {codeLabel(period.status)}</option>)}</select></label><label htmlFor="billing-run-version">{copyText("Version phí")}<select id="billing-run-version" aria-label={copyText("Version phí")} value={runForm.fee_policy_version_id} onChange={event => setRunForm(previous => ({ ...previous, fee_policy_version_id: event.target.value }))} disabled={!selectedPeriod}><option value="">{copyText("Chọn biểu phí cùng tòa nhà")}</option>{validVersions.map(version => <option key={version.id} value={version.id}>{version.policyCode} v{version.version_number} · {formatVnd(version.unit_rate_vnd)}/{version.basis === 'FIXED_UNIT' ? copyText("căn") : 'm²'}</option>)}</select></label><button className="button-primary" type="submit" disabled={busy.run}><Play size={16} aria-hidden="true" />{busy.run ? copyText("Đang chạy…") : copyText("Tính nháp")}</button></form></section>
      <details className="surface manual-payment-details" open={manualOpen} onToggle={event => setManualOpen(event.currentTarget.open)}>
        <summary>{copyText('Ghi nhận thủ công hoặc chưa rõ căn hộ')}</summary>
      <section className="billing-payment-panel" aria-labelledby="manual-payment-heading">
        <div>
          <h2 id="manual-payment-heading"><Banknote size={18} aria-hidden="true" />{copyText("Ghi nhận khoản thu thủ công")}</h2>
          <p>{copyText("Khoản thu thiếu mã sẽ chờ xác định tài khoản phí. Công nợ chỉ giảm sau khi khoản thu được phân bổ.")}</p>
        </div>
        <form onSubmit={receivePayment} noValidate>
          <label className="billing-check">
            <input type="checkbox" checked={isUnmatched} disabled={busy.payment} onChange={event => {
              setIsUnmatched(event.target.checked);
              setPaymentForm(previous => ({ ...previous, billing_account_id: '', building_id: '', accounting_period_id: '' }));
            }} />
            {copyText("Thiếu mã tài khoản phí")}
          </label>
          {isUnmatched ? <label>
            {copyText("Tòa nhà")}
            <select value={paymentForm.building_id} onChange={event => setPaymentForm(previous => ({ ...previous, building_id: event.target.value, accounting_period_id: '' }))}>
              <option value="">{copyText("Chọn tòa nhà")}</option>
              {buildings.map(item => <option key={item.building_id} value={item.building_id}>{item.name}</option>)}
            </select>
          </label> : <label>
            {copyText("Tài khoản phí")}
            <select value={paymentForm.billing_account_id} onChange={event => setPaymentForm(previous => ({ ...previous, billing_account_id: event.target.value, accounting_period_id: '' }))}>
              <option value="">{copyText("Chọn tài khoản phí")}</option>
              {paymentAccounts.map(item => <option key={item.id} value={item.id}>{item.account_number}</option>)}
            </select>
          </label>}
          <label>
            {copyText("Kỳ kế toán")}
            <select value={paymentForm.accounting_period_id} onChange={changePayment('accounting_period_id')} disabled={!paymentBuilding}>
              <option value="">{copyText("Chọn kỳ kế toán")}</option>
              {validPaymentPeriods.map(period => <option key={period.id} value={period.id}>{period.period_key} · {codeLabel(period.status)}</option>)}
            </select>
          </label>
          <label>
            {copyText("Phương thức thanh toán")}
            <select value={paymentForm.payment_source} onChange={changePayment('payment_source')}>
              <option value="BANK_TRANSFER">{copyText("Chuyển khoản")}</option>
              <option value="CASH">{copyText("Tiền mặt")}</option>
              <option value="GATEWAY">{copyText("Cổng thanh toán")}</option>
            </select>
          </label>
          <label>{copyText("Mã tham chiếu")}<input value={paymentForm.source_reference} onChange={changePayment('source_reference')} maxLength={120} /></label>
          <label>{copyText("Số biên lai")}<input value={paymentForm.receipt_number} onChange={changePayment('receipt_number')} maxLength={80} /></label>
          <label>{copyText("Số tiền (đồng)")}<input type="number" min="1" step="1" value={paymentForm.amount_vnd} onChange={changePayment('amount_vnd')} /></label>
          <div className="billing-payment-time">
            <label>
              {copyText("Ngày giờ nhận tiền")}
              <input value={paymentForm.received_at} onChange={changePayment('received_at')} placeholder="18/11/2026 14:30" aria-describedby="manual-payment-time-format" />
            </label>
            <small id="manual-payment-time-format">{copyText("Ngày/tháng/năm và giờ theo định dạng 24 giờ")}</small>
          </div>
          <button className="button-primary" type="submit" disabled={busy.payment} aria-busy={!!busy.payment}>
            <ReceiptText size={16} aria-hidden="true" />
            {copyText(busy.payment ? "Đang ghi nhận…" : isUnmatched ? "Ghi nhận để đối chiếu" : "Ghi nhận khoản thu")}
          </button>
        </form>
      </section>
      </details>
      <section className="surface billing-table-panel" aria-label={copyText('Khoản thu đã ghi nhận')}>
        <header><div><h2>{copyText('Khoản thu đã ghi nhận')}</h2>
          <p>{copyText('Phân bổ là bước gắn số tiền cư dân đã nộp vào từng hóa đơn còn nợ tại Kiểm soát tài chính; công nợ chỉ giảm sau khi duyệt và ghi nhận phân bổ.')}</p></div>
          <span className="subtle-badge">
            {state.payments.total > state.payments.items.length
              ? phrase('{0}/{1} khoản thu', state.payments.items.length, state.payments.total)
              : phrase('{0} khoản thu', state.payments.items.length)}
          </span>
        </header>
        <div className="billing-match-actions" style={{ marginBottom: '0.75rem', flexWrap: 'wrap' }}>
          <input
            type="search"
            aria-label={copyText('Tìm khoản thu đã ghi nhận')}
            value={paymentQuery}
            onChange={event => setPaymentQuery(event.target.value)}
            placeholder={copyText('Tìm số biên lai, mã tham chiếu, căn hộ…')}
          />
          <select
            aria-label={copyText('Lọc trạng thái khoản thu')}
            value={paymentStatus}
            onChange={event => setPaymentStatus(event.target.value)}
          >
            <option value="">{copyText('Tất cả trạng thái')}</option>
            <option value="RECEIVED">{copyText('Chờ phân bổ')}</option>
            <option value="UNMATCHED">{copyText('Thiếu mã tài khoản phí')}</option>
            <option value="ALLOCATED">{copyText('Đã phân bổ')}</option>
            <option value="OVERPAID">{copyText('Có tiền thu thừa')}</option>
            <option value="REVERSED">{copyText('Đã đảo khoản thu')}</option>
          </select>
        </div>
        {busy.invoiceLookup && <p role="status">{copyText('Đang tìm hóa đơn còn phải thu…')}</p>}
        <div className="billing-table-wrap"><table><thead><tr>
          <th>{copyText('Biên lai')}</th><th>{copyText('Trạng thái')}</th><th>{copyText('Số tiền')}</th>
          <th>{copyText('Nhận lúc')}</th><th><span className="sr-only">{copyText('Thao tác')}</span></th>
        </tr></thead><tbody>{state.payments.items.map(payment => <tr key={payment.id}>
          <td><strong>{payment.receipt_number}</strong><div className="billing-line">{payment.source_reference}</div></td>
          <td><PaymentStatus status={payment.status} /></td><td className="billing-amount">{formatVnd(payment.amount_vnd)}</td>
          <td>{formatTime(payment.received_at)}</td><td>{payment.status === 'RECEIVED' && <div className="billing-match-actions">
            <button type="button" className="button-primary" disabled={busy[`alloc-quick:${payment.id}`] || busy.invoiceLookup} onClick={() => quickSubmitAllocation(payment)}>
              {copyText(busy[`alloc-quick:${payment.id}`] ? 'Đang trình duyệt…' : 'Phân bổ & trình duyệt')}
            </button>
            <button type="button" className="button-secondary" disabled={busy.invoiceLookup || busy[`alloc-quick:${payment.id}`]} onClick={() => openAllocation(payment)}>
              <CircleDollarSign size={15} aria-hidden="true" />{copyText('Phân bổ')}
            </button>
          </div>}</td>
        </tr>)}</tbody></table></div>
        {state.payments.hasMore && <div className="billing-match-actions" style={{ marginTop: '0.75rem' }}>
          <button type="button" className="button-secondary" disabled={busy.paymentsMore || state.payments.filterKey !== paymentFilters.key} onClick={() => loadMore('payments')}>
            {copyText(busy.paymentsMore ? 'Đang tải thêm…' : 'Tải thêm khoản thu')}
          </button>
        </div>}
      </section>
      <section ref={unmatchedRef} tabIndex={-1} className="surface billing-table-panel" aria-label={copyText('Khoản thu chờ xác định tài khoản phí')}>
        <header><div><h2><Link2 size={18} aria-hidden="true" />{copyText('Khoản thu chờ xác định tài khoản phí')}</h2>
          <p>{copyText('Chọn tài khoản phí cùng tòa nhà để gắn với khoản thu trước khi phân bổ công nợ.')}</p></div>
          <div className="billing-match-actions">
            {state.unmatched.items.some(item => item.status === 'OPEN') && <button type="button" className="button-primary"
              disabled={busy['auto-match']} onClick={autoMatchUnmatched}>
              <Link2 size={15} aria-hidden="true" />{copyText(busy['auto-match'] ? 'Đang tự động khớp…' : 'Tự động gắn mã khớp chuẩn')}
            </button>}
            <span className="subtle-badge">
              {state.unmatched.total > state.unmatched.items.length
                ? phrase('{0}/{1} khoản chờ đối soát', state.unmatched.items.length, state.unmatched.total)
                : phrase('{0} chờ xử lý', state.unmatched.items.filter(item => item.status === 'OPEN').length)}
            </span>
          </div>
        </header>
        <div className="billing-match-actions" style={{ marginBottom: '0.75rem', flexWrap: 'wrap' }}>
          <input
            type="search"
            aria-label={copyText('Tìm khoản thu chờ xác định tài khoản phí')}
            value={unmatchedQuery}
            onChange={event => setUnmatchedQuery(event.target.value)}
            placeholder={copyText('Tìm biên lai, nội dung chuyển khoản…')}
          />
          <select
            aria-label={copyText('Lọc trạng thái đối soát')}
            value={unmatchedStatus}
            onChange={event => setUnmatchedStatus(event.target.value)}
          >
            <option value="">{copyText('Tất cả trạng thái')}</option>
            <option value="OPEN">{copyText('Đang mở')}</option>
            <option value="RESOLVED">{copyText('Đã gắn tài khoản phí')}</option>
            <option value="REFUNDED">{copyText('Đã hoàn tiền')}</option>
          </select>
        </div>
        <div className="billing-table-wrap"><table><thead><tr><th>{copyText('Biên lai')}</th><th>{copyText('Lý do')}</th>
          <th>{copyText('Số tiền')}</th><th>{copyText('Tài khoản phí')}</th></tr></thead><tbody>
          {state.unmatched.items.map(item => {
            const accounts = state.accounts.filter(entry => entry.building_id === item.building_id && entry.status === 'ACTIVE');
            const available = new Set(accounts.map(entry => entry.id));
            const selectedAccount = selectedMatchAccount(item, available);
            const matching = busy[`match:${item.id}`];
            return <tr key={item.id} id={`match-row-${item.id}`} tabIndex={-1}>
              <td><strong>{item.receipt_number}</strong><div className="billing-line">{item.source_reference}</div></td>
              <td>{copyText(item.reason)}</td><td className="billing-amount">{formatVnd(item.amount_vnd)}</td>
              <td>{item.status === 'OPEN' ? <>
                <div className="billing-match-actions">
                  <label className="sr-only" htmlFor={`match-${item.id}`}>{phrase('Tài khoản phí cho biên lai {0}', item.receipt_number)}</label>
                  <select id={`match-${item.id}`} value={selectedAccount} disabled={matching}
                    onChange={event => selectMatchAccount(item, event.target.value)}>
                    <option value="">{copyText('Chọn tài khoản phí cùng tòa nhà')}</option>
                    {accounts.map(entry => <option key={entry.id} value={entry.id}>{entry.account_number}</option>)}
                  </select>
                  <button type="button" className="button-secondary" disabled={matching} onClick={() => match(item, selectedAccount)}>
                    <Link2 size={15} aria-hidden="true" />{copyText(matching ? 'Đang gắn tài khoản phí…' : 'Gắn tài khoản phí')}
                  </button>
                </div>
                {paymentMatchOptions?.client === client && paymentMatchOptions.enabled && <PaymentMatchSuggestions
                  key={`${item.version}:${financeRevision}`} item={item} client={client} accountIds={available} disabled={matching}
                  onSelect={id => selectMatchAccount(item, id)} />}
              </> : <span className="status-badge status-emerald">{copyText(item.status === 'REFUNDED' ? 'Đã hoàn tiền' : 'Đã gắn tài khoản phí')}</span>}</td>
            </tr>;
          })}
        </tbody></table></div>
        {state.unmatched.hasMore && <div className="billing-match-actions" style={{ marginTop: '0.75rem' }}>
          <button type="button" className="button-secondary" disabled={busy.unmatchedMore || state.unmatched.filterKey !== unmatchedFilters.key} onClick={() => loadMore('unmatched')}>
            {copyText(busy.unmatchedMore ? 'Đang tải thêm…' : 'Tải thêm khoản chờ đối soát')}
          </button>
        </div>}
      </section>
      <section className="surface billing-table-panel" aria-label="Overpayment Credit"><header><div><h2><CircleDollarSign size={18} aria-hidden="true" />{copyText("Overpayment Credit")}</h2><p>{copyText("Tiền cư dân nộp dư được theo dõi riêng để bù trừ sang hóa đơn kỳ sau hoặc hoàn lại; không gộp chung với tiền đặt cọc hay quỹ có mục đích riêng.")}</p></div><span className="subtle-badge">{phrase("{0} khoản thừa", state.credits.length)}</span></header><div className="billing-table-wrap"><table><thead><tr><th>{copyText("Biên lai nguồn")}</th><th>{copyText("Trạng thái")}</th><th>{copyText("Ban đầu")}</th><th>{copyText("Còn lại")}</th><th><span className="sr-only">{copyText("Thao tác")}</span></th></tr></thead><tbody>{state.credits.map(credit => {
        const receiptNumber = creditReceiptNumber(credit);
        const creditAccount = accountById.get(credit.billing_account_id);
        return <tr key={credit.id}>
          <td><strong>{receiptNumber ? phrase('Biên lai {0}', receiptNumber) : credit.payment_id}</strong>{creditAccount && <div className="billing-line">{creditAccount.account_number}</div>}</td>
          <td><PaymentStatus status={credit.status} /></td>
          <td className="billing-amount">{formatVnd(credit.original_vnd)}</td>
          <td className="billing-amount">{formatVnd(credit.remaining_vnd)}</td>
          <td>{credit.status === 'OPEN' && credit.remaining_vnd > 0 && <div className="billing-match-actions">
            <button type="button" className="button-primary" disabled={busy[`credit-quick:${credit.id}`] || busy.invoiceLookup} onClick={() => quickSubmitCreditUse(credit)}>{copyText(busy[`credit-quick:${credit.id}`] ? "Đang trình duyệt…" : "Bù trừ & trình duyệt")}</button>
            <button type="button" className="button-secondary" disabled={busy.invoiceLookup || busy[`credit-quick:${credit.id}`]} onClick={() => openCreditUse(credit)}>{copyText("Dùng tiền thừa")}</button>
            {onStartRefund && <button type="button" className="button-secondary" onClick={() => onStartRefund(credit.payment_id)}>{copyText("Đề nghị hoàn tiền")}</button>}
          </div>}</td>
        </tr>;
      })}</tbody></table></div></section>
      <section className="surface billing-table-panel" aria-label={copyText("Billing Run gần đây")}><header><div><h2>{copyText("Billing Run")}</h2><p>{copyText("Khi bấm thử lại, hệ thống xử lý tiếp chính đợt tính phí bị lỗi thay vì tạo đợt mới.")}</p></div></header><div className="billing-table-wrap"><table><thead><tr><th>{copyText("Run key")}</th><th>{copyText("Trạng thái")}</th><th>{copyText("Retry")}</th><th>{copyText("Lỗi gần nhất")}</th><th><span className="sr-only">{copyText("Thao tác")}</span></th></tr></thead><tbody>{state.runs.map(run => <tr key={run.id}><td><strong>{run.run_key}</strong></td><td><RunStatus status={run.status} /></td><td>{run.retry_count}</td><td>{run.failure_detail || '—'}</td><td>{run.status === 'FAILED' && <button type="button" className="button-secondary" disabled={busy[`retry:${run.id}`]} onClick={() => retryRun(run)}><RotateCcw size={15} aria-hidden="true" />{copyText("Retry")}</button>}</td></tr>)}</tbody></table></div></section>
    </>}
    {!showSettings && <section id="finance-control-panel" ref={financeControlRef} tabIndex={-1}>
      {fromCounter && <button type="button" className="button-secondary" onClick={onBackToCounter}>{copyText('Quay lại quầy thu tiền')}</button>}
      <FinancialControlPanel client={client} account={account} buildings={propBuildings} onChange={() => load()} revision={financeRevision} onOpenReview={onOpenReview}
        onOpenDebtReduction={onOpenDebtReduction}
        onOpenRefund={onOpenRefund}
        initialTab={['commands', 'ar', 'control'].includes(initialFocusSection) ? initialFocusSection : 'reviews'}
        initialRecordId={['reviews', 'commands'].includes(initialFocusSection) ? initialRecordId : undefined}
        heading="h2" allocationDraft={allocationDraft} creditDraft={creditDraft} trackedProposal={trackedProposal}
        onClearTrackedProposal={() => setTrackedProposal(null)} />
    </section>}
  </div>;
}
