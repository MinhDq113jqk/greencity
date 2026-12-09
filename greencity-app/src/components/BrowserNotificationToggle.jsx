import React, { useEffect, useState } from 'react';
import { Bell, BellOff } from 'lucide-react';
import { message as copyText } from '../preferences/messages.js';
import {
  getBrowserNotificationPermission,
  isBrowserNotificationEnabled,
  isBrowserNotificationSupported,
  requestBrowserNotificationPermission,
  setBrowserNotificationEnabled,
} from '../services/browserNotifications.js';

export function BrowserNotificationToggle({ accountKey, compact = false, className = 'button-secondary' }) {
  const supported = isBrowserNotificationSupported();
  const [permission, setPermission] = useState(() => getBrowserNotificationPermission());
  const [enabled, setEnabled] = useState(() => isBrowserNotificationEnabled(accountKey));
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    setPermission(getBrowserNotificationPermission());
    setEnabled(isBrowserNotificationEnabled(accountKey));
  }, [accountKey]);

  if (!supported) return null;

  const denied = permission === 'denied';

  const toggle = async () => {
    if (busy) return;
    if (enabled) {
      setBrowserNotificationEnabled(accountKey, false);
      setEnabled(false);
      return;
    }
    setBusy(true);
    try {
      const nextPermission = await requestBrowserNotificationPermission(accountKey);
      setPermission(nextPermission);
      setEnabled(nextPermission === 'granted');
    } finally {
      setBusy(false);
    }
  };

  const label = denied
    ? 'Trình duyệt đang chặn thông báo'
    : enabled
      ? 'Đang bật thông báo trình duyệt'
      : 'Bật thông báo trình duyệt';

  return (
    <button
      type="button"
      className={className}
      disabled={busy || denied}
      aria-pressed={enabled}
      aria-label={copyText(label)}
      title={copyText(
        denied
          ? 'Hãy mở cài đặt trình duyệt để cấp lại quyền thông báo cho trang này.'
          : enabled
            ? 'Nhấn để tắt thông báo trình duyệt cho tài khoản này'
            : 'Nhận thông báo khi có cuộc gọi đến, tin nhắn hỗ trợ hoặc lịch hẹn mới',
      )}
      onClick={toggle}
    >
      {enabled ? <Bell size={16} aria-hidden="true" /> : <BellOff size={16} aria-hidden="true" />}
      {!compact && <span>{copyText(label)}</span>}
    </button>
  );
}
