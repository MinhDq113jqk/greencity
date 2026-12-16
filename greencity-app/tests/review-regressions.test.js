import test from 'node:test';
import assert from 'node:assert/strict';
import { build } from 'esbuild';
import { createRequire } from 'node:module';
import { fileURLToPath } from 'node:url';
import { createAuthenticatedAccount, getAllowedNav } from '../src/data/authSession.js';
import { computeFocusScrollDelta } from '../src/data/focusVisibility.js';
import { staffOverviews, staffPriorityLegend, staffQuickstartGuides } from '../src/data/staffOverview.js';
import { errorMessage, phrase, setMessageLanguage } from '../src/preferences/messages.js';
import { createApiClient } from '../src/services/apiClient.js';
import { createRealtimeHub, parseSseBuffer } from '../src/services/realtimeStream.js';
import {
  NOTIFICATION_ALERT_SOUND_URL,
  isBrowserNotificationEnabled,
  playNotificationAlertSound,
  requestBrowserNotificationPermission,
  setBrowserNotificationEnabled,
  showBrowserNotification,
} from '../src/services/browserNotifications.js';
import { readFileSync } from 'node:fs';

const require = createRequire(import.meta.url);
const React = require('react');
const code = (await build({
  stdin: { contents: "export {ResidentPortalView, resolveResidentRequestHandler, resolveResidentNextAction} from './ResidentPortalView'; export {WorkOrderWorkspace, resolveStaffRequestHandler, resolveStaffNextAction} from './WorkOrderWorkspace'; export {formatAppointmentWindow} from './RepairAppointmentPanel'; export {makeSupportUuid, withTimeoutSignal, collectDescription, VOICE_CAPTURE_CONSTRAINTS, SPEAKER_BOOST_STEPS, INCOMING_RINGTONE_URL, enhanceOpusFmtp, useIncomingRingtone, SupportGlobalCallBar} from './SupportVoiceCall'; export {StaffSupportHost} from './SupportChat'; export {CameraCaptureButton} from './CameraCaptureButton'; export {CreateServiceRequestForm} from './staff/CreateServiceRequestForm'; export {ExecutiveDashboardView} from './ExecutiveDashboardView'; export {FinanceWorkspace} from './FinanceWorkspace'; export {FinancialControlPanel, ReceivablePanel, FINANCE_KINDS, FINANCE_KIND_HINTS} from './FinancialControlPanel'; export {PaymentsPanel} from './PortalExtraPanels'; export {StaffLogin} from './staff/StaffLogin'; export {StaffOverview, classifyPriorityBadges} from './staff/StaffOverview'; export {BillingDesktopView} from './BillingDesktopView'; export {ParkingReconciliationPanel} from './ParkingReconciliationPanel'; export {LazySection, lazyNamed} from './LazySection';", resolveDir: fileURLToPath(new URL('../src/components/', import.meta.url)), loader: 'jsx' },
  bundle: true, platform: 'node', format: 'cjs', write: false,
  external: ['react', 'lucide-react'], loader: { '.css': 'empty' },
})).outputFiles[0].text;

// Separate hook slots for the parent and a rendered child; no browser/server.
function hookHost() {
  const scopes = new Map(); const effects = []; let slots; let index;
  const hooks = {
    useState(initial) { const i = index++; const current = slots; if (!(i in current)) current[i] = typeof initial === 'function' ? initial() : initial; return [current[i], value => { current[i] = typeof value === 'function' ? value(current[i]) : value; }]; },
    useRef(initial) { const i = index++; slots[i] ||= { current: initial }; return slots[i]; },
    useMemo(fn, deps) { const i = index++; if (!slots[i] || deps.some((v, n) => v !== slots[i].deps[n])) slots[i] = { deps, value: fn() }; return slots[i].value; },
    useCallback(fn, deps) { return hooks.useMemo(() => fn, deps); },
    useId() { const i = index++; return `hook-id-${i}`; },
    useEffect(fn, deps) { const i = index++; const current = slots; const previous = current[i]; if (!previous || deps.some((v, n) => v !== previous.deps[n])) effects.push(() => { previous?.cleanup?.(); current[i] = { deps, cleanup: fn() }; }); },
    useLayoutEffect(fn, deps) { return hooks.useEffect(fn, deps); },
  };
  return {
    hooks,
    render(fn, scope = 'parent') { if (!scopes.has(scope)) scopes.set(scope, []); slots = scopes.get(scope); index = 0; return fn(); },
    flush() { effects.splice(0).forEach(fn => fn()); },
    unmount() { scopes.forEach(current => current.forEach(slot => slot?.cleanup?.())); },
  };
}
function components(host) {
  const module = { exports: {} };
  const icons = new Proxy({}, { get: () => () => null });
  new Function('require', 'module', 'exports', code)(name => name === 'react' ? { ...React, ...host.hooks } : name === 'lucide-react' ? icons : require(name), module, module.exports);
  return module.exports;
}
function elements(tree, predicate) {
  if (!tree || typeof tree !== 'object') return [];
  if (Array.isArray(tree)) return tree.flatMap(child => elements(child, predicate));
  return [...(predicate(tree) ? [tree] : []), ...elements(tree.props?.children, predicate)];
}
function text(tree) {
  if (typeof tree === 'string' || typeof tree === 'number') return String(tree);
  if (Array.isArray(tree)) return tree.map(text).join('');
  return tree?.props ? text(tree.props.children) : '';
}
const tab = (tree, label) => elements(tree, e => e.type === 'button' && text(e) === label)[0];
const state = tree => elements(tree, e => e.type?.name === 'State')[0].props.state;
const unitSelect = tree => elements(elements(tree, e => e.props?.className === 'portal-unit-selector')[0], e => e.type === 'select')[0];
async function settle(host, render, ready) {
  for (let i = 0; i < 12; i++) {
    const tree = render(); host.flush(); await new Promise(resolve => setImmediate(resolve));
    if (ready(tree)) return tree;
  }
  assert.fail('Component did not reach the expected state');
}
const account = { fullName: 'Cư dân', roles: ['resident'], activeSiteId: 's1', allowedSites: [{ id: 's1', name: 'Khu A' }] };
function residentClient(profile) {
  const calls = [];
  const record = (name, args, result) => { calls.push({ name, args }); return Promise.resolve(result); };
  return { calls, client: {
    portalGet: (...args) => {
      if (args[0] === '/profile') {
        calls.push({ name: 'profile', args });
        return profile(...args);
      }
      return Promise.resolve({ items: [], cases: [], ledger: [], aging: {}, ledger_balance_vnd: 0 });
    },
    getResidentServiceRequestOptions: args => record('options', args, { units: [{ id: 'u1', unit_number: 'A-101', building_id: 'b1' }], categories: [], buildings: [] }),
    listResidentServiceRequests: args => record('requests', args, { items: [], total: 0 }),
    getResidentBillingSummary: (_asOf, args) => record('summary', args, { items: [], total_ar_balance_vnd: 0 }),
    listResidentBillingInvoices: (_asOf, args) => record('invoices', args, { items: [] }),
    listResidentBillingPayments: (_asOf, args) => record('payments', args, { items: [] }),
    listResidentNotifications: args => record('notifications', args, { items: [], unread_count: 0 }),
  } };
}
const unit = (id, permissions) => ({ id, unit_number: id, building_id: 'b1', permissions });
const profile = units => ({ selected_unit_id: units[0]?.id, units });
function browserHash(t) {
  const previous = globalThis.window;
  globalThis.window = { location: { hash: '' }, addEventListener() {}, removeEventListener() {} };
  t.after(() => { if (previous === undefined) delete globalThis.window; else globalThis.window = previous; });
}
const privateCalls = calls => calls.filter(c => ['requests', 'summary', 'invoices', 'payments'].includes(c.name));

test('resident core tabs remain available during profile loading/failure and retry restores scoped data', async t => {
  browserHash(t);
  let reject; let retry = false;
  const pending = new Promise((_resolve, failure) => { reject = failure; });
  const { client, calls } = residentClient(() => retry ? Promise.resolve(profile([unit('u1', ['requests', 'finance'])])) : pending);
  const host = hookHost(); t.after(() => host.unmount()); const { ResidentPortalView } = components(host);
  const render = () => host.render(() => ResidentPortalView({ account, client }));
  let tree = render(); host.flush();
  for (const label of ['Yêu cầu dịch vụ', 'Công nợ và hóa đơn']) assert.ok(tab(tree, label));
  tab(tree, 'Yêu cầu dịch vụ').props.onClick(); tree = render(); host.flush();
  assert.ok(text(tree).includes('Đang xác minh quyền truy cập căn hộ'));
  assert.equal(privateCalls(calls).length, 0);
  reject(new Error('Synthetic profile failure'));
  tree = await settle(host, render, tree => !!state(tree).error);
  assert.ok(tab(tree, 'Yêu cầu dịch vụ')); assert.ok(tab(tree, 'Công nợ và hóa đơn'));
  assert.ok(text(tree).includes('Bạn có thể tải lại thông tin căn hộ'));
  assert.equal(privateCalls(calls).length, 0);
  retry = true; tab(tree, 'Tải lại thông tin căn hộ').props.onClick();
  tree = await settle(host, render, tree => elements(tree, e => e.type?.name === 'ResidentRequestsPanel').length > 0 && privateCalls(calls).length === 1);
  assert.deepEqual(privateCalls(calls).map(c => c.name), ['requests']);
  assert.ok(privateCalls(calls).every(c => c.args.unitId === 'u1'));
  tab(tree, 'Công nợ và hóa đơn').props.onClick();
  tree = await settle(host, render, tree => privateCalls(calls).length === 4);
  assert.ok(privateCalls(calls).every(c => c.args.unitId === 'u1'));
  assert.equal(state(tree).error, null);
});

test('resident with no effective unit has a help route without requesting private data', async t => {
  browserHash(t);
  const { client, calls } = residentClient(() => Promise.resolve(profile([])));
  const host = hookHost(); t.after(() => host.unmount()); const { ResidentPortalView } = components(host);
  const render = () => host.render(() => ResidentPortalView({ account, client }));
  let tree = await settle(host, render, tree => !state(tree).loading);
  tab(tree, 'Yêu cầu dịch vụ').props.onClick(); tree = render(); host.flush();
  assert.ok(text(tree).includes('Ban quản lý cần xác nhận căn hộ'));
  assert.equal(elements(tree, e => e.type?.name === 'ResidentRequestsPanel').length, 0);
  assert.equal(privateCalls(calls).length, 0);
  assert.equal(tab(tree, 'Tải lại thông tin căn hộ').props.disabled, false);
  tab(tree, 'Mở GreenAssistant').props.onClick(); tree = render(); host.flush();
  assert.equal(elements(tree, e => e.type?.name === 'GroundedAssistantPanel').length, 1);
  assert.equal(privateCalls(calls).length, 0);
});

test('resident denied or missing selected unit cannot inherit another unit permissions', async t => {
  browserHash(t);
  let current = profile([unit('u1', []), unit('u2', [])]);
  const { client, calls } = residentClient(() => Promise.resolve(current));
  const host = hookHost(); t.after(() => host.unmount()); const { ResidentPortalView } = components(host);
  const render = () => host.render(() => ResidentPortalView({ account, client }));
  let tree = await settle(host, render, tree => !state(tree).loading && calls.filter(c => c.name === 'profile').length === 2);
  tab(tree, 'Công nợ và hóa đơn').props.onClick(); tree = render(); host.flush();
  assert.ok(text(tree).includes('chưa cấp quyền')); assert.equal(privateCalls(calls).length, 0);
  current = profile([unit('u1', ['requests', 'finance'])]);
  unitSelect(tree).props.onChange({ target: { value: 'u2' } });
  tree = await settle(host, render, tree => !state(tree).loading && calls.filter(c => c.name === 'profile').length === 3);
  tab(tree, 'Yêu cầu dịch vụ').props.onClick(); tree = render(); host.flush();
  assert.ok(text(tree).includes('chưa cấp quyền'));
  assert.equal(elements(tree, e => e.type?.name === 'ResidentRequestsPanel').length, 0);
  assert.equal(privateCalls(calls).length, 0);
});

test('resident request validation summary links to each invalid field', async t => {
  browserHash(t);
  const { client } = residentClient(() => Promise.resolve(profile([unit('u1', ['requests'])])));
  const host = hookHost(); t.after(() => host.unmount()); const { ResidentPortalView } = components(host);
  const render = () => host.render(() => ResidentPortalView({ account, client }));
  let tree = await settle(host, render, tree => !state(tree).loading && unitSelect(tree).props.value === 'u1');
  tab(tree, 'Yêu cầu dịch vụ').props.onClick(); tree = render();
  const panel = elements(tree, e => e.type?.name === 'ResidentRequestsPanel')[0];
  const errors = { unit_id: 'Chọn căn', category_id: 'Chọn loại', title: 'Nhập tiêu đề', description: 'Nhập mô tả' };
  const form = host.render(() => panel.type({ ...panel.props, showCreate: true, createErrors: errors }), 'requests');
  const summary = elements(form, e => e.props?.className?.includes('resident-validation-summary'))[0];
  assert.deepEqual(elements(summary, e => e.type === 'a').map(e => e.props.href), ['#resident-create-unit', '#resident-create-category', '#resident-create-title', '#resident-create-description']);
  assert.equal(elements(form, e => e.props?.['aria-invalid'] === true).length, 4);
});

test('financial controls retry options before loading only the active tab', async t => {
  const calls = []; let failed = true;
  const client = { portalGet: async path => { calls.push(path); if (path === '/finance/options') { if (failed) throw new Error('Synthetic options failure'); return { periods: [] }; } assert.ok(['/finance/reviews', '/finance/commands'].includes(path)); return { items: [] }; } };
  const host = hookHost(); t.after(() => host.unmount()); const { FinancialControlPanel } = components(host);
  const render = () => host.render(() => FinancialControlPanel({ client, account }));
  let tree = await settle(host, render, tree => !!state(tree).error);
  assert.deepEqual(calls, ['/finance/options']);
  assert.equal(elements(tree, e => e.type?.name === 'State' && e.props.state.error).length, 1);
  assert.ok(elements(tree, e => e.type === 'button').every(e => e.props.disabled));
  failed = false; state(tree).refresh();
  tree = await settle(host, render, tree => elements(tree, e => e.type?.name === 'State').length === 2 && !elements(tree, e => e.type?.name === 'State')[1].props.state.loading);
  assert.deepEqual(calls, ['/finance/options', '/finance/options', '/finance/reviews']);
  tab(tree, 'Hồ sơ tài chính').props.onClick();
  tree = await settle(host, render, tree => calls.includes('/finance/commands') && !elements(tree, e => e.type?.name === 'State')[1].props.state.loading);
  assert.deepEqual(calls, ['/finance/options', '/finance/options', '/finance/reviews', '/finance/commands']);
  failed = true; state(tree).refresh();
  tree = await settle(host, render, tree => !!state(tree).error);
  assert.equal(elements(tree, e => e.type?.name === 'FinanceProposal').length, 0);
  assert.equal(calls.filter(path => path === '/finance/commands').length, 1);
});

test('login guidance stays within one text span and CSKH menu names personal settings clearly', () => {
  const host = hookHost(); const { StaffLogin } = components(host);
  const tree = host.render(() => StaffLogin({}));
  const disclaimer = elements(tree, e => e.props?.className === 'staff-login-disclaimer')[0];
  assert.ok(disclaimer);
  assert.ok(elements(disclaimer, e => e.type === 'span' && text(e).includes('Quyền truy cập được xác nhận')).length === 1);
  assert.ok(!text(disclaimer).includes('/auth/me'));
  const cskh = createAuthenticatedAccount({ account_id: 'staff', username: 'staff', full_name: 'CSKH', roles: ['cskh'], active_site_id: 's1', allowed_sites: [{ id: 's1', name: 'Khu A' }] });
  const labels = getAllowedNav(cskh).map(item => item.label);
  assert.ok(labels.includes('Nhập dữ liệu căn hộ')); assert.ok(labels.includes('Tài khoản'));
  assert.ok(!labels.includes('Tài khoản & Quyền')); assert.ok(!labels.includes('Kỹ thuật & Bảo trì'));
  host.unmount();
});

