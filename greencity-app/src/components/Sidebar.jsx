import { errorMessage, roleLabels, message as copyText, phrase } from "../preferences/messages.js";
import React, { useState } from 'react';
import { LayoutDashboard, CalendarDays, CheckSquare, Wrench, Sparkles, ShieldCheck, Package, Users, BadgePercent, Upload, Bell, PanelLeftClose, PanelLeftOpen, Building, LogOut, ChevronRight, Store, Headset } from 'lucide-react';
import { GreenCityLogo } from './GreenCityLogo';
import { GreenPet } from './assistant/GreenPet';

const icons = { LayoutDashboard, CalendarDays, CheckSquare, Wrench, Sparkles, ShieldCheck, Package, Users, BadgePercent, Upload, Bell, Store, Headset };
const groups = [
  { label: 'Không gian làm việc', ids: ['overview', 'schedule', 'workforce', 'assistant'] },
  { label: 'Vận hành khu đô thị', ids: ['tasks', 'maintenance', 'cleaning', 'security', 'parcels', 'residents', 'commercial', 'portal', 'support-chat', 'finance', 'imports'] },
  { label: 'Thông báo', ids: ['notifications'] },
];

function SidebarAccount({ account, settings, currentTab, setCurrentTab }) {
  const Control = settings ? 'button' : 'div';
  const action = settings ? {
    type: 'button',
    onClick: () => setCurrentTab(settings.id),
    'aria-current': currentTab === settings.id ? 'page' : undefined,
    'aria-label': copyText(settings.label),
    title: copyText(settings.label),
  } : {};

  return <Control className={`sidebar-user${settings ? ' sidebar-user-action' : ''}`} {...action}>
    <span className="user-avatar" aria-hidden="true">{account.initials}</span>
    <span className="sidebar-copy">
      <strong>{account.name}</strong>
      <span>{phrase("{0} · Phiên xác thực", roleLabels(account.label))}</span>
    </span>
    {settings && <ChevronRight className="sidebar-copy sidebar-user-arrow" size={16} aria-hidden="true" />}
  </Control>;
}

export const Sidebar = ({ currentTab, setCurrentTab, navItems, collapsed, setCollapsed, activeSite, activeSiteId,
  allowedSites = [], onSwitchSite, isSwitchingSite = false, siteSwitchError, taskCount, unreadCount, supportCount = 0, account, onLogout }) => {
  const [assistantNavHover, setAssistantNavHover] = useState(0);
  return <aside className={`desktop-sidebar ${collapsed ? 'is-collapsed' : ''}`} aria-label={copyText("Thanh bên GreenCity")}>
    <div className="sidebar-brand"><GreenCityLogo collapsed={collapsed} /></div>
    <div className="sidebar-site" title={copyText(activeSite)}><Building size={18} aria-hidden="true" />
      <div className="sidebar-copy sidebar-site-control">
        <label htmlFor="active-site-select">{copyText("Site đang hoạt động")}</label>
        <select id="active-site-select" value={activeSiteId || ''} disabled={isSwitchingSite || allowedSites.length < 2}
          aria-describedby={siteSwitchError ? 'active-site-error' : undefined}
          onChange={event => onSwitchSite?.(event.target.value)}>
          {allowedSites.length === 0 && <option value="">{copyText("Chưa có site")}</option>}
          {allowedSites.map(site => <option key={site.id} value={site.id}>{site.name}</option>)}
        </select>
        {isSwitchingSite && <span role="status">{copyText("Đang đổi khu đô thị…")}</span>}
        {siteSwitchError && <small id="active-site-error" role="alert">{errorMessage(siteSwitchError)}{siteSwitchError.correlationId ? ` · ${siteSwitchError.correlationId}` : ''}</small>}
      </div>
    </div>
    <nav className="sidebar-navigation" aria-label={copyText("Điều hướng chính")}>
      {groups.filter(group => group.ids.some(id => navItems.some(item => item.id === id))).map(group => <div className="nav-group" key={group.label}>
        <p className="nav-group-label sidebar-copy">{copyText(group.label)}</p>
        {group.ids.map(id => {
          const item = navItems.find(entry => entry.id === id);
          if (!item) return null;
          const Icon = icons[item.icon];
          const count = id === 'tasks' ? taskCount : id === 'notifications' ? unreadCount : id === 'support-chat' ? supportCount : null;
          return <button key={id} type="button" data-nav={id} onClick={() => setCurrentTab(id)} onPointerEnter={id === 'assistant' ? () => setAssistantNavHover(value => value + 1) : undefined} aria-current={currentTab === id ? 'page' : undefined}
            aria-label={copyText(item.label)} title={copyText(item.label)} className={`nav-item ${currentTab === id ? 'is-active' : ''}`}>
            {id === 'assistant' ? <GreenPet className="nav-assistant-logo" hoverSignal={assistantNavHover} /> : <Icon size={19} aria-hidden="true" />}<span className="sidebar-copy nav-label">{copyText(item.label)}</span>
            {count > 0 && <span className="nav-count sidebar-copy">{count}</span>}
          </button>;
        })}
      </div>)}
    </nav>
    <div className="sidebar-footer">
      <SidebarAccount account={account} settings={navItems.find(item => item.id === 'settings')} currentTab={currentTab} setCurrentTab={setCurrentTab} />
      {onLogout && <button className="sidebar-toggle staff-logout" onClick={onLogout} aria-label={copyText("Đăng xuất")} title={copyText("Đăng xuất")}><LogOut size={18} aria-hidden="true" /><span className="sidebar-copy">{copyText("Đăng xuất")}</span></button>}
      <button type="button" className="sidebar-toggle" onClick={() => setCollapsed(!collapsed)} aria-label={collapsed ? copyText("Mở rộng thanh bên") : copyText("Thu gọn thanh bên")} aria-expanded={!collapsed}>
        {collapsed ? <PanelLeftOpen size={18} aria-hidden="true" /> : <PanelLeftClose size={18} aria-hidden="true" />}<span className="sidebar-copy">{copyText("Thu gọn thanh bên")}</span>
      </button>
    </div>
  </aside>;
};
