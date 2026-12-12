import test from 'node:test';
import assert from 'node:assert/strict';
import { normalizeSearch } from '../src/data/searchUtils.js';
import {
  initialApartmentLink,
  initialRegistrationActivation,
  isResidentPaymentLink,
} from '../src/data/activationLinks.js';

test('search normalization ignores Vietnamese accents, case and surrounding spaces', () => {
  assert.equal(normalizeSearch('  ĐIỆN  '), 'dien');
  assert.equal(normalizeSearch('Máy bơm'), 'may bom');
});

test('activationLinks resolves both hash routes and /app Android App Links paths', () => {
  const originalLocation = globalThis.location;
  const registrationId = '11111111-2222-3333-4444-555555555555';
  const activationToken = 'abcdefghijklmnopqrstuvwxyz0123456789ABCDEF';
  try {
    globalThis.location = {
      hash: '',
      pathname: '/app/register-resident',
      search: '?code=apt-code-123',
    };
    assert.equal(initialApartmentLink(), 'apt-code-123');

    globalThis.location = {
      hash: '',
      pathname: '/app/resident-activation',
      search: `?registration=${registrationId}&token=${activationToken}`,
    };
    assert.deepEqual(initialRegistrationActivation(), {
      identifier: registrationId,
      token: activationToken,
    });

    globalThis.location = {
      hash: '',
      pathname: '/app/resident-payment',
      search: '?intent=abc',
    };
    assert.equal(isResidentPaymentLink(), true);

    globalThis.location = {
      hash: '#/resident-payment',
      pathname: '/',
      search: '',
    };
    assert.equal(isResidentPaymentLink(), true);
  } finally {
    globalThis.location = originalLocation;
  }
});