test('external billing revision reloads the active financial tab without resetting it', async t => {
  const calls = []; let revision = 0;
  const client = { portalGet: async path => { calls.push(path); return path === '/finance/options' ? { periods: [] } : { items: [] }; } };
  const host = hookHost(); t.after(() => host.unmount()); const { FinancialControlPanel } = components(host);
  const render = () => host.render(() => FinancialControlPanel({ client, account, revision }));
  let tree = await settle(host, render, tree => elements(tree, e => e.type?.name === 'State').length === 2 && !elements(tree, e => e.type?.name === 'State')[1].props.state.loading);
  tab(tree, 'Hồ sơ tài chính').props.onClick();
  tree = await settle(host, render, tree => calls.includes('/finance/commands') && !elements(tree, e => e.type?.name === 'State')[1].props.state.loading);
  revision++;
  tree = await settle(host, render, tree => calls.filter(path => path === '/finance/commands').length === 2 && !elements(tree, e => e.type?.name === 'State')[1].props.state.loading);
  assert.equal(tab(tree, 'Hồ sơ tài chính').props['aria-pressed'], true);
  assert.equal(calls.filter(path => path === '/finance/options').length, 2);
  assert.equal(calls.filter(path => path === '/finance/reviews').length, 1);
});

test('draft billing run tells financial controls to reload after the command succeeds', async t => {
  const lists = {
    listBillingAccounts: [{ id: 'ba1', building_id: 'b1', account_number: 'BA1' }],
    listBillingFeePolicies: [{ code: 'PHI', building_id: 'b1', versions: [{ id: 'fv1', basis: 'UNIT_AREA_M2', published_at: '2026-10-01T00:00:00Z' }] }],
    listAccountingPeriods: [{ id: 'p1', building_id: 'b1', period_key: '2026-10', status: 'OPEN' }],
    listBillingRuns: [], listBillingInvoices: [], listBillingPayments: [], listUnmatchedPayments: [], listOverpaymentCredits: [],
  };
  const calls = []; const client = Object.fromEntries(Object.entries(lists).map(([name, items]) => [name, async () => ({ items })]));
  client.getPaymentMatchOptions = async () => ({ enabled: false });
  client.startBillingRun = async (body, options) => { calls.push({ body, options }); return { run_key: body.run_key, status: 'REVIEW' }; };
  const host = hookHost(); t.after(() => host.unmount()); const { BillingDesktopView } = components(host);
  const render = () => host.render(() => BillingDesktopView({ account, client }));
  const region = tree => elements(tree, e => e.props?.['aria-label'] === 'Tính nháp định kỳ')[0];
  const select = (tree, label) => elements(region(tree), e => e.type === 'select' && e.props.id === (label === 'Kỳ' ? 'billing-run-period' : 'billing-run-version'))[0];
  let tree = await settle(host, render, tree => !!region(tree));
  const control = tree => elements(tree, e => e.type?.name === 'FinancialControlPanel')[0];
  assert.equal(control(tree).props.revision, 0);
  assert.ok(text(region(tree)).includes('Bản tính chưa ghi công nợ'));
  select(tree, 'Kỳ').props.onChange({ target: { value: 'p1' } }); tree = render();
  select(tree, 'Version phí').props.onChange({ target: { value: 'fv1' } }); tree = render();
  elements(region(tree), e => e.type === 'form')[0].props.onSubmit({ preventDefault() {} });
  tree = await settle(host, render, tree => control(tree).props.revision === 1 && !!region(tree));
  assert.equal(calls.length, 1); assert.ok(calls[0].options.idempotencyKey);
  assert.equal(calls[0].body.accounting_period_id, 'p1'); assert.equal(calls[0].body.fee_policy_version_id, 'fv1');
  await control(tree).props.onChange(); tree = render();
  assert.equal(control(tree).props.revision, 1); // Child refresh must not cause a parent/child reload loop.
  client.listBillingFeePolicies = async () => ({ items: lists.listBillingFeePolicies.map(p => ({ ...p, versions: p.versions.map(v => ({ ...v, published_at: null })) })) });
  await control(tree).props.onChange(); tree = render();
  elements(region(tree), e => e.type === 'form')[0].props.onSubmit({ preventDefault() {} });
  assert.equal(calls.length, 1, 'A selected version invalidated by refresh must not start another run');
  client.listBillingFeePolicies = async () => ({ items: [...lists.listBillingFeePolicies] });
  client.listAccountingPeriods = async () => ({ items: lists.listAccountingPeriods.map(p => ({ ...p, status: 'LOCKED' })) });
  await control(tree).props.onChange(); tree = render();
  elements(region(tree), e => e.type === 'form')[0].props.onSubmit({ preventDefault() {} });
  assert.equal(calls.length, 1, 'A period locked after selection must not start another run');
});

test('parking detail ignores late results and errors, supports retry, and aborts on unmount', async t => {
  for (const obsoleteFailure of [false, true]) await t.test(obsoleteFailure ? 'late error' : 'late response', async t => {
    const pending = [];
    const reports = [{ id: 'report-a' }, { id: 'report-b' }];
    const client = { portalGet(path, _params, options) {
      if (path === '/resources') return Promise.resolve({ items: [] });
      if (path === '/control/parking-reconciliations') return Promise.resolve({ items: reports });
      return new Promise((resolve, reject) => pending.push({ path, options, resolve, reject }));
    } };
    const host = hookHost(); t.after(() => host.unmount());
    const { ParkingReconciliationPanel } = components(host);
    const render = () => host.render(() => ParkingReconciliationPanel({ client, buildingId: 'b1', roles: ['admin'] }));
    const list = tree => elements(tree, e => e.type?.name === 'Records' && e.props.items === reports)[0];
    const open = (tree, row) => elements(list(tree).props.children(row), e => e.type === 'button')[0].props.onClick();
    const detailState = tree => elements(tree, e => e.type?.name === 'State').at(-1).props.state;
    const snapshot = id => ({ id, policy_reference: `Căn cứ ${id}`, snapshot: { vehicles: [], slots: [], usage_batches: [] }, findings: [] });
    let tree = await settle(host, render, tree => !!list(tree));
    open(tree, reports[0]); tree = render(); host.flush();
    open(tree, reports[1]); tree = render(); host.flush();
    assert.equal(pending[0].options.signal.aborted, true);
    assert.equal(detailState(tree).loading, true);
    pending[1].resolve(snapshot('report-b'));
    tree = await settle(host, render, tree => detailState(tree).data?.id === 'report-b');
    if (obsoleteFailure) pending[0].reject(new Error('Lỗi từ báo cáo cũ'));
    else pending[0].resolve(snapshot('report-a'));
    await new Promise(resolve => setImmediate(resolve)); tree = render();
    assert.equal(detailState(tree).data.id, 'report-b'); assert.equal(detailState(tree).error, null);
    open(tree, reports[1]); tree = render(); host.flush();
    assert.equal(detailState(tree).data, null);
    pending[2].reject(new Error('Tải chi tiết chưa thành công'));
    tree = await settle(host, render, tree => !!detailState(tree).error);
    detailState(tree).refresh(); tree = render(); host.flush();
    pending[3].resolve(snapshot('report-b'));
    tree = await settle(host, render, tree => detailState(tree).data?.id === 'report-b');
    open(tree, reports[0]); render(); host.flush(); host.unmount();
    assert.equal(pending[4].options.signal.aborted, true);
    pending[4].resolve(snapshot('report-a'));
  });
});

test('billing view unlocks period creation for new buildings, transitions periods, and resolves finance UUIDs', async t => {
  const transitions = [];
  const periods = [{ id: 'p-open', building_id: 'b-new', period_key: '2026-11', period_start: '2026-11-01', period_end: '2026-11-30', status: 'OPEN', version: 1 }];
  const lists = {
    listBillingAccounts: [],
    listBillingFeePolicies: [],
    listAccountingPeriods: periods,
    listBillingRuns: [],
    listBillingInvoices: [],
    listBillingPayments: [{ id: 'pay-1', building_id: 'b-new', receipt_number: 'PT-2026-001', source_reference: 'CK-01', status: 'OVERPAID', amount_vnd: 500000, received_at: '2026-11-05T03:00:00Z' }],
    listUnmatchedPayments: [],
    listOverpaymentCredits: [{ id: 'cr-1', building_id: 'b-new', billing_account_id: 'ba-1', payment_id: 'pay-1', original_vnd: 200000, remaining_vnd: 200000, status: 'OPEN', version: 1 }],
  };
  const client = Object.fromEntries(Object.entries(lists).map(([name, items]) => [name, async () => ({ items })]));
  client.getPaymentMatchOptions = async () => ({ enabled: false });
  client.transitionAccountingPeriod = async (periodId, body, opts) => {
    transitions.push({ periodId, body, opts });
    periods[0] = { ...periods[0], status: body.status, version: periods[0].version + 1 };
    return periods[0];
  };
  const buildings = [{ id: 'b-new', code: 'T1', name: 'Tòa Tháp Mới T1' }];
  const host = hookHost(); t.after(() => host.unmount());
  const { FinanceWorkspace, BillingDesktopView, FinancialControlPanel } = components(host);
  const wsClient = { ...client, portalGet: async () => ({ buildings, units: [] }) };
  const wsTree = host.render(() => FinanceWorkspace({ account: { roles: ['director'] }, client: wsClient, onNavigate() {} }), 'workspace');
  assert.ok(text(wsTree).includes('Tài chính và công nợ'), 'FinanceWorkspace mounts cleanly without TDZ errors');
  const render = () => host.render(() => BillingDesktopView({ account, client, buildings }));
  let tree = await settle(host, render, current => !!elements(current, e => e.props?.['aria-label'] === 'Mở kỳ kế toán')[0]);
  const openSection = elements(tree, e => e.props?.['aria-label'] === 'Mở kỳ kế toán')[0];
  assert.ok(text(openSection).includes('Tòa Tháp Mới T1'), 'New building without BillingAccount must still appear in period selector');
  const creditSection = elements(tree, e => e.props?.['aria-label'] === 'Overpayment Credit')[0];
  assert.ok(text(creditSection).includes('PT-2026-001') && !text(creditSection).includes('pay-1'), 'Overpayment Credit resolves receipt number instead of raw UUID');
  const closingBtn = elements(tree, e => e.type === 'button' && text(e) === 'Chuyển chốt kỳ')[0];
  assert.ok(closingBtn);
  closingBtn.props.onClick();
  tree = await settle(host, render, current => !!elements(current, e => e.type === 'button' && text(current) && text(e) === 'Chốt kỳ')[0]);
  assert.equal(transitions.length, 1);
  assert.deepEqual(transitions[0].body, { status: 'CLOSING', expected_version: 1 });
  assert.ok(transitions[0].opts.idempotencyKey);

  const finClient = {
    portalGet: async path => {
      if (path === '/finance/options') {
        return {
          periods: [{ id: 'p-open', building_id: 'b-new', period_key: '2026-11', status: 'OPEN' }],
          invoices: [{ id: 'inv-1', building_id: 'b-new', billing_account_id: 'ba-1', invoice_number: 'INV-2026-11-001', status: 'ISSUED', outstanding_vnd: 100000 }],
          payments: [{ id: 'pay-1', building_id: 'b-new', billing_account_id: 'ba-1', receipt_number: 'PT-2026-001', status: 'RECEIVED' }],
          credits: [], deposits: [], accounts: [],
          staff_accounts: [{ id: 'staff-maker', name: 'Nguyễn Kế Toán' }, { id: 'staff-checker', name: 'Trần Giám Đốc' }],
        };
      }
      if (path === '/finance/commands') {
        return {
          items: [{
            id: 'cmd-1', kind: 'ALLOCATE', status: 'APPROVED', period_id: 'p-open', target_id: 'pay-1',
            account_id: 'staff-maker', approved_by_id: 'staff-checker', amount_vnd: 100000,
            reason: 'Phân bổ thu tiền', evidence_reference: 'PT-2026-001', version: 2,
            data: { allocations: [{ invoice_id: 'inv-1', amount_vnd: 100000 }] },
          }],
        };
      }
      return { items: [] };
    },
  };
  const renderPanel = () => host.render(() => FinancialControlPanel({ client: finClient, account, buildings, initialTab: 'commands' }), 'panel');
  const panelTree = await settle(host, renderPanel, current => !!elements(current, e => e.type?.name === 'Records')[0]?.props.items);
  const recordList = elements(panelTree, e => e.type?.name === 'Records')[0];
  const cardTree = recordList.props.children(recordList.props.items[0]);
  const cardText = text(cardTree);
  assert.ok(cardText.includes('PT-2026-001') && cardText.includes('INV-2026-11-001'), 'Command card displays receipt and invoice codes instead of raw UUIDs');
});

test('Phase 2: PaymentsPanel supports multi-invoice and partial-amount VietQR checkout', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { PaymentsPanel } = components(host);
  const postedIntents = [];
  const client = {
    portalGet: async path => {
      if (path === '/invoices') {
        return {
          items: [
            { id: 'inv-a', invoice_number: 'TB-2026-01', due_on: '2026-10-15', outstanding_vnd: 120000, status: 'ISSUED', items: [] },
            { id: 'inv-b', invoice_number: 'TB-2026-02', due_on: '2026-11-15', outstanding_vnd: 180000, status: 'ISSUED', items: [] },
          ],
        };
      }
      if (path === '/payment-intents') {
        return { configured: false, vietqr_configured: true, timo_demo_configured: false, items: [] };
      }
      return { items: [] };
    },
    portalCommand: async (path, body, opts) => {
      postedIntents.push({ path, body, opts });
      return {
        id: `intent-${postedIntents.length}`,
        provider: 'VIETQR',
        status: 'PENDING',
        payable: true,
        amount_vnd: body.amount_vnd || body.expected_amount_vnd,
        invoice_id: body.invoice_ids?.[0] || body.invoice_id,
        invoice_ids: body.invoice_ids || [body.invoice_id],
        allow_partial: Boolean(body.amount_vnd),
        reference: 'VQRBATCH00001',
        transfer_content: 'VQRBATCH00001',
        qr_image: 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAusB9Y9Zl1sAAAAASUVORK5CYII=',
      };
    },
  };
  const prevDoc = globalThis.document;
  globalThis.document = { hidden: true, addEventListener() {}, removeEventListener() {} };
  t.after(() => { if (prevDoc === undefined) delete globalThis.document; else globalThis.document = prevDoc; });

  const render = () => host.render(() => PaymentsPanel({ client, unitId: 'u-101' }));
  let tree = await settle(host, render, current => !!elements(current, e => e.type === 'button' && text(e).includes('Tạo mã thanh toán theo lựa chọn'))[0]);
  assert.ok(text(tree).includes('Đã chọn 2 hóa đơn'));

  const amountField = elements(tree, e => e.type?.name === 'Field' && e.props.label.includes('Số tiền muốn thanh toán'))[0];
  amountField.props.onChange({ target: { value: '200000' } });
  tree = render();
  host.flush();
  const batchBtn = elements(tree, e => e.type === 'button' && text(e).includes('Tạo mã thanh toán theo lựa chọn'))[0];
  await batchBtn.props.onClick();
  assert.equal(postedIntents.length, 1);
  assert.deepEqual(postedIntents[0].body, {
    unit_id: 'u-101',
    invoice_ids: ['inv-a', 'inv-b'],
    provider: 'VIETQR',
    expected_amount_vnd: 300000,
    amount_vnd: 200000,
  });

  // Verify resumed multi-invoice intent (from GET /payment-intents without invoiceLabel) renders all invoice codes
  const resumeClient = {
    ...client,
    portalGet: async path => {
      if (path === '/invoices') {
        return {
          items: [
            { id: 'inv-a', invoice_number: 'TB-2026-01', due_on: '2026-10-15', outstanding_vnd: 120000, status: 'ISSUED', items: [] },
            { id: 'inv-b', invoice_number: 'TB-2026-02', due_on: '2026-11-15', outstanding_vnd: 180000, status: 'ISSUED', items: [] },
          ],
        };
      }
      if (path === '/payment-intents') {
        return {
          configured: false, vietqr_configured: true, timo_demo_configured: false,
          items: [{
            id: 'intent-resumed', provider: 'VIETQR', status: 'PENDING', amount_vnd: 200000,
            invoice_id: 'inv-a', invoice_ids: ['inv-a', 'inv-b'], allow_partial: true,
            reference: 'VQRRESUME001', expires_at: new Date(Date.now() + 300_000).toISOString(),
          }],
        };
      }
      return { items: [] };
    },
  };
  const renderResumed = () => host.render(() => PaymentsPanel({ client: resumeClient, unitId: 'u-101' }), 'resumed');
  const resumedTree = await settle(host, renderResumed, current => !!elements(current, e => e.type?.name === 'VietQrCheckout')[0]?.props.invoiceLabel);
  const checkoutEl = elements(resumedTree, e => e.type?.name === 'VietQrCheckout')[0];
  assert.equal(checkoutEl.props.invoiceLabel, 'TB-2026-01, TB-2026-02');
  const checkoutRendered = host.render(() => checkoutEl.type(checkoutEl.props), 'resumed-checkout');
  assert.ok(text(checkoutRendered).includes('Thanh toán VietQR · TB-2026-01, TB-2026-02'));
  const historyList = elements(resumedTree, e => e.type?.name === 'Records').find(e => e.props.items?.[0]?.id === 'intent-resumed');
  const historyItemText = text(historyList.props.children(historyList.props.items[0]));
  assert.ok(historyItemText.includes('Hóa đơn: TB-2026-01, TB-2026-02'));
  assert.ok(historyItemText.includes('Thanh toán một phần'));
});

