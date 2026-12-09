const STORAGE_PREFIX = 'greencity.browser_notifications.v1:';

function storageKey(accountKey) {
  return `${STORAGE_PREFIX}${accountKey || 'default'}`;
}

export function isBrowserNotificationSupported() {
  return typeof window !== 'undefined' && typeof window.Notification === 'function';
}

export function getBrowserNotificationPermission() {
  if (!isBrowserNotificationSupported()) return 'unsupported';
  return window.Notification.permission || 'default';
}

export function isBrowserNotificationEnabled(accountKey) {
  if (!isBrowserNotificationSupported()) return false;
  if (getBrowserNotificationPermission() !== 'granted') return false;
  try {
    return window.localStorage.getItem(storageKey(accountKey)) === '1';
  } catch {
    return false;
  }
}

export function setBrowserNotificationEnabled(accountKey, enabled) {
  try {
    window.localStorage.setItem(storageKey(accountKey), enabled ? '1' : '0');
  } catch {
    return;
  }
}

export async function requestBrowserNotificationPermission(accountKey) {
  if (!isBrowserNotificationSupported()) return 'unsupported';
  const current = getBrowserNotificationPermission();
  if (current === 'granted') {
    setBrowserNotificationEnabled(accountKey, true);
    return 'granted';
  }
  if (current === 'denied') {
    setBrowserNotificationEnabled(accountKey, false);
    return 'denied';
  }
  try {
    const result = await window.Notification.requestPermission();
    setBrowserNotificationEnabled(accountKey, result === 'granted');
    return result;
  } catch {
    return getBrowserNotificationPermission();
  }
}

export function showBrowserNotification({
  accountKey,
  title,
  body = '',
  tag = '',
  force = false,
  onClick,
}) {
  if (!title || !isBrowserNotificationEnabled(accountKey)) return null;
  if (!force && typeof document !== 'undefined' && !document.hidden) return null;
  try {
    const notification = new window.Notification(title, {
      body: body || undefined,
      tag: tag || undefined,
      icon: '/icon-192.png',
      badge: '/icon-192.png',
    });
    notification.onclick = () => {
      try {
        window.focus?.();
      } catch {
        void 0;
      }
      onClick?.();
      notification.close?.();
    };
    return notification;
  } catch {
    return null;
  }
}
