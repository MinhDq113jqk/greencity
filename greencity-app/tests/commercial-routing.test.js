import test from 'node:test';
import assert from 'node:assert/strict';
import { canViewTab, createAuthenticatedAccount, getAllowedNav, getStaffTabFromHash } from '../src/data/authSession.js';

const baseUser = roles => ({
  account_id: '00000000-0000-0000-0000-000000000001',
  username: 'demo_user',
  full_name: 'Người dùng kiểm thử',
  roles,
  active_site_id: 'site-w',
  allowed_sites: [{ id: 'site-w', code: 'GC-WEST', name: 'GreenCity West' }],
  must_change_password: false,
});

test('pure resident accounts route to ResidentPortalView only', () => {
  const account = createAuthenticatedAccount(baseUser(['resident']));
  assert.equal(account.isResident, true);
  assert.equal(account.isMerchant, false);
  assert.equal(account.isStaff, false);
});

test('pure merchant accounts route to MerchantPortalView and never gain StaffWorkspace flag', () => {
  const account = createAuthenticatedAccount(baseUser(['merchant']));
  assert.equal(account.isMerchant, true);
  assert.equal(account.isResident, false);
  assert.equal(account.isStaff, false);
  assert.equal(canViewTab(account, 'commercial'), false);
  assert.equal(canViewTab(account, 'tasks'), false);
});

test('existing staff accounts that also hold resident role keep StaffWorkspace access', () => {
  const cskhResident = createAuthenticatedAccount(baseUser(['cskh', 'resident']));
  assert.equal(cskhResident.isStaff, true);
  assert.equal(cskhResident.isResident, false);
  assert.equal(cskhResident.isMerchant, false);
  assert.ok(cskhResident.menu.includes('tasks'));
  assert.ok(cskhResident.menu.includes('commercial'));

  const commercialResident = createAuthenticatedAccount(baseUser(['commercial_manager', 'resident']));
  assert.equal(commercialResident.isStaff, true);
  assert.equal(commercialResident.isResident, false);
  assert.equal(commercialResident.isMerchant, false);
  assert.equal(commercialResident.primary, 'commercial');
  assert.ok(getAllowedNav(commercialResident).some(item => item.id === 'commercial'));
  assert.equal(getStaffTabFromHash('#/commercial'), 'commercial');
});

test('empty, unknown, or mixed merchant roles fail closed across all three portals', () => {
  for (const invalidRoles of [[], ['unknown_role'], ['merchant', 'resident'], ['merchant', 'cskh']]) {
    const account = createAuthenticatedAccount(baseUser(invalidRoles));
    assert.equal(account.isResident, false);
    assert.equal(account.isMerchant, false);
    assert.equal(account.isStaff, false);
  }
});