test('Phase 2: BillingDesktopView quick credit offset and ReceivablePanel building/aging filters', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { BillingDesktopView, ReceivablePanel } = components(host);
  const commands = [];
  const billingClient = {
    listBillingAccounts: async () => ({ items: [{ id: 'ba-1', building_id: 'b-1', account_number: 'BA-A101', status: 'ACTIVE' }] }),
    listAccountingPeriods: async () => ({ items: [{ id: 'p-1', building_id: 'b-1', period_key: '2026-12', period_start: '2026-12-01', period_end: '2026-12-31', status: 'OPEN', version: 1 }] }),
    listBillingFeePolicies: async () => ({ items: [] }),
    listBillingRuns: async () => ({ items: [] }),
    listBillingPayments: async () => ({ items: [{ id: 'pay-over', building_id: 'b-1', billing_account_id: 'ba-1', receipt_number: 'PT-OVER-01', source_reference: 'REF-1', amount_vnd: 500000, received_at: '2026-12-01T00:00:00Z', status: 'OVERPAID' }] }),
    listUnmatchedPayments: async () => ({ items: [] }),
    listOverpaymentCredits: async () => ({ items: [{ id: 'cred-1', building_id: 'b-1', billing_account_id: 'ba-1', payment_id: 'pay-over', status: 'OPEN', original_vnd: 150000, remaining_vnd: 150000 }] }),
    listBillingInvoices: async () => ({ items: [{ id: 'inv-due', building_id: 'b-1', billing_account_id: 'ba-1', invoice_number: 'INV-DUE-01', due_on: '2026-12-15', outstanding_vnd: 200000, status: 'ISSUED' }] }),
    getPaymentMatchOptions: async () => ({ enabled: false }),
    portalGet: async () => ({ periods: [], invoices: [], payments: [], credits: [], deposits: [], accounts: [], staff_accounts: [], items: [] }),
    portalCommand: async (path, body, opts) => {
      commands.push({ path, body, opts });
      return path.endsWith('/preview') ? { calculation_hash: 'a'.repeat(64), amount_vnd: body.amount_vnd } : { id: 'cmd-credit-1', status: 'SUBMITTED' };
    },
  };
  const renderDesktop = () => host.render(() => BillingDesktopView({ client: billingClient, account: { roles: ['accountant'] }, buildings: [{ id: 'b-1', code: 'A', name: 'Tòa A' }] }));
  const desktopTree = await settle(host, renderDesktop, current => !!elements(current, e => e.type === 'button' && text(e) === 'Bù trừ & trình duyệt')[0]);
  await elements(desktopTree, e => e.type === 'button' && text(e) === 'Bù trừ & trình duyệt')[0].props.onClick();
  await settle(host, renderDesktop, () => commands.length === 2);
  assert.equal(commands[0].path, '/finance/commands/preview');
  assert.equal(commands[1].path, '/finance/commands');
  assert.equal(commands[1].body.kind, 'CREDIT_USE');
  assert.equal(commands[1].body.submit_for_approval, true);
  assert.deepEqual(commands[1].body.data.allocations, [{ invoice_id: 'inv-due', amount_vnd: 150000 }]);

  const arReads = [];
  const arClient = {
    portalGet: async (path, params) => {
      arReads.push({ path, params });
      return {
        aging: { CURRENT: 0, '1_30': 250000, '31_60': 0, '61_90': 0, OVER_90: 400000, NO_DUE_DATE: 0 },
        ledger_balance_vnd: 500000,
        open_credits_vnd: 150000,
        items: [
          { id: 'inv-1', invoice_number: 'INV-A101', account_number: 'BA-A101', unit_number: 'A-101', building_id: 'b-1', building_name: 'Tòa A', due_on: '2026-11-15', days_overdue: 20, bucket: '1_30', outstanding_vnd: 250000, disputed_vnd: 50000 },
          { id: 'inv-2', invoice_number: 'INV-A202', account_number: 'BA-A202', unit_number: 'A-202', building_id: 'b-1', building_name: 'Tòa A', due_on: '2026-08-01', days_overdue: 120, bucket: 'OVER_90', outstanding_vnd: 400000, disputed_vnd: 0 },
        ],
        cases: [{ id: 'case-1', kind: 'DISPUTE', status: 'OPEN', amount_vnd: 50000, reason: 'Kiểm tra chỉ số nước', invoice_number: 'INV-A101', unit_number: 'A-101', version: 1 }],
        ledger: [],
      };
    },
    portalCommand: async () => ({ id: 'ar-cmd' }),
  };
  const renderAr = () => host.render(() => ReceivablePanel({ client: arClient, manager: true, buildings: [{ id: 'b-1', name: 'Tòa A' }, { id: 'b-2', name: 'Tòa B' }] }), 'ar');
  let arTree = await settle(host, renderAr, current => text(current).includes('INV-A101'));
  assert.ok(text(arTree).includes('Tiền thừa chưa bù trừ'), 'Displays unapplied overpayment credit alongside AR');
  const bucketSelect = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Nhóm tuổi nợ')[0].props.children;
  bucketSelect.props.onChange({ target: { value: 'OVER_90' } });
  arTree = renderAr();
  host.flush();
  const tableSection = elements(arTree, e => e.props?.['aria-label'] === 'Danh sách công nợ phải thu')[0];
  assert.ok(text(tableSection).includes('INV-A202') && !text(tableSection).includes('INV-A101'));
  const selectFollowupBtn = elements(tableSection, e => e.type === 'button' && text(e) === 'Chọn theo dõi')[0];
  selectFollowupBtn.props.onClick();
  arTree = renderAr();
  const amountInput = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Số tiền (VND)')[0];
  assert.equal(amountInput.props.value, '400000');

  const buildingSelect = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Tòa nhà')[0].props.children;
  buildingSelect.props.onChange({ target: { value: 'b-2' } });
  await settle(host, renderAr, () => arReads.some(r => r.params?.building_id === 'b-2'));

  // Verify empty filter message when search query matches 0 rows
  const searchField = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Tìm căn hộ / hóa đơn')[0];
  searchField.props.onChange({ target: { value: 'KHONG-TON-TAI' } });
  arTree = renderAr();
  assert.ok(text(arTree).includes('Không có hóa đơn khớp bộ lọc đang chọn.'));

  // Verify trimmed catalog keys & localized Phase 2 error messages in English and Vietnamese
  t.after(() => setMessageLanguage('vi'));
  setMessageLanguage('en');
  assert.equal(phrase(' · Tiền thừa chưa bù trừ: {0}', '150,000'), ' · Unapplied overpayment credit: 150,000');
  assert.equal(
    errorMessage({ status: 409, code: 'ERR-CREDIT-USE-IN-PROGRESS', message: 'Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.' }),
    'An overpayment credit offset proposal is already in progress. Open the existing record.',
  );
  assert.equal(
    errorMessage({ status: 422, code: 'ERR-PAYMENT-AMOUNT', message: 'Số tiền thanh toán vượt tổng số còn phải trả của hóa đơn đã chọn.' }),
    'Payment amount exceeds the total remaining balance of the selected invoices.',
  );
  setMessageLanguage('vi');
  assert.equal(
    errorMessage({ status: 409, code: 'ERR-CREDIT-USE-IN-PROGRESS', message: 'Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.' }),
    'Khoản tiền thừa đã có đề nghị bù trừ đang xử lý. Hãy mở hồ sơ hiện có.',
  );
});

test('Phase 3: BillingDesktopView auto-match & 1-click allocation, ReceivablePanel batch reminders & AR export', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { BillingDesktopView, ReceivablePanel } = components(host);

  // 1. Verify apiClient contracts for autoMatchUnmatchedPayments and exportFinanceAr
  const seenRequests = [];
  const rawClient = createApiClient({
    baseUrl: 'https://api.example.test/api/v1',
    fetchImpl: async (url, init = {}) => {
      seenRequests.push({ url, init });
      if (url.includes('/auth/login')) {
        return new Response(JSON.stringify({ access_token: 'tok-p3' }), { status: 200, headers: { 'content-type': 'application/json' } });
      }
      if (url.includes('/auth/me')) {
        return new Response(JSON.stringify({
          account_id: 'acc-1', username: 'acc', full_name: 'Kế toán', tenant_id: 't-1',
          active_site_id: 's-1', roles: ['accountant'], allowed_sites: [{ id: 's-1', code: 'S1', name: 'Site 1' }],
          buildings: [], permissions: [],
        }), { status: 200, headers: { 'content-type': 'application/json' } });
      }
      if (url.includes('/billing/unmatched-payments/auto-match')) {
        return new Response(JSON.stringify({
          dry_run: false, scanned_count: 2, matched_count: 1, skipped_count: 1,
          items: [{
            unmatched_payment_id: 'unm-1', payment_id: 'pay-1', receipt_number: 'PT-01',
            amount_vnd: 250000, billing_account_id: 'ba-1', account_number: 'BA-A101',
            unit_number: 'A-101', reasons: ['ACCOUNT_NUMBER'],
          }],
        }), { status: 200, headers: { 'content-type': 'application/json' } });
      }
      if (url.includes('/portal/finance/ar/export')) {
        return new Response('col1,col2\n1,2\n', {
          status: 200,
          headers: {
            'content-type': 'text/csv; charset=utf-8',
            'content-disposition': "attachment; filename*=UTF-8''Bao-cao-tuoi-no-AR-2026-12-05.csv",
          },
        });
      }
      throw new Error(`Unexpected URL: ${url}`);
    },
  });
  await rawClient.authenticate('acc', 'secret123456');
  await assert.rejects(() => rawClient.autoMatchUnmatchedPayments({}), TypeError);
  const autoMatched = await rawClient.autoMatchUnmatchedPayments({ buildingId: 'b-1', dryRun: false }, { idempotencyKey: 'am-key-1' });
  assert.equal(autoMatched.matched_count, 1);
  const exported = await rawClient.exportFinanceAr({ buildingId: 'b-1', bucket: '1_30', fileFormat: 'csv' });
  assert.equal(exported.filename, 'Bao-cao-tuoi-no-AR-2026-12-05.csv');
  assert.ok(seenRequests.some(r => r.url.includes('building_id=b-1') && r.url.includes('bucket=1_30') && r.url.includes('file_format=csv')));

  // 2. Verify BillingDesktopView auto-match button + 1-click "Phân bổ & trình duyệt" alongside exact "Phân bổ"
  const toasts = [];
  const commands = [];
  let autoMatchCalls = 0;
  const billingClient = {
    listBillingAccounts: async () => ({ items: [{ id: 'ba-1', building_id: 'b-1', account_number: 'BA-A101', status: 'ACTIVE' }] }),
    listAccountingPeriods: async () => ({ items: [{ id: 'p-1', building_id: 'b-1', period_key: '2026-12', period_start: '2026-12-01', period_end: '2026-12-31', status: 'OPEN', version: 1 }] }),
    listBillingFeePolicies: async () => ({ items: [] }),
    listBillingRuns: async () => ({ items: [] }),
    listBillingPayments: async () => ({ items: [{ id: 'pay-rec', building_id: 'b-1', billing_account_id: 'ba-1', accounting_period_id: 'p-1', receipt_number: 'PT-REC-01', source_reference: 'BA-A101', amount_vnd: 180000, received_at: '2026-12-05T08:00:00Z', status: 'RECEIVED' }] }),
    listUnmatchedPayments: async () => ({ items: [{ id: 'unm-1', building_id: 'b-1', receipt_number: 'UNM-01', source_reference: 'BA-A101', reason: 'Thiếu mã tài khoản phí', amount_vnd: 250000, status: 'OPEN', version: 1 }] }),
    listOverpaymentCredits: async () => ({ items: [] }),
    listBillingInvoices: async () => ({ items: [{ id: 'inv-open', building_id: 'b-1', billing_account_id: 'ba-1', invoice_number: 'INV-OPEN-01', due_on: '2026-12-10', outstanding_vnd: 200000, status: 'ISSUED' }] }),
    getPaymentMatchOptions: async () => ({ enabled: false }),
    autoMatchUnmatchedPayments: async () => {
      autoMatchCalls += 1;
      return { dry_run: false, scanned_count: 1, matched_count: 1, skipped_count: 0, items: [] };
    },
    portalGet: async () => ({ periods: [], invoices: [], payments: [], credits: [], deposits: [], accounts: [], staff_accounts: [], items: [] }),
    portalCommand: async (path, body, opts) => {
      commands.push({ path, body, opts });
      return path.endsWith('/preview') ? { calculation_hash: 'b'.repeat(64), amount_vnd: body.amount_vnd } : { id: 'cmd-alloc-1', status: 'SUBMITTED' };
    },
  };
  const renderDesktop = () => host.render(() => BillingDesktopView({
    client: billingClient,
    account: { roles: ['accountant'] },
    buildings: [{ id: 'b-1', code: 'A', name: 'Tòa A' }],
    onToast: msg => toasts.push(msg),
  }), 'p3-desktop');
  const desktopTree = await settle(host, renderDesktop, current =>
    !!elements(current, e => e.type === 'button' && text(e) === 'Tự động gắn mã khớp chuẩn')[0]
    && !!elements(current, e => e.type === 'button' && text(e) === 'Phân bổ & trình duyệt')[0]
    && !!elements(current, e => e.type === 'button' && text(e) === 'Phân bổ')[0]);

  await elements(desktopTree, e => e.type === 'button' && text(e) === 'Tự động gắn mã khớp chuẩn')[0].props.onClick();
  await settle(host, renderDesktop, () => autoMatchCalls === 1 && toasts.length >= 1);
  assert.ok(toasts[0].includes('Đã tự động gắn 1 khoản thu khớp chuẩn'));

  const refreshedTree = renderDesktop();
  await elements(refreshedTree, e => e.type === 'button' && text(e) === 'Phân bổ & trình duyệt')[0].props.onClick();
  const postAllocTree = await settle(host, renderDesktop, current =>
    commands.length === 2 && elements(current, e => e.type?.name === 'FinancialControlPanel')[0]?.props.trackedProposal?.id === 'cmd-alloc-1');
  assert.equal(commands[0].path, '/finance/commands/preview');
  assert.equal(commands[1].path, '/finance/commands');
  assert.equal(commands[1].body.kind, 'ALLOCATE');
  assert.equal(commands[1].body.submit_for_approval, true);
  assert.deepEqual(commands[1].body.data.allocations, [{ invoice_id: 'inv-open', amount_vnd: 180000 }]);
  assert.equal(elements(postAllocTree, e => e.type?.name === 'FinancialControlPanel')[0].props.trackedProposal.id, 'cmd-alloc-1');

  // 3. Verify ReceivablePanel export buttons + batch reminders preview & send
  const exportsCalled = [];
  const batchCalls = [];
  const arClient = {
    portalGet: async () => ({
      aging: { CURRENT: 0, '1_30': 250000, '31_60': 0, '61_90': 0, OVER_90: 0, NO_DUE_DATE: 0 },
      ledger_balance_vnd: 250000,
      open_credits_vnd: 0,
      items: [
        { id: 'inv-1', invoice_number: 'INV-A101', account_number: 'BA-A101', unit_number: 'A-101', building_id: 'b-1', building_name: 'Tòa A', due_on: '2026-11-20', days_overdue: 15, bucket: '1_30', outstanding_vnd: 250000, disputed_vnd: 50000 },
      ],
      cases: [],
      ledger: [],
    }),
    exportFinanceAr: async opts => {
      exportsCalled.push(opts);
      return { blob: new Blob(['ok']), filename: `ar.${opts.fileFormat}`, contentType: 'text/csv', correlationId: 'c-1' };
    },
    portalCommand: async (path, body, opts) => {
      batchCalls.push({ path, body, opts });
      return {
        dry_run: body.dry_run,
        stage: body.stage,
        scanned_count: 1,
        eligible_count: 1,
        created_count: body.dry_run ? 0 : 1,
        total_reminded_vnd: 200000,
        skipped_cooldown_count: 0,
        skipped_disputed_count: 0,
        skipped_missing_liability_count: 1,
        created_case_ids: body.dry_run ? [] : ['case-rem-1'],
        items: [],
      };
    },
  };
  const renderAr = () => host.render(() => ReceivablePanel({ client: arClient, manager: true, buildings: [{ id: 'b-1', name: 'Tòa A' }] }), 'p3-ar');
  let arTree = await settle(host, renderAr, current => text(current).includes('INV-A101'));
  await elements(arTree, e => e.type === 'button' && text(e) === 'Xuất Excel (.xlsx)')[0].props.onClick();
  await elements(arTree, e => e.type === 'button' && text(e) === 'Xuất CSV')[0].props.onClick();
  assert.equal(exportsCalled.length, 2);
  assert.equal(exportsCalled[0].fileFormat, 'xlsx');
  assert.equal(exportsCalled[1].fileFormat, 'csv');

  // Client-side integer validation rejects float cooldown_days before hitting network
  const cooldownField = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Giãn cách chống nhắc trùng (ngày)')[0];
  cooldownField.props.onChange({ target: { type: 'number', value: '1.5' } });
  arTree = renderAr();
  await elements(arTree, e => e.type === 'button' && text(e) === 'Xem trước lô nhắc nợ')[0].props.onClick();
  arTree = renderAr();
  assert.equal(batchCalls.length, 0);
  const batchFormInvalid = elements(arTree, e => e.type === 'form' && e.props?.['aria-label'] === 'Nhắc nợ tự động hàng loạt')[0];
  const batchErrorNode = elements(batchFormInvalid, e => e.type?.name === 'State')[0];
  assert.ok(text(batchErrorNode.type(batchErrorNode.props)).includes('Giãn cách chống nhắc trùng phải là số nguyên từ 0 đến 90 ngày.'));

  const cooldownFieldValid = elements(arTree, e => e.type?.name === 'Field' && e.props.label === 'Giãn cách chống nhắc trùng (ngày)')[0];
  cooldownFieldValid.props.onChange({ target: { type: 'number', value: '3' } });
  arTree = renderAr();
  await elements(arTree, e => e.type === 'button' && text(e) === 'Xem trước lô nhắc nợ')[0].props.onClick();
  arTree = await settle(host, renderAr, current => text(current).includes('Xem trước: 1 hóa đơn đủ điều kiện'));
  assert.ok(text(arTree).includes('Thiếu căn cứ chịu phí: 1.'));
  assert.equal(batchCalls[0].path, '/finance/ar/batch-reminders');
  assert.equal(batchCalls[0].body.dry_run, true);

  const batchFormEl = elements(arTree, e => e.type === 'form' && e.props?.['aria-label'] === 'Nhắc nợ tự động hàng loạt')[0];
  await batchFormEl.props.onSubmit({ preventDefault: () => {} });
  arTree = await settle(host, renderAr, current => text(current).includes('Đã gửi 1 hồ sơ nhắc nợ'));
  assert.equal(batchCalls[1].body.dry_run, false);

  t.after(() => setMessageLanguage('vi'));
  setMessageLanguage('en');
  assert.equal(
    phrase('Đã tự động gắn {0} khoản thu khớp chuẩn (bỏ qua {1} khoản cần kiểm tra thủ công).', 2, 1),
    'Auto-matched 2 unambiguous receipts (skipped 1 requiring manual review).',
  );
  assert.equal(
    phrase(' · Thiếu căn cứ chịu phí: {0}.', 1),
    ' · Missing liability snapshot: 1.',
  );
  setMessageLanguage('vi');
});

