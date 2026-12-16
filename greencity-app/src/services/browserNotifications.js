const STORAGE_PREFIX = 'greencity.browser_notifications.v1:';
export const NOTIFICATION_ALERT_SOUND_URL = '/sounds/notification-alert.mp3';
let lastAlertSoundAt = 0;
let activeAlertAudio = null;

export function playNotificationAlertSound({ cooldownMs = 350 } = {}) {
  const AudioCtor = globalThis.Audio;
  if (typeof AudioCtor !== 'function') return false;
  const now = Date.now();
  if (cooldownMs > 0 && now - lastAlertSoundAt < cooldownMs) return false;
  lastAlertSoundAt = now;
  try {
    if (activeAlertAudio) {
      try {
        activeAlertAudio.pause?.();
        activeAlertAudio.currentTime = 0;
      } catch {
        void 0;
      }
    }
    const audio = new AudioCtor(NOTIFICATION_ALERT_SOUND_URL);
    audio.preload = 'auto';
    audio.volume = 0.9;
    activeAlertAudio = audio;
    const playback = audio.play();
    if (playback && typeof playback.catch === 'function') {
      void playback.catch(() => {});
    }
    return true;
  } catch {
    return false;
  }
}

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
  sound = true,
  onClick,
}) {
  if (!title || !isBrowserNotificationEnabled(accountKey)) return null;
  if (!force && typeof document !== 'undefined' && !document.hidden) return null;
  try {
    const playedNow = sound !== false && playNotificationAlertSound();
    const recentlyPlayed = sound !== false && (playedNow || (lastAlertSoundAt > 0 && Date.now() - lastAlertSoundAt < 1000));
    const notification = new window.Notification(title, {
      body: body || undefined,
      tag: tag || undefined,
      icon: '/icon-192.png',
      badge: '/icon-192.png',
      silent: sound === false || recentlyPlayed,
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
