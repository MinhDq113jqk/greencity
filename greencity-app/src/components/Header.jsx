import { roleLabels, message as copyText, phrase } from "../preferences/messages.js";
import React from 'react';
import { LanguageSelect, ThemeToggle } from '../preferences/Preferences.jsx';
import { Search, Bell } from 'lucide-react';

export const Header = ({ onSearch, onNotifications, unreadCount, activeBreadcrumb, roleLabel }) => (
  <header className="desktop-header">
    <div className="header-context"><span>{copyText("Không gian điều hành")}</span><strong>{copyText(activeBreadcrumb)}</strong></div>
    <button type="button" onClick={onSearch} className="search-trigger" aria-keyshortcuts="Control+k" aria-label={copyText("Tìm kiếm công việc và phân hệ")}>
      <Search size={18} aria-hidden="true" /><span>{copyText("Tìm công việc, phân hệ…")}</span><kbd>Ctrl K</kbd>
    </button>
    <div className="header-actions">
      <LanguageSelect />
      <ThemeToggle />
      {roleLabel && <span className="staff-header-role">{roleLabels(roleLabel)}</span>}
      <button type="button" className="icon-button notification-trigger" onClick={onNotifications} aria-label={phrase("Thông báo, {0} chưa đọc", unreadCount)} title={copyText("Mở thông báo")}>
        <Bell size={20} aria-hidden="true" />{unreadCount > 0 && <span className="notification-count" aria-hidden="true">{unreadCount}</span>}
      </button>
    </div>
  </header>
);