test('P1/P2 review regressions: LazySection failing loader does not loop requests and BillingDesktopView paginates/searches payments > 200', async t => {
  const host = hookHost();
  t.after(() => host.unmount());

  // 1. P2: LazySection + lazyNamed must NOT recreate React.lazy on rejection (1 request per attempt, never hundreds)
  let currentAttemptValue = 0;
  const hostWithContext = {
    ...host,
    hooks: {
      ...host.hooks,
      useContext: () => currentAttemptValue,
    },
  };
  const { BillingDesktopView, LazySection, lazyNamed } = components(hostWithContext);

  let loaderCalls = 0;
  let shouldFail = true;
  const FlakyChunk = lazyNamed(() => {
    loaderCalls += 1;
    if (shouldFail) return Promise.reject(new Error('ChunkLoadError: network down'));
    return Promise.resolve({ RecoveredPanel: () => React.createElement('div', null, 'Đã khôi phục màn hình') });
  }, 'RecoveredPanel');

  // Render 1 (attempt 0): React.lazy initializes payload once and throws Promise to Suspense
  const wrapperEl1 = FlakyChunk({});
  assert.throws(() => wrapperEl1.type._init(wrapperEl1.type._payload));
  assert.equal(loaderCalls, 1);

  // Wait for promise rejection microtask to settle
  await new Promise(resolve => setImmediate(resolve));

  // Render 2..10 (still attempt 0): React re-renders after ping; wrapper MUST return the SAME rejected lazy type
  // so React throws the Error to LazySection.getDerivedStateFromError instead of firing a 2nd..100th loader() call!
  for (let i = 0; i < 10; i++) {
    const rerenderEl = FlakyChunk({});
    assert.strictEqual(rerenderEl.type, wrapperEl1.type);
    assert.throws(() => rerenderEl.type._init(rerenderEl.type._payload), /ChunkLoadError/);
  }
  assert.equal(loaderCalls, 1, 'Rejected lazy chunk must not trigger repeated network requests before manual retry');

  // LazySection boundary catches the error and renders the Retry button; clicking Retry bumps attempt -> 1
  const sectionInstance = new LazySection({});
  Object.assign(sectionInstance.state, LazySection.getDerivedStateFromError(new Error('ChunkLoadError')));
  sectionInstance.setState = updater => {
    const patch = typeof updater === 'function' ? updater(sectionInstance.state) : updater;
    sectionInstance.state = { ...sectionInstance.state, ...patch };
  };
  const errorTree = sectionInstance.render();
  const retryBtn = elements(errorTree, e => e.type === 'button' && text(e) === 'Thử lại')[0];
  assert.ok(retryBtn, 'Expected Thử lại button in LazySection error state');

  shouldFail = false;
  retryBtn.props.onClick();
  assert.equal(sectionInstance.state.hasError, false);
  assert.equal(sectionInstance.state.attempt, 1);
  currentAttemptValue = sectionInstance.state.attempt;

  const wrapperAfterRetry = FlakyChunk({});
  assert.notStrictEqual(wrapperAfterRetry.type, wrapperEl1.type);
  try {
    wrapperAfterRetry.type._init(wrapperAfterRetry.type._payload);
  } catch {
    // Initial Suspense promise
  }
  await new Promise(resolve => setImmediate(resolve));
  const ResolvedComponent = wrapperAfterRetry.type._init(wrapperAfterRetry.type._payload);
  assert.equal(loaderCalls, 2, 'Manual retry should issue exactly 1 new chunk request');
  assert.equal(text(ResolvedComponent({})), 'Đã khôi phục màn hình');

  // 2. P1: apiClient & BillingDesktopView load/search/paginate payments & unmatched payments beyond record #200
  const apiUrls = [];
  const rawClient = createApiClient({
    baseUrl: '/api/v1',
    fetchImpl: async url => {
      apiUrls.push(url);
      if (url.endsWith('/billing/payments') || url.includes('/billing/payments?')) {
        return new Response(JSON.stringify({ items: [], total: 245, has_more: true }), {
          status: 200, headers: { 'content-type': 'application/json' },
        });
      }
      if (url.endsWith('/billing/unmatched-payments') || url.includes('/billing/unmatched-payments?')) {
        return new Response(JSON.stringify({ items: [], total: 212, has_more: true }), {
          status: 200, headers: { 'content-type': 'application/json' },
        });
      }
      throw new Error(`Unexpected URL: ${url}`);
    },
  });
  await rawClient.listBillingPayments({});
  await rawClient.listUnmatchedPayments({});
  assert.ok(apiUrls[0].endsWith('/api/v1/billing/payments'), 'Default payments call must have clean path with no query string');
  assert.ok(apiUrls[1].endsWith('/api/v1/billing/unmatched-payments'), 'Default unmatched call must have clean path with no query string');

  await rawClient.listBillingPayments({ q: 'PT-OLD-245', status: 'RECEIVED', offset: 200, limit: 50 });
  await rawClient.listUnmatchedPayments({ q: 'UNM-OLD-212', status: 'OPEN', offset: 200 });
  assert.ok(apiUrls[2].includes('q=PT-OLD-245') && apiUrls[2].includes('status=RECEIVED') && apiUrls[2].includes('offset=200'));
  assert.ok(apiUrls[3].includes('q=UNM-OLD-212') && apiUrls[3].includes('status=OPEN') && apiUrls[3].includes('offset=200'));

  const paymentCalls = [];
  const unmatchedCalls = [];
  const page1Pay = { id: 'pay-001', building_id: 'b-1', billing_account_id: 'ba-1', accounting_period_id: 'p-1', receipt_number: 'PT-NEW-001', source_reference: 'REF-001', amount_vnd: 100000, received_at: '2026-12-06T08:00:00Z', status: 'ALLOCATED' };
  const page2OldPay = { id: 'pay-245', building_id: 'b-1', billing_account_id: 'ba-1', accounting_period_id: 'p-1', receipt_number: 'PT-OLD-245', source_reference: 'REF-245', amount_vnd: 350000, received_at: '2026-08-01T08:00:00Z', status: 'RECEIVED' };
  const page1Unm = { id: 'unm-001', building_id: 'b-1', receipt_number: 'UNM-NEW-001', source_reference: 'CK-001', reason: 'Thiếu mã', amount_vnd: 120000, status: 'OPEN', version: 1 };
  const page2OldUnm = { id: 'unm-212', building_id: 'b-1', receipt_number: 'UNM-OLD-212', source_reference: 'CK-212', reason: 'Thiếu mã', amount_vnd: 420000, status: 'OPEN', version: 1 };

  const paginatedBillingClient = {
    listBillingAccounts: async () => ({ items: [{ id: 'ba-1', building_id: 'b-1', account_number: 'BA-W101', status: 'ACTIVE' }] }),
    listAccountingPeriods: async () => ({ items: [{ id: 'p-1', building_id: 'b-1', period_key: '2026-12', period_start: '2026-12-01', period_end: '2026-12-31', status: 'OPEN', version: 1 }] }),
    listBillingFeePolicies: async () => ({ items: [] }),
    listBillingRuns: async () => ({ items: [] }),
    listOverpaymentCredits: async () => ({ items: [] }),
    getPaymentMatchOptions: async () => ({ enabled: false }),
    portalGet: async () => ({ periods: [], invoices: [], payments: [], credits: [], deposits: [], accounts: [], staff_accounts: [], items: [] }),
    listBillingPayments: async (opts = {}) => {
      paymentCalls.push(opts);
      if (opts.offset > 0) return { items: [page2OldPay], total: 245, has_more: false };
      return { items: [page1Pay], total: 245, has_more: true };
    },
    listUnmatchedPayments: async (opts = {}) => {
      unmatchedCalls.push(opts);
      if (opts.offset > 0) return { items: [page2OldUnm], total: 212, has_more: false };
      return { items: [page1Unm], total: 212, has_more: true };
    },
  };

  const renderPaginated = () => hostWithContext.render(() => BillingDesktopView({
    client: paginatedBillingClient,
    account: { roles: ['accountant'] },
    buildings: [{ id: 'b-1', code: 'W1', name: 'Tòa W1' }],
  }), 'p1-paginated-billing');

  let pTree = await settle(hostWithContext, renderPaginated, current =>
    text(current).includes('1/245 khoản thu')
    && !!elements(current, e => e.type === 'button' && text(e) === 'Tải thêm khoản thu')[0]
    && !!elements(current, e => e.type === 'button' && text(e) === 'Tải thêm khoản chờ đối soát')[0]);

  await elements(pTree, e => e.type === 'button' && text(e) === 'Tải thêm khoản thu')[0].props.onClick();
  await elements(pTree, e => e.type === 'button' && text(e) === 'Tải thêm khoản chờ đối soát')[0].props.onClick();

  pTree = await settle(hostWithContext, renderPaginated, current =>
    text(current).includes('PT-OLD-245') && text(current).includes('UNM-OLD-212'));
  assert.ok(paymentCalls.some(c => c.offset === 1));
  assert.ok(unmatchedCalls.some(c => c.offset === 1));
});

