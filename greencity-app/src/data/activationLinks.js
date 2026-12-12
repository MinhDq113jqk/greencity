const uuidPattern = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';
const residentTokenPattern = '[A-Za-z0-9_\\-]{32,128}';
const apartmentLinkPrefix = '#/register-resident?';
const appApartmentLinkPath = '/app/register-resident';
const appActivationPath = '/app/resident-activation';
const appPaymentPath = '/app/resident-payment';

export function initialApartmentLink() {
  const fragment = globalThis.location?.hash || '';
  if (fragment.startsWith(apartmentLinkPrefix)) {
    return new URLSearchParams(fragment.slice(apartmentLinkPrefix.length)).get('code') || null;
  }
  const pathname = globalThis.location?.pathname || '';
  if (pathname === appApartmentLinkPath) {
    return new URLSearchParams(globalThis.location?.search || '').get('code') || null;
  }
  return null;
}

export function clearApartmentLink() {
  const location = globalThis.window?.location;
  if (!location) return;
  if (location.hash?.startsWith(apartmentLinkPrefix)) {
    window.history.replaceState(window.history.state, '', location.pathname + location.search);
    return;
  }
  if (location.pathname === appApartmentLinkPath) {
    window.history.replaceState(window.history.state, '', '/');
  }
}

export function initialRegistrationActivation() {
  const fragment = globalThis.location?.hash || '';
  let params = null;
  if (fragment.startsWith('#/resident-activation?')) {
    params = new URLSearchParams(fragment.split('?')[1]);
  } else if (globalThis.location?.pathname === appActivationPath) {
    params = new URLSearchParams(globalThis.location?.search || '');
  }
  if (!params) return null;
  const identifier = params.get('registration') || '';
  const token = params.get('token') || '';
  return {
    identifier: new RegExp('^' + uuidPattern + '$').test(identifier) ? identifier.toLowerCase() : '',
    token: new RegExp('^' + residentTokenPattern + '$').test(token) ? token : '',
  };
}

export function isResidentPaymentLink() {
  const fragment = globalThis.location?.hash || '';
  const pathname = globalThis.location?.pathname || '';
  return fragment === '#/resident-payment'
    || fragment.startsWith('#/resident-payment?')
    || pathname === appPaymentPath;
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
