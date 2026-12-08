const uuidPattern = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';
const residentTokenPattern = '[A-Za-z0-9_\\-]{32,128}';
const apartmentLinkPrefix = '#/register-resident?';

export function initialApartmentLink() {
  const fragment = globalThis.location?.hash || '';
  return fragment.startsWith(apartmentLinkPrefix)
    ? new URLSearchParams(fragment.slice(apartmentLinkPrefix.length)).get('code') || null
    : null;
}

export function clearApartmentLink() {
  if (globalThis.window?.location?.hash?.startsWith(apartmentLinkPrefix)) {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
  }
}

export function initialRegistrationActivation() {
  const fragment = globalThis.location?.hash || '';
  if (!fragment.startsWith('#/resident-activation?')) return null;
  const params = new URLSearchParams(fragment.split('?')[1]);
  const identifier = params.get('registration') || '';
  const token = params.get('token') || '';
  return {
    identifier: new RegExp('^' + uuidPattern + '$').test(identifier) ? identifier.toLowerCase() : '',
    token: new RegExp('^' + residentTokenPattern + '$').test(token) ? token : '',
  };
}

function parseInvitationHash(prefix) {
  const fragment = globalThis.location?.hash || '';
  if (!fragment.startsWith(prefix)) return null;
  const params = new URLSearchParams(fragment.slice(fragment.indexOf('?') + 1));
  const identifier = params.get('invitation') || '';
  const token = params.get('token') || '';
  return {
    identifier: /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(identifier) ? identifier : '',
    token: /^[A-Za-z0-9_\-]{32,200}$/.test(token) ? token : '',
  };
}

export function initialStaffActivation() {
  return parseInvitationHash('#/staff-activation?');
}

export function initialMerchantActivation() {
  return parseInvitationHash('#/merchant-activation?');
}