test('billing ignores pages from previous filters and reads every credit receipt from the credit list', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { BillingDesktopView } = components(host);
  const pending = {};
  const creditPaymentLookups = [];
  const credits = Array.from({ length: 12 }, (_, index) => ({
    id: 'credit-' + index,
    building_id: 'b-1',
    billing_account_id: 'ba-1',
    payment_id: 'credit-payment-' + index,
    source_receipt_number: 'CREDIT-RECEIPT-' + (index + 1),
    original_vnd: 30000,
    remaining_vnd: 30000,
    status: 'OPEN',
  }));
  const payment = (id, status) => ({
    id, building_id: 'b-1', billing_account_id: 'ba-1', accounting_period_id: 'p-1',
    status, receipt_number: id, source_reference: id, amount_vnd: 100000,
    received_at: '2026-12-07T08:00:00Z',
  });
  const unmatched = (id, status) => ({
    id, building_id: 'b-1', receipt_number: id, source_reference: id,
    amount_vnd: 120000, reason: 'Thiếu mã', status, version: 1,
  });
  const awaitOldPage = (list, signal) => new Promise(resolve => { pending[list] = { resolve, signal }; });
  const client = {
    listBillingAccounts: async () => ({ items: [{ id: 'ba-1', building_id: 'b-1', account_number: 'BA-W101', status: 'ACTIVE' }] }),
    listAccountingPeriods: async () => ({ items: [] }),
    listBillingFeePolicies: async () => ({ items: [] }),
    listBillingRuns: async () => ({ items: [] }),
    listOverpaymentCredits: async () => ({ items: credits }),
    getPaymentMatchOptions: async () => ({ enabled: false }),
    listBillingPayments: async options => {
      if (options.paymentId) creditPaymentLookups.push(options.paymentId);
      if (options.offset) return awaitOldPage('payments', options.signal);
      if (options.status === 'ALLOCATED') return { items: [payment('FILTERED-PAYMENT', 'ALLOCATED')], total: 1 };
      return { items: [payment('FIRST-PAYMENT', 'RECEIVED')], total: 201, has_more: true };
    },
    listUnmatchedPayments: async options => {
      if (options.offset) return awaitOldPage('unmatched', options.signal);
      if (options.status === 'MATCHED') return { items: [unmatched('FILTERED-UNMATCHED', 'MATCHED')], total: 1 };
      return { items: [unmatched('FIRST-UNMATCHED', 'OPEN')], total: 201, has_more: true };
    },
  };
  const render = () => host.render(() => BillingDesktopView({ client, account: { roles: ['accountant'] } }));
  const initial = await settle(host, render, node => text(node).includes('FIRST-PAYMENT'));
  const receipts = elements(initial, node => node.type === 'strong').map(text);
  assert.ok(credits.every(credit => receipts.includes('Biên lai ' + credit.source_receipt_number)));
  assert.deepEqual(creditPaymentLookups, []);

  const previousPayments = tab(initial, 'Tải thêm khoản thu').props.onClick();
  const previousUnmatched = tab(initial, 'Tải thêm khoản chờ đối soát').props.onClick();
  const filter = label => elements(initial, node => node.type === 'select' && node.props['aria-label'] === label)[0];
  filter('Lọc trạng thái khoản thu').props.onChange({ target: { value: 'ALLOCATED' } });
  filter('Lọc trạng thái đối soát').props.onChange({ target: { value: 'MATCHED' } });
  render();
  host.flush();
  assert.equal(pending.payments.signal.aborted, true);
  assert.equal(pending.unmatched.signal.aborted, true);

  await new Promise(resolve => setTimeout(resolve, 20));
  await settle(host, render, node => text(node).includes('FILTERED-PAYMENT') && text(node).includes('FILTERED-UNMATCHED'));
  pending.payments.resolve({ items: [payment('OLD-PAYMENT', 'RECEIVED')], total: 201, has_more: true });
  pending.unmatched.resolve({ items: [unmatched('OLD-UNMATCHED', 'OPEN')], total: 201, has_more: true });
  await Promise.all([previousPayments, previousUnmatched]);
  const result = render();
  assert.match(text(result), /FILTERED-PAYMENT/);
  assert.match(text(result), /FILTERED-UNMATCHED/);
  assert.doesNotMatch(text(result), /OLD-PAYMENT|OLD-UNMATCHED/);
  assert.equal(tab(result, 'Tải thêm khoản thu'), undefined);
  assert.equal(tab(result, 'Tải thêm khoản chờ đối soát'), undefined);
});

test('Resident waiting-info CTA opens exact request, preserves filter on return, and refreshes list after reply', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { ResidentPortalView } = components(host);
  const prevWindow = globalThis.window;
  const prevDoc = globalThis.document;
  globalThis.window = {
    location: { hash: '' },
    history: { replaceState() {} },
    addEventListener() {},
    removeEventListener() {},
    localStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  };
  globalThis.document = { hidden: true, addEventListener() {}, removeEventListener() {} };
  t.after(() => {
    if (prevWindow === undefined) delete globalThis.window; else globalThis.window = prevWindow;
    if (prevDoc === undefined) delete globalThis.document; else globalThis.document = prevDoc;
  });

  const unitId = '11111111-1111-4111-8111-111111111111';
  const activeReqId = '22222222-2222-4222-8222-222222222221';
  const waitingReqId = '22222222-2222-4222-8222-222222222222';
  let waitingStatus = 'WAITING_INFO';
  let waitingVersion = 3;
  let listCalls = 0;

  const makeItems = () => [
    {
      id: activeReqId, code: 'SR-001', unit_id: unitId, category_id: 'cat-1',
      title: 'Sửa vòi nước', description: 'Vòi rỉ nhẹ', priority: 'MEDIUM', status: 'IN_PROGRESS',
      sla_deadline: '2026-12-10T04:00:00Z', version: 2, created_at: '2026-12-08T01:00:00Z', updated_at: '2026-12-08T02:00:00Z',
    },
    {
      id: waitingReqId, code: 'SR-002', unit_id: unitId, category_id: 'cat-1',
      title: 'Đèn hành lang nhấp nháy', description: 'Đèn tầng 5', priority: 'HIGH', status: waitingStatus,
      sla_deadline: '2026-12-10T05:00:00Z', version: waitingVersion, created_at: '2026-12-08T01:30:00Z', updated_at: '2026-12-08T02:30:00Z',
    },
  ];

  const client = {
    portalGet: async path => {
      if (path === '/profile') {
        return {
          person: { id: 'p-1', full_name: 'Cư dân A' },
          selected_unit_id: unitId,
          units: [{ id: unitId, unit_number: 'A-101', building_id: 'b-1', building_name: 'Tòa A', area_m2: 65, permissions: ['profile', 'requests'] }],
          relationships: [{ relationship_type: 'owner' }],
          relationship_history: [],
        };
      }
      if (path === '/payment-reminders') return { items: [] };
      return { items: [] };
    },
    getResidentServiceRequestOptions: async () => ({
      buildings: [{ id: 'b-1', code: 'A', name: 'Tòa A' }],
      categories: [{ id: 'cat-1', code: 'TECH', name: 'Kỹ thuật', building_id: 'b-1' }],
      units: [{ id: unitId, unit_number: 'A-101', building_id: 'b-1' }],
    }),
    listResidentServiceRequests: async () => {
      listCalls += 1;
      const items = makeItems();
      return { items, total: items.length, page: 1, page_size: 50 };
    },
    listResidentNotifications: async () => ({ items: [], unread_count: 0, total: 0 }),
    getResidentServiceRequest: async id => makeItems().find(item => item.id === id),
    getResidentServiceRequestTimeline: async () => ({ items: [] }),
    listResidentServiceRequestEvidence: async () => ({ items: [] }),
  };

  const account = {
    accountId: 'acc-res-1',
    workspaceKey: 'site-1:acc-res-1',
    name: 'Cư dân A',
    site: 'GreenCity A',
    activeSiteId: 'site-1',
    allowedSites: [{ id: 'site-1', code: 'GC', name: 'GreenCity A' }],
    roles: ['resident'],
  };

  const render = () => host.render(() => ResidentPortalView({ account, client }));
  const homeTree = await settle(host, render, node => {
    const strip = elements(node, e => e.type?.name === 'ResidentHomeActionStrip')[0];
    return Boolean(strip && strip.props.requestState.items.length === 2);
  });
  const stripEl = elements(homeTree, e => e.type?.name === 'ResidentHomeActionStrip')[0];
  const stripRendered = host.render(() => stripEl.type(stripEl.props), 'strip');
  assert.ok(text(stripRendered).includes('1 phản ánh chờ bạn bổ sung'));
  assert.ok(text(stripRendered).includes('SR-002'));
  const openWaitingButton = elements(stripRendered, e => e.type === 'button' && text(e) === 'Mở để bổ sung')[0];
  assert.ok(openWaitingButton);

  openWaitingButton.props.onClick();
  const requestsTree = await settle(host, render, node => {
    const panel = elements(node, e => e.type?.name === 'ResidentRequestsPanel')[0];
    return Boolean(panel && panel.props.selectedRequestId === waitingReqId && panel.props.detail.item?.id === waitingReqId);
  });
  const panelEl = elements(requestsTree, e => e.type?.name === 'ResidentRequestsPanel')[0];
  assert.equal(panelEl.props.selectedRequestId, waitingReqId);
  assert.deepEqual(panelEl.props.requestFilter, { status: 'WAITING_INFO', query: '' });
  assert.equal(panelEl.props.backOriginLabel, 'Quay lại tổng quan');

  const panelRendered = host.render(() => panelEl.type(panelEl.props), 'requests-panel');
  const renderedRows = elements(panelRendered, e => e.type === 'button' && e.props.className?.includes('resident-request-row'));
  assert.equal(renderedRows.length, 1);
  assert.ok(text(renderedRows[0]).includes('SR-002'));

  panelEl.props.onBackToOrigin();
  await settle(host, render, node => Boolean(elements(node, e => e.type?.name === 'ResidentHomeActionStrip')[0]));
  const navRequestsBtn = elements(render(), e => e.type === 'button' && e.props['data-section'] === 'requests')[0];
  navRequestsBtn.props.onClick();
  const returnedTree = await settle(host, render, node => Boolean(elements(node, e => e.type?.name === 'ResidentRequestsPanel')[0]));
  const returnedPanel = elements(returnedTree, e => e.type?.name === 'ResidentRequestsPanel')[0];
  assert.deepEqual(returnedPanel.props.requestFilter, { status: 'WAITING_INFO', query: '' });

  const callsBeforeReply = listCalls;
  waitingStatus = 'TRIAGED';
  waitingVersion = 4;
  returnedPanel.props.onRetry();
  const refreshedTree = await settle(host, render, node => {
    const panel = elements(node, e => e.type?.name === 'ResidentRequestsPanel')[0];
    return listCalls > callsBeforeReply && panel?.props.detail.item?.status === 'TRIAGED'
      && panel?.props.requestState.items.find(item => item.id === waitingReqId)?.status === 'TRIAGED';
  });
  const refreshedPanelEl = elements(refreshedTree, e => e.type?.name === 'ResidentRequestsPanel')[0];
  const refreshedPanelRendered = host.render(() => refreshedPanelEl.type(refreshedPanelEl.props), 'requests-panel-after');
  assert.ok(text(refreshedPanelRendered).includes('Không còn phản ánh chờ bổ sung'));
  assert.ok(text(refreshedPanelRendered).includes('Chờ bổ sung (0)'));
});

test('Accountant reconciliation shortcut opens exact payment intent, preserves filters on return, and refreshes after reconcile', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const { FinanceWorkspace, PaymentsPanel, StaffOverview } = components(host);

  const intentId = '33333333-3333-4333-8333-333333333331';
  const otherIntentId = '33333333-3333-4333-8333-333333333332';
  const unitA = '44444444-4444-4444-8444-444444444441';
  const unitB = '44444444-4444-4444-8444-444444444442';
  const buildingA = '55555555-5555-4555-8555-555555555551';
  const buildingB = '55555555-5555-4555-8555-555555555552';
  const periodA = '66666666-6666-4666-8666-666666666661';
  const periodB = '66666666-6666-4666-8666-666666666662';

  let intentState = {
    id: intentId,
    unit_id: unitA,
    building_id: buildingA,
    invoice_id: 'inv-a1',
    invoice_ids: ['inv-a1'],
    provider: 'VIETQR',
    reference: 'VQR-RECON-01',
    provider_transaction: 'BANK-TX-8899',
    amount_vnd: 450000,
    provider_amount_vnd: 450000,
    provider_received_at: '2026-12-08T03:00:00Z',
    status: 'RECONCILIATION',
    version: 2,
    payment_id: null,
    created_at: '2026-12-08T02:00:00Z',
  };
  const otherIntent = {
    id: otherIntentId,
    unit_id: unitB,
    building_id: buildingB,
    invoice_id: 'inv-b1',
    invoice_ids: ['inv-b1'],
    provider: 'VNPAY',
    reference: 'VNP-PAID-02',
    amount_vnd: 300000,
    status: 'PAID',
    version: 3,
    payment_id: 'pay-02',
    provider_received_at: '2026-12-07T02:00:00Z',
    created_at: '2026-12-07T01:00:00Z',
  };

  let intentsFetches = 0;
  let detailFetches = 0;
  let mutationsNotified = 0;
  const commands = [];
  const navigations = [];

  const client = {
    portalGet: async (path, params = {}) => {
      if (path === '/options') {
        return {
          buildings: [{ id: buildingA, code: 'A', name: 'Tòa A' }, { id: buildingB, code: 'B', name: 'Tòa B' }],
          units: [{ id: unitA, building_id: buildingA, unit_number: 'A-101' }, { id: unitB, building_id: buildingB, unit_number: 'B-202' }],
        };
      }
      if (path === `/payment-intents/${intentId}`) {
        detailFetches += 1;
        return { ...intentState };
      }
      if (path === '/payment-intents') {
        intentsFetches += 1;
        const all = [intentState, otherIntent];
        return {
          configured: true,
          vietqr_configured: true,
          items: params.unit_id ? all.filter(row => row.unit_id === params.unit_id) : all,
        };
      }
      if (path === '/invoices') {
        if (params.unit_id === unitA) return { items: [{ id: 'inv-a1', invoice_number: 'HD-A101-12', status: 'ISSUED', outstanding_vnd: 450000, items: [] }] };
        if (params.unit_id === unitB) return { items: [{ id: 'inv-b1', invoice_number: 'HD-B202-12', status: 'PAID', outstanding_vnd: 0, items: [] }] };
        return { items: [] };
      }
      return { items: [] };
    },
    portalCommand: async (path, body) => {
      commands.push({ path, body });
      if (path === `/payment-intents/${intentId}/reconcile`) {
        intentState = { ...intentState, status: 'PAID', version: intentState.version + 1, payment_id: 'BL-RECON-01' };
        return { ...intentState };
      }
      return {};
    },
    listAccountingPeriods: async () => ({
      items: [
        { id: periodA, building_id: buildingA, period_start: '2026-12-01', period_end: '2026-12-31', status: 'OPEN' },
        { id: periodB, building_id: buildingB, period_start: '2026-11-01', period_end: '2026-11-30', status: 'OPEN' },
      ],
    }),
    getStaffOverview: async () => ({
      as_of: '2026-12-08T04:00:00Z',
      buildings: [{ id: buildingA, code: 'A', name: 'Tòa A' }, { id: buildingB, code: 'B', name: 'Tòa B' }],
      queues: { payment_reconciliation: 1, payment_match: 0, billing_followup: 0, finance_followup: 0, commercial_fitout_deposit: 0, portal_deposits: 0 },
      priority_items: [{
        id: intentId, target_id: intentId, queue_key: 'payment_reconciliation', building: 'Tòa A', building_id: buildingA,
        title: 'Thanh toán VIETQR', reference: 'VQR-RECON-01', status: 'RECONCILIATION', urgency: 'high',
        reason: 'Giao dịch thanh toán lệch đối soát', since: '2026-12-08T02:00:00Z',
      }],
      productivity: [],
      previous_productivity: [],
    }),
  };

  let overviewViewState = {
    period: 7,
    openQueueByScope: {},
    onlyPendingByScope: {},
    buildingByScope: {},
    pagingByScope: {},
  };
  const overviewAccount = {
    accountId: 'acc-1',
    workspaceKey: 'site-1:acc-1',
    name: 'Kế toán A',
    site: 'GreenCity A',
    activeSiteId: 'site-1',
    roles: ['accountant'],
    menu: ['overview', 'finance', 'commercial', 'residents', 'workforce', 'notifications'],
  };
  const renderOverview = () => host.render(() => StaffOverview({
    account: overviewAccount,
    client,
    selectedRole: 'accountant',
    onRoleChange() {},
    onNavigate: (tabName, section) => navigations.push([tabName, section]),
    onFilterTasks() {},
    onOpenRequest() {},
    requestRevision: 0,
    viewState: overviewViewState,
    onViewStateChange: updater => { overviewViewState = updater(overviewViewState); },
  }), 'overview');

  const overviewTree = await settle(host, renderOverview, node => text(node).includes('VQR-RECON-01'));
  const buildingSelect = elements(overviewTree, e => e.type === 'select' && e.props['aria-label'] === 'Phạm vi tòa nhà')[0];
  buildingSelect.props.onChange({ target: { value: buildingA } });
  const scopedOverviewTree = await settle(host, renderOverview, node => text(node).includes('Đang có việc'));
  const onlyPendingBtn = elements(scopedOverviewTree, e => e.type === 'button' && text(e).includes('Đang có việc'))[0];
  onlyPendingBtn.props.onClick();
  const cardAction = elements(renderOverview(), e => e.type === 'button' && text(e) === 'Đối soát giao dịch')[0];
  cardAction.props.onClick();
  assert.deepEqual(navigations.at(-1), ['finance', `sources:${intentId}`]);
  assert.equal(overviewViewState.buildingByScope['site-1:accountant'], buildingA);
  assert.equal(overviewViewState.onlyPendingByScope['site-1:accountant'], true);

  let savedSourcesFilters = { unitId: unitB, status: 'RECONCILIATION', query: 'VQR' };
  const financeAccount = { roles: ['accountant'] };
  const renderFinanceFocused = () => host.render(() => FinanceWorkspace({
    account: financeAccount,
    client,
    initialSection: `sources:${intentId}`,
    onNavigate: (tabName, section) => navigations.push([tabName, section]),
    sourcesFilters: savedSourcesFilters,
    onSourcesFiltersChange: updater => { savedSourcesFilters = typeof updater === 'function' ? updater(savedSourcesFilters) : updater; },
    onBackToOverview: () => navigations.push(['overview', '']),
    onDataMutated: () => { mutationsNotified += 1; },
  }), 'finance-focused');

  const financeTree = await settle(host, renderFinanceFocused, node => Boolean(elements(node, e => e.type?.name === 'PaymentsPanel')[0]));
  const paymentsEl = elements(financeTree, e => e.type?.name === 'PaymentsPanel')[0];
  assert.equal(paymentsEl.props.focusedIntentId, intentId);
  assert.equal(paymentsEl.props.unitId, undefined);

  const renderPayments = () => host.render(() => PaymentsPanel(paymentsEl.props), 'payments-focused');
  const focusedTree = await settle(host, renderPayments, node => text(node).includes('Giao dịch đối soát · VQR-RECON-01') && text(node).includes('HD-A101-12'));
  assert.ok(detailFetches >= 1);
  assert.ok(text(focusedTree).includes('A-101 · Tòa A'));
  assert.ok(text(focusedTree).includes('BANK-TX-8899'));

  const periodSelectorEl = elements(focusedTree, e => e.type?.name === 'PeriodSelector')[0];
  assert.equal(periodSelectorEl.props.buildingId, buildingA);
  const periodRendered = await settle(host, () => host.render(() => periodSelectorEl.type(periodSelectorEl.props), 'period-selector'), node => text(node).includes('2026-12-01'));
  assert.ok(!text(periodRendered).includes('2026-11-01'));
  periodSelectorEl.props.onChange(periodA);
  const readyTree = renderPayments();
  host.flush();

  const intentsBeforeReconcile = intentsFetches;
  const reconcileActionEl = elements(readyTree, e => e.type?.name === 'Action' && e.props.action === 'RECONCILE')[0];
  assert.equal(reconcileActionEl.props.data.period_id, periodA);
  await reconcileActionEl.props.command.run(reconcileActionEl.props.path, {
    action: 'RECONCILE',
    expected_version: intentState.version,
    reason: 'Đối chiếu sao kê VietQR',
    data: { period_id: periodA },
  });

  assert.equal(commands.length, 1);
  assert.equal(commands[0].path, `/payment-intents/${intentId}/reconcile`);
  assert.equal(mutationsNotified, 1);
  const afterReconcileTree = await settle(host, renderPayments, node => text(node).includes('BL-RECON-01') && intentsFetches > intentsBeforeReconcile);
  assert.ok(text(afterReconcileTree).includes('Giao dịch đã được đối soát và ghi nhận khoản thu.'));

  const backToListBtn = elements(afterReconcileTree, e => e.type === 'button' && text(e) === 'Quay lại danh sách giao dịch')[0];
  backToListBtn.props.onClick();
  assert.deepEqual(navigations.at(-1), ['finance', 'sources']);
  assert.deepEqual(savedSourcesFilters, { unitId: unitB, status: 'RECONCILIATION', query: 'VQR' });

  const backToOverviewBtn = elements(afterReconcileTree, e => e.type === 'button' && text(e) === 'Quay lại Tổng quan')[0];
  backToOverviewBtn.props.onClick();
  assert.deepEqual(navigations.at(-1), ['overview', '']);
});

