import test from 'node:test';
import assert from 'node:assert/strict';
import {
  canViewTab,
  createAuthenticatedAccount,
  getAllowedNav,
  getStaffTabFromHash,
} from '../src/data/authSession.js';
import {
  loadAssistantHistory,
  persistAssistantHistory,
  createAssistantState,
  createConversation,
} from '../src/data/assistantStore.js';
import { staffOverviews } from '../src/data/staffOverview.js';

const makeUser = (roles, extras = {}) => ({
  account_id: 'account-1',
  username: 'staff-1',
  full_name: 'Nguyễn Nhân viên',
  roles,
  allowed_sites: [{ id: 'site-a', code: 'GC-A', name: 'GreenCity A' }],
  active_site_id: 'site-a',
  ...extras,
});

test('workspace menu is derived from the server roles for all supported roles', () => {
  const expectedMenus = new Map([
    ['admin', ['overview', 'residents', 'imports', 'portal', 'support-chat', 'workforce', 'notifications']],
    ['director', ['overview', 'tasks', 'maintenance', 'cleaning', 'security', 'parcels', 'commercial', 'finance', 'residents', 'imports', 'portal', 'support-chat', 'workforce', 'notifications']],
    ['commercial_manager', ['overview', 'commercial', 'workforce', 'notifications']],
    ['accountant', ['overview', 'commercial', 'finance', 'residents', 'workforce', 'notifications']],
    ['cskh', ['overview', 'tasks', 'parcels', 'commercial', 'residents', 'imports', 'portal', 'support-chat', 'workforce', 'notifications']],
    ['technical_lead', ['overview', 'tasks', 'maintenance', 'commercial', 'residents', 'workforce', 'notifications']],
    ['technician', ['overview', 'tasks', 'maintenance', 'workforce', 'notifications']],
    ['cleaning', ['overview', 'cleaning', 'commercial', 'workforce', 'notifications']],
    ['security', ['overview', 'security', 'parcels', 'commercial', 'residents', 'workforce', 'notifications']],
    ['resident', ['overview', 'notifications']],
    ['merchant', ['overview', 'notifications']],
  ]);

  for (const [role, expected] of expectedMenus) {
    const account = createAuthenticatedAccount(makeUser([role]));
    const expectedSet = [...expected, 'settings', ...(['resident', 'merchant'].includes(role) ? [] : ['assistant', 'schedule'])].sort();
    assert.deepEqual([...account.menu].sort(), expectedSet, role);
    assert.deepEqual(getAllowedNav(account).map(item => item.id).sort(), expectedSet, role);
  }
});

test('unrecognized and client-supplied menu values never grant extra pages', () => {
  const account = createAuthenticatedAccount(makeUser(['custom_role'], {
    menu: ['refund-form', 'settings', 'media'],
    refund: 'approve',
  }));

  assert.deepEqual(account.menu, ['overview', 'notifications']);
  for (const tab of ['refund-form', 'settings', 'media', 'amenities', 'reports', 'assistant']) {
    assert.equal(canViewTab(account, tab), false, tab);
  }
});

test('only supported workspace hashes resolve to a tab', () => {
  assert.equal(getStaffTabFromHash('#/maintenance'), 'maintenance');
  assert.equal(getStaffTabFromHash('#/assistant'), 'assistant');
  assert.equal(getStaffTabFromHash('#/schedule'), 'schedule');
  for (const hash of ['#/refund-form', '#/media', '#/unknown', '']) {
    assert.equal(getStaffTabFromHash(hash), 'overview', hash);
  }
});

test('assistant history storage is separated by account', () => {
  const map = new Map();
  const storage = { getItem: key => map.get(key), setItem: (key, value) => map.set(key, value) };
  const first = createAssistantState(createConversation('first'));
  persistAssistantHistory(storage, first, 'assistant:accountant');
  assert.equal(loadAssistantHistory(storage, 'assistant:accountant').activeId, 'first');
  assert.notEqual(loadAssistantHistory(storage, 'assistant:cleaning').activeId, 'first');
});

test('staffOverviews covers all 9 internal staff roles and surfaces resident portal queues for CSKH', () => {
  const allRoles = [
    'admin', 'director', 'commercial_manager', 'accountant',
    'cskh', 'technical_lead', 'technician', 'cleaning', 'security',
  ];
  for (const role of allRoles) {
    assert.ok(staffOverviews[role], `Missing staffOverview config for ${role}`);
    assert.ok(Array.isArray(staffOverviews[role].queues) && staffOverviews[role].queues.length >= 3, role);
  }
  const cskhKeys = new Set(staffOverviews.cskh.queues.map(([key]) => key));
  for (const required of ['portal_dossiers', 'vehicle_registrations', 'facility_bookings', 'service_enrollments', 'parcels_pending', 'parking_discrepancies']) {
    assert.ok(cskhKeys.has(required), `CSKH dashboard missing queue ${required}`);
  }
  const directorKeys = new Set(staffOverviews.director.queues.map(([key]) => key));
  for (const required of ['commercial_approval', 'commercial_fitout_approval', 'commercial_compliance', 'portal_dossiers', 'content_review', 'account_recovery']) {
    assert.ok(directorKeys.has(required), `Director dashboard missing queue ${required}`);
  }
  const accountantKeys = new Set(staffOverviews.accountant.queues.map(([key]) => key));
  assert.ok(accountantKeys.has('commercial_fitout_deposit'));
  assert.ok(accountantKeys.has('portal_deposits'));
  assert.ok(accountantKeys.has('payment_reconciliation'));
  assert.ok(staffOverviews.cleaning.queues.some(([key]) => key === 'cleaning_rework'));
  assert.ok(staffOverviews.technical_lead.queues.some(([key]) => key === 'commercial_tech_review'));
  assert.ok(staffOverviews.technical_lead.queues.some(([key]) => key === 'maintenance_due'));
  assert.ok(staffOverviews.security.queues.some(([key]) => key === 'parcels_pending'));
  assert.ok(staffOverviews.security.queues.some(([key]) => key === 'security_incidents_open'));
});