test('Task-oriented request header, separated Khẩn/Quá hạn badges, and focus scroll delta guard', async t => {
  const host = hookHost();
  t.after(() => host.unmount());
  const {
    StaffOverview,
    classifyPriorityBadges,
    WorkOrderWorkspace,
    resolveStaffRequestHandler,
    resolveStaffNextAction,
    resolveResidentRequestHandler,
    resolveResidentNextAction,
  } = components(host);

  const asOf = '2026-12-08T10:00:00Z';
  const overdueOnly = classifyPriorityBadges({
    priority: 'MEDIUM', due_at: '2026-12-08T08:00:00Z', urgency: 'critical', reason: 'Đã quá hạn xử lý cam kết',
  }, asOf);
  assert.deepEqual(overdueOnly.badges.map(b => b.label), ['Quá hạn']);

  const urgentOnly = classifyPriorityBadges({
    priority: 'URGENT', due_at: '2026-12-09T08:00:00Z', urgency: 'critical', reason: 'Mức độ khẩn cấp cần xử lý ngay',
  }, asOf);
  assert.deepEqual(urgentOnly.badges.map(b => b.label), ['Khẩn']);

  const bothFlags = classifyPriorityBadges({
    priority: 'CRITICAL', due_at: '2026-12-08T09:00:00Z', urgency: 'critical', reason: 'Đã quá hạn xử lý cam kết',
  }, asOf);
  assert.deepEqual(bothFlags.badges.map(b => b.label), ['Quá hạn', 'Khẩn']);

  const reworkOnly = classifyPriorityBadges({
    priority: 'MEDIUM', due_at: '2026-12-09T09:00:00Z', urgency: 'critical', reason: 'Cần làm lại vệ sinh',
  }, asOf);
  assert.deepEqual(reworkOnly.badges.map(b => b.label), ['Cần xử lý ngay']);

  const overviewClient = {
    getStaffOverview: async () => ({
      as_of: asOf,
      buildings: [],
      queues: { request_attention: 3, cleaning_rework: 1, request_recheck: 0, portal_dossiers: 0, parcels_pending: 0 },
      priority_items: [
        { id: 'p1', target_id: 'r1', queue_key: 'request_attention', title: 'Rò rỉ ống nước', reference: 'PA-01', building: 'Tòa A', status: 'IN_PROGRESS', urgency: 'critical', priority: 'MEDIUM', due_at: '2026-12-08T07:00:00Z', since: '2026-12-07T07:00:00Z', reason: 'Đã quá hạn xử lý cam kết' },
        { id: 'p2', target_id: 'r2', queue_key: 'request_attention', title: 'Chập điện hành lang', reference: 'PA-02', building: 'Tòa A', status: 'NEW', urgency: 'critical', priority: 'URGENT', due_at: '2026-12-09T07:00:00Z', since: '2026-12-08T07:00:00Z', reason: 'Mức độ khẩn cấp cần xử lý ngay' },
        { id: 'p3', target_id: 'r3', queue_key: 'request_attention', title: 'Thang máy dừng tầng 5', reference: 'PA-03', building: 'Tòa A', status: 'IN_PROGRESS', urgency: 'critical', priority: 'CRITICAL', due_at: '2026-12-08T08:00:00Z', since: '2026-12-07T08:00:00Z', reason: 'Đã quá hạn xử lý cam kết' },
      ],
      productivity: [],
      previous_productivity: [],
    }),
  };
  const overviewAccount = {
    accountId: 'cskh-1', workspaceKey: 'site-1:cskh-1', name: 'CSKH A', site: 'GreenCity',
    activeSiteId: 'site-1', roles: ['cskh'], menu: ['overview', 'tasks', 'portal', 'parcels', 'notifications'],
  };
  const renderOverview = () => host.render(() => StaffOverview({
    account: overviewAccount, client: overviewClient, selectedRole: 'cskh',
    onRoleChange() {}, onNavigate() {}, onFilterTasks() {}, onOpenRequest() {}, requestRevision: 0,
  }), 'overview-badges');
  const overviewTree = await settle(host, renderOverview, node => text(node).includes('PA-01'));
  const overviewText = text(overviewTree);
  assert.ok(!overviewText.includes('Quá hạn / Khẩn'));
  assert.ok(!overviewText.includes('quá hạn / khẩn'));
  assert.ok(overviewText.includes('Ít nhất 2 hồ sơ quá hạn'));
  assert.ok(overviewText.includes('Ít nhất 2 hồ sơ khẩn'));

  assert.equal(resolveStaffRequestHandler({
    request: { status: 'WAITING_INFO' }, workOrders: [], workflowModel: null,
  }), 'Cư dân (chờ bổ sung thông tin)');
  assert.equal(resolveStaffRequestHandler({
    request: { status: 'IN_PROGRESS', routing_department: 'TECHNICAL' },
    workOrders: [{ status: 'IN_PROGRESS', assigned_to_name: 'Nguyễn Kỹ Thuật' }],
    workflowModel: { primaryOrder: { status: 'IN_PROGRESS', assigned_to_name: 'Nguyễn Kỹ Thuật' } },
  }), 'Kỹ thuật viên · Nguyễn Kỹ Thuật');
  assert.equal(resolveStaffNextAction({
    request: { status: 'NEW' }, workOrders: [], workflowModel: null,
    account: { accountId: 'cskh-1' }, roles: new Set(['cskh']),
    canTriage: true, canLead: false, showOrder: false, recheckDraft: false,
    pendingRecheck: false, isNonTechnical: false, activeRoutingDept: null, canExecuteRoutedDept: false,
  })?.label, 'Tiếp nhận và phân loại');

  const requestWithDeadline = {
    id: 'req-1', code: 'PA-TOP-01', title: 'Rò rỉ nước bếp', description: 'Nước rò dưới bồn rửa.',
    status: 'NEW', priority: 'URGENT', version: 1, created_at: '2026-12-08T01:00:00Z',
    sla_deadline: '2026-12-08T05:00:00Z', sla_paused: false, attention_signals: [],
  };
  const wsClient = {
    getServiceRequest: async () => requestWithDeadline,
    listServiceRequestWorkOrders: async () => [],
    listServiceRequestAssignees: async () => [{ id: 'cskh-1', full_name: 'CSKH A', role: 'cskh' }],
  };
  const renderWs = () => host.render(() => WorkOrderWorkspace({
    account: overviewAccount, client: wsClient, selectedTask: { recordId: 'req-1', id: 'PA-TOP-01', priority: 'URGENT' },
  }), 'ws-top');
  const wsTree = await settle(host, renderWs, node => Boolean(elements(node, e => e.type?.name === 'TranslatedRecord')[0]));
  const translatedWithDeadline = elements(wsTree, e => e.type?.name === 'TranslatedRecord')[0];
  const summaryTree = translatedWithDeadline.props.children({
    values: translatedWithDeadline.props.original, controls: null, isShowingTranslation: false,
  });
  const summaryNode = elements(summaryTree, e => e.props?.['aria-label'] === 'Tóm tắt xử lý phản ánh')[0];
  assert.ok(summaryNode);
  const summaryText = text(summaryNode);
  assert.ok(summaryText.includes('Trạng thái'));
  assert.ok(summaryText.includes('Bên đang xử lý'));
  assert.ok(summaryText.includes('Chăm sóc khách hàng (chờ phân loại)'));
  assert.ok(summaryText.includes('Thời hạn'));
  assert.ok(summaryText.includes('Tiếp nhận và phân loại'));

  const wsNoDeadlineClient = {
    getServiceRequest: async () => ({ ...requestWithDeadline, id: 'req-2', code: 'PA-TOP-02', sla_deadline: null }),
    listServiceRequestWorkOrders: async () => [],
    listServiceRequestAssignees: async () => [{ id: 'cskh-1', full_name: 'CSKH A', role: 'cskh' }],
  };
  const renderWsNoDeadline = () => host.render(() => WorkOrderWorkspace({
    account: overviewAccount, client: wsNoDeadlineClient, selectedTask: { recordId: 'req-2', id: 'PA-TOP-02', priority: 'MEDIUM' },
  }), 'ws-no-deadline');
  const wsNoDeadlineTree = await settle(host, renderWsNoDeadline, node => Boolean(elements(node, e => e.type?.name === 'TranslatedRecord')[0]));
  const translatedNoDeadline = elements(wsNoDeadlineTree, e => e.type?.name === 'TranslatedRecord')[0];
  const noDeadlineTree = translatedNoDeadline.props.children({
    values: translatedNoDeadline.props.original, controls: null, isShowingTranslation: false,
  });
  const noDeadlineSummary = elements(noDeadlineTree, e => e.props?.['aria-label'] === 'Tóm tắt xử lý phản ánh')[0];
  assert.ok(!text(noDeadlineSummary).includes('Thời hạn'));

  assert.equal(resolveResidentRequestHandler({ status: 'WAITING_INFO' }), 'Bạn cần bổ sung thông tin');
  assert.equal(resolveResidentRequestHandler({ status: 'IN_PROGRESS', technical_stage: 'PROCESSING' }), 'Bộ phận Kỹ thuật');
  assert.equal(resolveResidentNextAction({ status: 'WAITING_INFO' })?.label, 'Bổ sung thông tin ngay');
  assert.equal(resolveResidentNextAction({ status: 'IN_PROGRESS' })?.label, 'Làm mới tiến độ');

  assert.equal(computeFocusScrollDelta({
    targetRect: { left: 260, right: 350, top: 730, bottom: 774, width: 90, height: 44 },
    overlayRect: { left: 300, right: 352, top: 742, bottom: 790, width: 52, height: 48 },
    viewportHeight: 800,
    margin: 16,
  }), 48);
  assert.equal(computeFocusScrollDelta({
    targetRect: { left: 10, right: 200, top: 120, bottom: 164, width: 190, height: 44 },
    overlayRect: { left: 300, right: 352, top: 742, bottom: 790, width: 52, height: 48 },
    viewportHeight: 800,
    margin: 16,
  }), 0);
  assert.equal(computeFocusScrollDelta({
    targetRect: { left: 10, right: 200, top: 20, bottom: 60, width: 190, height: 40 },
    overlayRect: { left: 0, right: 360, top: 0, bottom: 56, width: 360, height: 56 },
    viewportHeight: 800,
    margin: 16,
  }), -52);
});

test('priority 3 contextual finance hints and role quickstart guides cover all operations and staff roles', () => {
  const host = hookHost();
  const { FINANCE_KINDS, FINANCE_KIND_HINTS } = components(host);
  for (const kind of Object.keys(FINANCE_KINDS)) {
    assert.ok(typeof FINANCE_KIND_HINTS[kind] === 'string' && FINANCE_KIND_HINTS[kind].trim().length >= 20,
      `Missing contextual hint for finance kind ${kind}`);
    assert.doesNotMatch(FINANCE_KIND_HINTS[kind], /\b(?:payment|Billing Account|OPEN|CLOSING|unmatched)\b/i);
  }
  assert.ok(staffPriorityLegend.length >= 3);
  for (const roleKey of Object.keys(staffOverviews)) {
    const guide = staffQuickstartGuides[roleKey];
    assert.ok(Array.isArray(guide) && guide.length >= 3, `Missing quickstart guide for role ${roleKey}`);
    for (const [term, detail] of guide) {
      assert.ok(term.trim().length > 0 && detail.trim().length >= 20);
    }
  }
});

test('repair appointment formatting, next-action routing, and apiClient methods enforce contract', async () => {
  const host = hookHost();
  const { formatAppointmentWindow, resolveResidentNextAction, resolveStaffNextAction } = components(host);
  assert.equal(
    formatAppointmentWindow('2026-12-10T02:00:00Z', '2026-12-10T03:00:00Z'),
    '09:00–10:00 · 10/12/2026',
  );
  assert.deepEqual(
    resolveResidentNextAction({
      status: 'IN_PROGRESS',
      repair_appointment: { status: 'PROPOSED' },
    }),
    { target: 'appointment', label: 'Xác nhận lịch hẹn sửa chữa' },
  );
  assert.deepEqual(
    resolveStaffNextAction({
      request: { status: 'IN_PROGRESS', repair_appointment: { status: 'RESCHEDULE_REQUESTED' } },
      account: { accountId: 'staff-1' },
      roles: new Set(['cskh']),
      canTriage: true,
      canLead: false,
      canManageAppointment: true,
    }),
    { target: 'appointment', label: 'Xem đề nghị đổi giờ hẹn' },
  );

  const calls = [];
  const sampleAppointment = {
    id: 'appt-1',
    service_request_id: 'sr-1',
    unit_id: 'u-1',
    building_id: 'b-1',
    assigned_staff_id: 'tech-1',
    proposed_by_id: 'cskh-1',
    starts_at: '2026-12-10T02:00:00Z',
    ends_at: '2026-12-10T03:00:00Z',
    status: 'PROPOSED',
    version: 1,
  };
  const api = createApiClient({
    baseUrl: 'http://example.invalid/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', headers: init.headers, body: init.body ? JSON.parse(init.body) : null });
      const payload = url.includes('appointment-availability')
        ? {
            day: '2026-12-10',
            staff_id: 'tech-1',
            staff_name: 'Kỹ thuật 1',
            has_roster_shifts: false,
            shifts: [],
            busy_slots: [],
            suggested_slots: [{ starts_at: '2026-12-10T02:00:00Z', ends_at: '2026-12-10T03:00:00Z' }],
            candidates: [{ id: 'tech-1', full_name: 'Kỹ thuật 1', role: 'technician', is_primary_assignee: true }],
          }
        : sampleAppointment;
      return new Response(JSON.stringify(payload), { status: 200, headers: { 'Content-Type': 'application/json' } });
    },
  });
  const avail = await api.getServiceRequestAppointmentAvailability('sr-1', { day: '2026-12-10', staffId: 'tech-1' });
  assert.equal(avail.staff_id, 'tech-1');
  await api.proposeServiceRequestAppointment('sr-1', {
    assigned_staff_id: 'tech-1',
    starts_at: '2026-12-10T09:00:00+07:00',
    ends_at: '2026-12-10T10:00:00+07:00',
  }, { idempotencyKey: 'appt-key-1234' });
  await api.confirmResidentServiceRequestAppointment('sr-1', { expected_version: 1 }, { idempotencyKey: 'appt-confirm-1234' });
  await api.rescheduleResidentServiceRequestAppointment('sr-1', {
    expected_version: 1,
    preferred_starts_at: '2026-12-10T14:00:00+07:00',
    preferred_ends_at: '2026-12-10T15:00:00+07:00',
    reason: 'Đổi sang buổi chiều',
  }, { idempotencyKey: 'appt-resch-1234' });
  await api.cancelServiceRequestAppointment('sr-1', { expected_version: 2, reason: 'Hủy hẹn' }, { idempotencyKey: 'appt-cancel-1234' });
  assert.equal(calls.length, 5);
  assert.equal(calls[1].headers['Idempotency-Key'], 'appt-key-1234');
  assert.equal(calls[2].headers['Idempotency-Key'], 'appt-confirm-1234');
  assert.equal(calls[3].headers['Idempotency-Key'], 'appt-resch-1234');
  assert.equal(calls[4].headers['Idempotency-Key'], 'appt-cancel-1234');
});

test('supportChat client forwards incremental after, filter params, idempotencyKey, and makeSupportUuid generates RFC4122 UUIDs', async () => {
  const host = hookHost();
  const mod = components(host);
  const generated = mod.makeSupportUuid();
  assert.match(generated, /^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i);
  assert.equal(typeof mod.StaffSupportHost, 'function');
  assert.equal(typeof mod.SupportGlobalCallBar, 'function');

  const calls = [];
  const api = createApiClient({
    baseUrl: 'http://example.invalid/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', headers: init.headers });
      return new Response(JSON.stringify({ chats: [], items: [] }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  await api.supportChat('/staff/inbox', { params: { status: 'open', scope: 'supervision', q: 'B1' } });
  await api.supportChat('/resident/conversations/abc-123/messages', { after: 7 });
  await api.supportChat('/staff/claim', { body: {}, idempotencyKey: 'claim-idem-001' });

  assert.equal(calls.length, 3);
  assert.match(calls[0].url, /\/support-chat\/staff\/inbox\?status=open&scope=supervision&q=B1$/);
  assert.match(calls[1].url, /\/support-chat\/resident\/conversations\/abc-123\/messages\?after=7$/);
  assert.equal(calls[2].method, 'POST');
  assert.equal(calls[2].headers['Idempotency-Key'], 'claim-idem-001');
});

test('withTimeoutSignal aborts on timeout, propagates parent abort without timeout flag, and StaffSupportHost avoids duplicate inbox polling', async () => {
  const host = hookHost();
  const mod = components(host);

  const timed = mod.withTimeoutSignal(undefined, 25);
  assert.equal(timed.signal.aborted, false);
  await new Promise(resolve => setTimeout(resolve, 45));
  assert.equal(timed.signal.aborted, true);
  assert.equal(timed.didTimeout(), true);
  timed.cleanup();

  const parent = new AbortController();
  const linked = mod.withTimeoutSignal(parent.signal, 5000);
  parent.abort();
  assert.equal(linked.signal.aborted, true);
  assert.equal(linked.didTimeout(), false);
  linked.cleanup();

  const inboxCalls = [];
  const api = createApiClient({
    baseUrl: 'http://example.invalid/api/v1',
    fetchImpl: async (url) => {
      inboxCalls.push(url);
      return new Response(JSON.stringify({
        on_duty: true,
        can_handle_chats: true,
        is_supervisor: false,
        voice_enabled: true,
        waiting: 0,
        unread_total: 0,
        active_assigned_count: 0,
        chats: [],
      }), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  try {
    const tree = host.render(() => mod.StaffSupportHost({ client: api, isActiveTab: true }), 'parent');
    const childView = elements(tree, el => typeof el.type === 'function')[0];
    assert.ok(childView);
    host.render(() => childView.type(childView.props), 'child');
    host.flush();
    await new Promise(resolve => setImmediate(resolve));
    const inboxFetchCount = inboxCalls.filter(url => url.includes('/support-chat/staff/inbox')).length;
    assert.equal(inboxFetchCount, 1);
  } finally {
    host.unmount();
  }
});

test('voice signaling waits for a late TURN candidate after STUN and keeps a bounded fallback', async t => {
  t.mock.timers.enable({ apis: ['setTimeout'] });
  const { collectDescription } = components(hookHost());
  for (const relayArrives of [true, false]) {
    const peer = Object.assign(new EventTarget(), {
      iceGatheringState: 'gathering',
      createOffer: async () => ({ type: 'offer', sdp: 'v=0\r\n' }),
      async setLocalDescription(description) { this.localDescription = description; },
    });
    const sendCandidate = type => {
      const candidate = 'candidate:1 1 UDP 1 192.0.2.1 3478 typ ' + type;
      peer.localDescription.sdp += 'a=' + candidate + '\r\n';
      peer.dispatchEvent(Object.assign(new Event('icecandidate'), { candidate: { type, candidate } }));
    };
    let finished = false;
    const result = collectDescription(peer, 'offer', new AbortController().signal, [
      { urls: 'stun:voice.example.invalid' }, { urls: ['turn:voice.example.invalid'] },
    ]).then(sdp => { finished = true; return sdp; });
    await new Promise(resolve => setImmediate(resolve));
    sendCandidate('srflx');
    t.mock.timers.tick(2500);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(finished, false);
    if (relayArrives) sendCandidate('relay');
    t.mock.timers.tick(relayArrives ? 900 : 4000);
    const sdp = await result;
    assert.equal(sdp.includes('typ relay'), relayArrives);
    assert.ok(sdp.includes('typ srflx'));
  }
});

test('VOICE_CAPTURE_CONSTRAINTS, SPEAKER_BOOST_STEPS, and enhanceOpusFmtp configure clear fullband mono speech with FEC', () => {
  const host = hookHost();
  const mod = components(host);

  assert.deepEqual(mod.SPEAKER_BOOST_STEPS, [1, 1.5, 2]);
  assert.deepEqual(mod.VOICE_CAPTURE_CONSTRAINTS, {
    audio: {
      echoCancellation: { ideal: true },
      noiseSuppression: { ideal: true },
      autoGainControl: { ideal: true },
      channelCount: { ideal: 1 },
      sampleRate: { ideal: 48000 },
      sampleSize: { ideal: 16 },
    },
    video: false,
  });

  const rawSdp = [
    'v=0',
    'm=audio 9 UDP/TLS/RTP/SAVPF 111 0',
    'a=rtpmap:111 opus/48000/2',
    'a=fmtp:111 minptime=10;useinbandfec=0;stereo=1',
    'a=fingerprint:sha-256 AA:BB',
    '',
  ].join('\r\n');
  const tunedSdp = mod.enhanceOpusFmtp(rawSdp);
  assert.ok(tunedSdp.includes('\r\n'));
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*minptime=10/);
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*useinbandfec=1/);
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*usedtx=0/);
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*stereo=0/);
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*sprop-stereo=0/);
  assert.match(tunedSdp, /a=fmtp:111 [^\r\n]*maxaveragebitrate=48000/);

  const noFmtpSdp = [
    'v=0',
    'm=audio 9 UDP/TLS/RTP/SAVPF 109',
    'a=rtpmap:109 opus/48000/2',
    'a=fingerprint:sha-256 CC:DD',
  ].join('\r\n');
  const insertedSdp = mod.enhanceOpusFmtp(noFmtpSdp);
  assert.match(
    insertedSdp,
    /a=rtpmap:109 opus\/48000\/2\r\na=fmtp:109 useinbandfec=1;usedtx=0;stereo=0;sprop-stereo=0;maxaveragebitrate=48000/,
  );
});

test('uploadSupportChatImage and downloadSupportChatAttachment enforce scoped endpoints, headers, and binary blob retrieval', async () => {
  const calls = [];
  const api = createApiClient({
    baseUrl: 'http://example.invalid/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', headers: init.headers });
      if (url.endsWith('/attachment')) {
        return new Response(new Uint8Array([137, 80, 78, 71]), {
          status: 200,
          headers: {
            'Content-Type': 'image/png',
            'Content-Disposition': "attachment; filename*=UTF-8''ro-nuoc.png",
          },
        });
      }
      return new Response(JSON.stringify({ chat_id: 'chat-123', sequence: 3 }), {
        status: 201,
        headers: { 'Content-Type': 'application/json' },
      });
    },
  });

  const sampleFile = new Blob([new Uint8Array([1, 2, 3, 4])], { type: 'image/png' });
  Object.defineProperty(sampleFile, 'name', { value: 'ro nuoc.png' });

  const residentUpload = await api.uploadSupportChatImage('resident', {
    unitId: 'unit-1',
    chatId: 'chat-123',
    clientMessageId: 'msg-001',
    caption: 'Ống nước dưới bồn rửa rò rỉ',
    file: sampleFile,
  }, { idempotencyKey: 'support-img-idem-1' });
  assert.deepEqual(residentUpload, { chat_id: 'chat-123', sequence: 3 });

  const staffUpload = await api.uploadSupportChatImage('staff', {
    chatId: 'chat-123',
    clientMessageId: 'msg-002',
    file: sampleFile,
  }, { idempotencyKey: 'support-img-idem-2' });
  assert.deepEqual(staffUpload, { chat_id: 'chat-123', sequence: 3 });

  const downloaded = await api.downloadSupportChatAttachment('staff', 'chat-123', 3);
  assert.equal(downloaded.filename, 'ro-nuoc.png');
  assert.equal(downloaded.contentType, 'image/png');
  assert.equal(downloaded.blob.size, 4);

  assert.equal(calls.length, 3);
  assert.match(calls[0].url, /\/support-chat\/resident\/attachments\?client_message_id=msg-001&unit_id=unit-1&chat_id=chat-123$/);
  assert.equal(calls[0].headers['Idempotency-Key'], 'support-img-idem-1');
  assert.equal(calls[0].headers['X-File-Name'], encodeURIComponent('ro nuoc.png'));
  assert.equal(calls[0].headers['X-Message-Caption'], encodeURIComponent('Ống nước dưới bồn rửa rò rỉ'));
  assert.match(calls[1].url, /\/support-chat\/staff\/conversations\/chat-123\/attachments\?client_message_id=msg-002$/);
  assert.equal(calls[1].headers['X-Message-Caption'], undefined);
  assert.match(calls[2].url, /\/support-chat\/staff\/conversations\/chat-123\/messages\/3\/attachment$/);
});

test('closed-loop support chat client, image transfer form, and executive support KPI panel enforce contracts', async t => {
  const calls = [];
  const api = createApiClient({
    baseUrl: 'http://example.invalid/api/v1',
    fetchImpl: async (url, init = {}) => {
      calls.push({ url, method: init.method || 'GET', headers: init.headers, body: init.body });
      if (url.endsWith('/link-service-request')) {
        return new Response(JSON.stringify({
          chat_id: 'chat-9',
          service_request_id: 'sr-9',
          service_request_code: 'SR-009',
          transferred_count: 2,
          attachment_ids: ['att-1', 'att-2'],
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.endsWith('/csat')) {
        return new Response(JSON.stringify({
          chat_id: 'chat-9',
          csat_score: 5,
          csat_comment: 'Hỗ trợ nhanh và tận tâm',
          csat_submitted_at: '2026-12-09T09:00:00Z',
        }), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      if (url.endsWith('/evidence')) {
        return new Response(JSON.stringify([
          {
            id: 'att-1',
            original_name: 'ro-nuoc.png',
            mime_type: 'image/png',
            size_bytes: 1200,
            sha256: 'a'.repeat(64),
            is_quarantined: false,
            created_at: '2026-12-09T09:00:00Z',
          },
        ]), { status: 200, headers: { 'Content-Type': 'application/json' } });
      }
      return new Response(new Uint8Array([137, 80, 78, 71]), {
        status: 200,
        headers: { 'Content-Type': 'image/png' },
      });
    },
  });

  const linked = await api.linkSupportChatServiceRequest(
    'chat-9',
    { serviceRequestId: 'sr-9', imageSequences: [1, 3] },
    { idempotencyKey: 'link-key-1' },
  );
  assert.equal(linked.transferred_count, 2);
  assert.equal(calls[0].headers['Idempotency-Key'], 'link-key-1');
  assert.deepEqual(JSON.parse(calls[0].body), { service_request_id: 'sr-9', image_sequences: [1, 3] });

  const csat = await api.submitSupportChatCsat('chat-9', { score: 5, comment: '  Hỗ trợ nhanh và tận tâm  ' });
  assert.equal(csat.csat_score, 5);
  assert.deepEqual(JSON.parse(calls[1].body), { score: 5, comment: 'Hỗ trợ nhanh và tận tâm' });

  const evidence = await api.listServiceRequestEvidence('sr-9');
  assert.equal(evidence.length, 1);
  const content = await api.downloadServiceRequestEvidence('sr-9', 'att-1');
  assert.equal(content.blob.size, 4);

  const host = hookHost();
  t.after(() => host.unmount());
  const { CreateServiceRequestForm, ExecutiveDashboardView } = components(host);

  let createdPayload = null;
  let linkArgs = null;
  const formClient = {
    getServiceRequestFormOptions: async () => ({
      buildings: [{ id: 'b1', code: 'A', name: 'Tòa A' }],
      categories: [{ id: 'cat1', code: 'TECH', name: 'Kỹ thuật điện nước' }],
      units: [{ id: 'u1', unit_number: 'A-101' }],
    }),
    createServiceRequest: async values => ({ id: 'sr-77', code: 'SR-077', ...values }),
    linkSupportChatServiceRequest: async (chatId, payload) => {
      linkArgs = { chatId, payload };
      return { chat_id: chatId, service_request_id: payload.serviceRequestId, service_request_code: 'SR-077', transferred_count: 1 };
    },
  };
  const renderForm = () => host.render(() => CreateServiceRequestForm({
    client: formClient,
    initialValues: {
      sourceChatId: 'chat-77',
      sourceChatImages: [
        { sequence: 2, originalName: 'ong-nuoc.png', sizeBytes: 2048, caption: 'Rò nước bếp' },
      ],
      buildingId: 'b1',
      unitId: 'u1',
      title: 'Hỗ trợ căn hộ A-101',
      description: 'Rò nước dưới bồn rửa.',
    },
    onCreated: created => { createdPayload = created; },
    onClose() {},
  }), 'create-form');
  const formTree = await settle(host, renderForm, node => text(node).includes('Đính kèm ảnh từ cuộc trò chuyện'));
  assert.ok(text(formTree).includes('ong-nuoc.png'));
  const catSelect = elements(formTree, e => e.type === 'select' && e.props.id === 'service-request-category')[0];
  catSelect.props.onChange({ target: { value: 'cat1' } });
  const readyForm = renderForm();
  host.flush();
  await readyForm.props.onSubmit({ preventDefault() {} });
  assert.equal(linkArgs.chatId, 'chat-77');
  assert.deepEqual(linkArgs.payload, { serviceRequestId: 'sr-77', imageSequences: [2] });
  assert.equal(createdPayload.linkedFromChat.transferred_count, 1);

  browserHash(t);
  const dashboardClient = {
    hasSession: () => true,
    getDashboard: async () => ({
      as_of: '2026-12-09T09:00:00Z',
      sla_overdue_count: 0,
      maintenance_due_count: 0,
      cleaning_rework_count: 0,
      open_incident_count: 0,
      ar_debt_vnd: 0,
      support_care: {
        window_days: 30,
        total_chats: 14,
        open_chats: 2,
        closed_chats: 12,
        avg_first_response_minutes: 3.5,
        converted_request_count: 7,
        conversion_rate_pct: 50.0,
        total_calls: 6,
        missed_calls: 1,
        csat_count: 10,
        avg_csat_score: 4.8,
        confirmed_appointments_count: 5,
        pending_appointments_count: 2,
      },
    }),
  };
  const renderDash = () => host.render(() => ExecutiveDashboardView({
    account: { site: 'GreenCity West' },
    client: dashboardClient,
  }), 'exec-dash');
  const dashTree = await settle(host, renderDash, node => text(node).includes('Chăm sóc khách hàng & Lịch hẹn sửa chữa'));
  const dashText = text(dashTree);
  assert.ok(dashText.includes('3,5 phút'));
  assert.ok(dashText.includes('Tỷ lệ chuyển đổi 50%'));
  assert.ok(dashText.includes('4,8/5 sao'));
  assert.ok(dashText.includes('10 lượt đánh giá · 5 lịch hẹn đã chốt (2 chờ)'));
});

test('realtime SSE stream, browser notification gate, rear camera button, and PWA service worker stay hardened', async t => {
  const frames = [];
  let buffer = 'event: ready\ndata: {"ok":true}\n\n: keepalive\n\nevent: update\ndata: {"kind":"support_chat","action":"message","chat_id":"c1"}\n\npartial';
  buffer = parseSseBuffer(buffer, frame => frames.push(frame));
  assert.equal(buffer, 'partial');
  assert.equal(frames.length, 2);
  assert.equal(frames[0].event, 'ready');
  assert.equal(frames[1].event, 'update');
  assert.equal(frames[1].data.chat_id, 'c1');

  const encoder = new TextEncoder();
  const sseChunks = [
    encoder.encode('event: ready\ndata: {"ok":true}\n\n'),
    encoder.encode('event: update\ndata: {"kind":"notification","action":"REPAIR_APPOINTMENT_REMINDER"}\n\n'),
  ];
  let fetchAuthHeader = '';
  let fetchUrl = '';
  let streamAborted = false;
  const hub = createRealtimeHub({
    getUrl: () => '/api/v1/realtime/events',
    getToken: () => 'secret-jwt-token',
    getRevision: () => 1,
    fetchImpl: async (url, init) => {
      fetchUrl = url;
      fetchAuthHeader = init.headers.Authorization;
      let cursor = 0;
      return {
        ok: true,
        status: 200,
        body: {
          getReader() {
            return {
              async read() {
                if (cursor < sseChunks.length) {
                  return { done: false, value: sseChunks[cursor++] };
                }
                await new Promise(resolve => {
                  init.signal.addEventListener('abort', () => {
                    streamAborted = true;
                    resolve();
                  }, { once: true });
                });
                return { done: true, value: undefined };
              },
            };
          },
        },
      };
    },
  });

  const received = [];
  const unsubscribe = hub.subscribe(msg => received.push(msg));
  await new Promise(resolve => setTimeout(resolve, 20));
  assert.equal(fetchUrl, '/api/v1/realtime/events');
  assert.equal(fetchAuthHeader, 'Bearer secret-jwt-token');
  assert.ok(!fetchUrl.includes('secret-jwt-token'));
  assert.ok(received.some(msg => msg.type === 'status' && msg.status === 'connected'));
  assert.ok(received.some(msg => msg.type === 'event' && msg.event.action === 'REPAIR_APPOINTMENT_REMINDER'));
  unsubscribe();
  await new Promise(resolve => setTimeout(resolve, 10));
  assert.equal(streamAborted, true);

  const prevWindow = globalThis.window;
  const prevDocument = globalThis.document;
  t.after(() => {
    globalThis.window = prevWindow;
    globalThis.document = prevDocument;
  });
  const storage = new Map();
  const createdNotifications = [];
  let windowFocused = false;
  class FakeNotification {
    static permission = 'default';
    static async requestPermission() {
      FakeNotification.permission = 'granted';
      return 'granted';
    }
    constructor(title, options) {
      this.title = title;
      this.options = options;
      this.closed = false;
      createdNotifications.push(this);
    }
    close() {
      this.closed = true;
    }
  }
  globalThis.window = {
    Notification: FakeNotification,
    localStorage: {
      getItem: key => (storage.has(key) ? storage.get(key) : null),
      setItem: (key, val) => storage.set(key, String(val)),
    },
    focus: () => { windowFocused = true; },
  };
  globalThis.document = { hidden: false };

  assert.equal(isBrowserNotificationEnabled('acct-1'), false);
  assert.equal(await requestBrowserNotificationPermission('acct-1'), 'granted');
  assert.equal(isBrowserNotificationEnabled('acct-1'), true);
  assert.equal(showBrowserNotification({ accountKey: 'acct-1', title: 'Visible tab skipped' }), null);
  assert.equal(createdNotifications.length, 0);

  let clicked = false;
  const forced = showBrowserNotification({
    accountKey: 'acct-1',
    title: 'Cuộc gọi đến',
    body: 'Căn hộ A-101',
    force: true,
    onClick: () => { clicked = true; },
  });
  assert.ok(forced);
  forced.onclick();
  assert.equal(windowFocused, true);
  assert.equal(clicked, true);
  assert.equal(forced.closed, true);

  globalThis.document = { hidden: true };
  assert.ok(showBrowserNotification({ accountKey: 'acct-1', title: 'Hidden tab shown' }));
  setBrowserNotificationEnabled('acct-1', false);
  assert.equal(showBrowserNotification({ accountKey: 'acct-1', title: 'Disabled skipped', force: true }), null);

  const host = hookHost();
  t.after(() => host.unmount());
  const { CameraCaptureButton } = components(host);
  let capturedFile = null;
  const tree = host.render(() => CameraCaptureButton({ onCapture: file => { capturedFile = file; } }), 'camera-btn');
  const fileInput = elements(tree, e => e.type === 'input' && e.props.type === 'file')[0];
  assert.ok(fileInput);
  assert.equal(fileInput.props.capture, 'environment');
  const fakePhoto = { name: 'camera.jpg', type: 'image/jpeg', size: 1234 };
  const fakeEvent = { target: { files: [fakePhoto], value: 'C:\\fakepath\\camera.jpg' } };
  fileInput.props.onChange(fakeEvent);
  assert.equal(capturedFile, fakePhoto);
  assert.equal(fakeEvent.target.value, '');

  const swSource = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8');
  assert.ok(swSource.includes("url.pathname.startsWith('/api/')"));
  assert.ok(swSource.includes("request.headers.has('authorization')"));
  const manifest = JSON.parse(readFileSync(new URL('../public/site.webmanifest', import.meta.url), 'utf8'));
  assert.equal(manifest.display, 'standalone');
  assert.equal(manifest.start_url, '/');

  const onlineListeners = new Set();
  globalThis.window = {
    ...globalThis.window,
    addEventListener: (name, fn) => { if (name === 'online') onlineListeners.add(fn); },
    removeEventListener: (name, fn) => { if (name === 'online') onlineListeners.delete(fn); },
  };
  let reconnectAttempts = 0;
  const flakyHub = createRealtimeHub({
    getUrl: () => '/api/v1/realtime/events',
    getToken: () => 'jwt-token',
    getRevision: () => 1,
    fetchImpl: async (_url, init) => {
      reconnectAttempts += 1;
      if (reconnectAttempts === 1) throw new Error('offline');
      let sent = false;
      return {
        ok: true,
        status: 200,
        body: {
          getReader() {
            return {
              async read() {
                if (!sent) {
                  sent = true;
                  return { done: false, value: encoder.encode('event: ready\ndata: {"ok":true}\n\n') };
                }
                await new Promise(resolve => init.signal.addEventListener('abort', resolve, { once: true }));
                return { done: true, value: undefined };
              },
            };
          },
        },
      };
    },
  });
  const flakyStatuses = [];
  const unsubFlaky = flakyHub.subscribe(msg => {
    if (msg.type === 'status') flakyStatuses.push(msg.status);
  });
  await new Promise(resolve => setTimeout(resolve, 25));
  assert.equal(reconnectAttempts, 1);
  onlineListeners.forEach(fn => fn());
  await new Promise(resolve => setTimeout(resolve, 25));
  assert.equal(reconnectAttempts, 2);
  assert.ok(flakyStatuses.includes('connected'));
  unsubFlaky();
  assert.equal(onlineListeners.size, 0);
});

test('useIncomingRingtone loops custom MP3 ringtone, unlocks after NotAllowedError, and SupportGlobalCallBar avoids duplicate rings', async () => {
  const host = hookHost();
  const mod = components(host);
  assert.equal(mod.INCOMING_RINGTONE_URL, '/sounds/incoming-call-ringtone.mp3');
  const assetBytes = readFileSync(fileURLToPath(new URL('../public/sounds/incoming-call-ringtone.mp3', import.meta.url)));
  assert.ok(assetBytes.length > 10000);

  const originalAudio = globalThis.Audio;
  const originalAdd = globalThis.addEventListener;
  const originalRemove = globalThis.removeEventListener;
  const instances = [];
  const listeners = new Map();
  let rejectNextPlay = false;

  class FakeAudio {
    constructor(src) {
      this.src = src;
      this.loop = false;
      this.preload = '';
      this.volume = 1;
      this.currentTime = 1.5;
      this.playCount = 0;
      this.pauseCount = 0;
      instances.push(this);
    }
    addEventListener() {}
    play() {
      this.playCount += 1;
      if (rejectNextPlay) {
        rejectNextPlay = false;
        const err = new Error('Autoplay blocked');
        err.name = 'NotAllowedError';
        return Promise.reject(err);
      }
      return Promise.resolve();
    }
    pause() {
      this.pauseCount += 1;
    }
  }

  globalThis.Audio = FakeAudio;
  globalThis.addEventListener = (type, fn) => {
    if (!listeners.has(type)) listeners.set(type, new Set());
    listeners.get(type).add(fn);
  };
  globalThis.removeEventListener = (type, fn) => {
    listeners.get(type)?.delete(fn);
  };

  try {
    rejectNextPlay = true;
    let ring = host.render(() => mod.useIncomingRingtone('chat-1:call-1'), 'ring');
    host.flush();
    assert.equal(instances.length, 1);
    assert.equal(instances[0].src, '/sounds/incoming-call-ringtone.mp3');
    assert.equal(instances[0].loop, true);
    assert.equal(instances[0].playCount, 1);
    await new Promise(resolve => setImmediate(resolve));
    assert.equal(listeners.get('pointerdown')?.size, 1);
    listeners.get('pointerdown').forEach(fn => fn());
    assert.equal(instances[0].playCount, 2);
    assert.equal(listeners.get('pointerdown')?.size, 0);

    ring.muteRing();
    ring = host.render(() => mod.useIncomingRingtone('chat-1:call-1'), 'ring');
    host.flush();
    assert.equal(ring.ringMuted, true);
    assert.ok(instances[0].pauseCount >= 1);
    assert.equal(instances[0].currentTime, 0);

    let delegatedMuted = 0;
    const tree = host.render(() => mod.SupportGlobalCallBar({
      voice: {
        chatId: 'chat-dup',
        incoming: true,
        localActive: false,
        ringMuted: false,
        muteRing: () => { delegatedMuted += 1; },
      },
      incomingChat: { id: 'chat-dup', unit_number: 'A-101', resident_name: 'Nguyen Van A' },
      onJumpToChat: () => {},
    }), 'bar');
    host.flush();
    assert.equal(instances.length, 1);
    const muteBtn = elements(tree, el => el.type === 'button' && text(el).includes('Tắt chuông'))[0];
    assert.ok(muteBtn);
    muteBtn.props.onClick();
    assert.equal(delegatedMuted, 1);
  } finally {
    host.unmount();
    globalThis.Audio = originalAudio;
    globalThis.addEventListener = originalAdd;
    globalThis.removeEventListener = originalRemove;
  }
});

test('playNotificationAlertSound plays custom notification MP3 and showBrowserNotification respects sound option', () => {
  assert.equal(NOTIFICATION_ALERT_SOUND_URL, '/sounds/notification-alert.mp3');
  const assetBytes = readFileSync(fileURLToPath(new URL('../public/sounds/notification-alert.mp3', import.meta.url)));
  assert.ok(assetBytes.length > 10000);

  const originalAudio = globalThis.Audio;
  const originalWindow = globalThis.window;
  const originalDocument = globalThis.document;
  const played = [];

  class FakeAudio {
    constructor(src) {
      this.src = src;
      this.preload = '';
      this.volume = 1;
      this.currentTime = 0;
      this.playCount = 0;
      this.pauseCount = 0;
      played.push(this);
    }
    play() {
      this.playCount += 1;
      return Promise.resolve();
    }
    pause() {
      this.pauseCount += 1;
    }
  }

  class FakeNotification {
    static permission = 'granted';
    constructor(title, options) {
      this.title = title;
      this.options = options;
    }
    close() {}
  }

  const storage = new Map();
  globalThis.Audio = FakeAudio;
  globalThis.window = {
    Notification: FakeNotification,
    localStorage: {
      getItem: key => (storage.has(key) ? storage.get(key) : null),
      setItem: (key, val) => storage.set(key, String(val)),
    },
  };
  globalThis.document = { hidden: true };

  try {
    assert.equal(playNotificationAlertSound({ cooldownMs: 0 }), true);
    assert.equal(played.length, 1);
    assert.equal(played[0].src, '/sounds/notification-alert.mp3');
    assert.equal(played[0].volume, 0.9);
    assert.equal(played[0].playCount, 1);

    setBrowserNotificationEnabled('acct-sound', true);
    const callNotice = showBrowserNotification({
      accountKey: 'acct-sound',
      title: 'Cuộc gọi đến',
      force: true,
      sound: false,
    });
    assert.ok(callNotice);
    assert.equal(callNotice.options.silent, true);
    assert.equal(played.length, 1);

    const alertNotice = showBrowserNotification({
      accountKey: 'acct-sound',
      title: 'Thông báo mới',
      force: true,
      sound: true,
    });
    assert.ok(alertNotice);
    assert.equal(alertNotice.options.silent, true);

    const swText = readFileSync(new URL('../public/sw.js', import.meta.url), 'utf8');
    assert.ok(swText.includes('/sounds/incoming-call-ringtone.mp3'));
    assert.ok(swText.includes('/sounds/notification-alert.mp3'));
  } finally {
    globalThis.Audio = originalAudio;
    globalThis.window = originalWindow;
    globalThis.document = originalDocument;
  }
});
