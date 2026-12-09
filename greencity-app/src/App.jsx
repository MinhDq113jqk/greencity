import { errorMessage, message as copyText, phrase } from "./preferences/messages.js";
import { usePreferences } from './preferences/Preferences.jsx';
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { ShieldCheck } from 'lucide-react';
import { Sidebar } from './components/Sidebar';
import { Header } from './components/Header';
import { Dialog } from './components/Dialog';
import { Toast } from './components/Toast';
import { LazySection, lazyNamed } from './components/LazySection';
import { StaffOverview } from './components/staff/StaffOverview';
import { StaffLogin } from './components/staff/StaffLogin';
import { PasswordChange } from './components/staff/PasswordChange';
import { navItems } from './data/navigation';
import { ASSISTANT_STORAGE_KEY, clearAssistantHistoryForAccount } from './data/assistantStore';
import { canViewTab, createAuthenticatedAccount, getAllowedNav, getStaffTabFromHash } from './data/authSession';
import { formatRequestDate, mapServiceRequest } from './data/serviceRequestView';
import { createApiClient } from './services/apiClient';
import { showBrowserNotification } from './services/browserNotifications.js';
import { useRealtimeChannel } from './services/useRealtimeChannel.js';
import { GreenAssistantLauncher } from './components/assistant/GreenAssistantLauncher';

const MyWorkPanel = lazyNamed(() => import('./components/SadWorkDetails'), 'MyWorkPanel');
const StaffCalendar = lazyNamed(() => import('./components/StaffCalendar'), 'StaffCalendar');
const StaffProvisioningPanel = lazyNamed(() => import('./components/StaffProvisioningPanel'), 'StaffProvisioningPanel');
const TasksDesktopView = lazyNamed(() => import('./components/TasksDesktopView'), 'TasksDesktopView');
const Unit360View = lazyNamed(() => import('./components/Unit360View'), 'Unit360View');
const NotificationsDesktopView = lazyNamed(() => import('./components/NotificationsDesktopView'), 'NotificationsDesktopView');
const WorkOrderDetailDialog = lazyNamed(() => import('./components/WorkOrderDetailDialog'), 'WorkOrderDetailDialog');
const SearchDialog = lazyNamed(() => import('./components/SearchDialog'), 'SearchDialog');
const ExecutiveDashboardView = lazyNamed(() => import('./components/ExecutiveDashboardView'), 'ExecutiveDashboardView');
const CreateServiceRequestForm = lazyNamed(() => import('./components/staff/CreateServiceRequestForm'), 'CreateServiceRequestForm');
const CleaningDesktopView = lazyNamed(() => import('./components/CleaningDesktopView'), 'CleaningDesktopView');
const SecurityDesktopView = lazyNamed(() => import('./components/SecurityDesktopView'), 'SecurityDesktopView');
const ParcelDeskView = lazyNamed(() => import('./components/ParcelDeskView'), 'ParcelDeskView');
const WorkOrderWorkspace = lazyNamed(() => import('./components/WorkOrderWorkspace'), 'WorkOrderWorkspace');
const ImportRunsView = lazyNamed(() => import('./components/ImportRunsView'), 'ImportRunsView');
const MaintenanceDesktopView = lazyNamed(() => import('./components/MaintenanceDesktopView'), 'MaintenanceDesktopView');
const PortalManagementView = lazyNamed(() => import('./components/PortalManagementView'), 'PortalManagementView');
const StaffSupportHost = lazyNamed(() => import('./components/SupportChat'), 'StaffSupportHost');
const FinanceWorkspace = lazyNamed(() => import('./components/FinanceWorkspace'), 'FinanceWorkspace');
const GroundedAssistantWorkspace = lazyNamed(() => import('./components/SadExtensionPanels'), 'GroundedAssistantWorkspace');
const ResidentPortalView = lazyNamed(() => import('./components/ResidentPortalView'), 'ResidentPortalView');
const MerchantPortalView = lazyNamed(() => import('./components/MerchantPortalView'), 'MerchantPortalView');
const CommercialDesktopView = lazyNamed(() => import('./components/CommercialDesktopView'), 'CommercialDesktopView');
const SettingsPanel = lazyNamed(() => import('./components/PortalExtraPanels'), 'SettingsPanel');

const routeFromLocation = () => {
  const hash = window.location.hash;
  const tab = getStaffTabFromHash(hash);
  const [, section] = hash.replace(/^#\/?/, '').split('/');
  return { tab, section: /^[a-zA-Z0-9:-]+$/.test(section || '') ? section : '' };
};

const loginErrorView = error => ({
  message: error?.code === 'ERR-NETWORK'
    ? 'Không thể kết nối máy chủ. Vui lòng kiểm tra kết nối mạng rồi thử lại.'
    : errorMessage(error) || 'Không thể hoàn tất đăng nhập.',
  correlationId: error?.correlationId || '',
});

const siteSwitchErrorView = error => ({
  message: error?.code === 'ERR-SCOPE-NOTFOUND'
    ? 'Bạn không còn quyền truy cập khu đô thị này.'
    : error?.code === 'ERR-NETWORK'
      ? 'Mất kết nối khi đổi khu đô thị. Bạn vẫn đang ở khu đô thị trước đó.'
      : errorMessage(error) || 'Không thể đổi khu đô thị.',
  correlationId: error?.correlationId || '',
});

export default function App() {
  usePreferences();
  const [account, setAccount] = useState(null);
  const [sessionNotice, setSessionNotice] = useState([]);
  const [loginError, setLoginError] = useState(null);
  const [isLoggingIn, setIsLoggingIn] = useState(false);
  const [isSwitchingSite, setIsSwitchingSite] = useState(false);
  const [siteSwitchError, setSiteSwitchError] = useState(null);
  const [passwordChangeError, setPasswordChangeError] = useState(null);
  const [isChangingPassword, setIsChangingPassword] = useState(false);
  const [workspaceReset, setWorkspaceReset] = useState(0);
  const clientRef = useRef(null);
  const accountRef = useRef(account);
  accountRef.current = account;

  const clearAccountAssistantHistory = () => {
    try {
      clearAssistantHistoryForAccount(window.localStorage, accountRef.current?.accountId);
      return true;
    } catch {
      return false;
    }
  };

  if (!clientRef.current) {
    clientRef.current = createApiClient({
      onUnauthorized: error => {
        const historyCleared = clearAccountAssistantHistory();
        setAccount(null);
        setLoginError(null);
        setSiteSwitchError(null);
        setSessionNotice([
          ["Phiên đã hết hạn. Vui lòng đăng nhập lại."],
          ...(!historyCleared ? [["Không xóa được lịch sử GreenAssistant. Hãy xóa dữ liệu trang web trong cài đặt trình duyệt."]] : []),
          ...(error.correlationId ? [["Mã đối chiếu: {0}", error.correlationId]] : []),
        ]);
      },
    });
  }

  const login = async ({ username, password }) => {
    setIsLoggingIn(true);
    setLoginError(null);
    setSessionNotice([]);
    try {
      const user = await clientRef.current.authenticate(username, password);
      setAccount(createAuthenticatedAccount(user));
      setSiteSwitchError(null);
      setPasswordChangeError(null);
      setWorkspaceReset(0);
    } catch (error) {
      setLoginError(loginErrorView(error));
    } finally {
      setIsLoggingIn(false);
    }
  };

  const logout = async () => {
    const historyCleared = clearAccountAssistantHistory();
    const controller = new AbortController();
    const timeout = setTimeout(() => controller.abort(), 3000);
    let sessionRevoked = false;
    try {
      sessionRevoked = await clientRef.current.logoutCurrentSession({ signal: controller.signal });
    } finally {
      clearTimeout(timeout);
    }
    window.history.replaceState(null, '', '#/overview');
    setLoginError(null);
    setSiteSwitchError(null);
    setSessionNotice([
      ["Đã đăng xuất."],
      [sessionRevoked ? "Phiên đã được thu hồi trên máy chủ." : "Máy chủ chưa xác nhận thu hồi phiên. Hãy đăng xuất lại khi có kết nối."],
      ...(!historyCleared ? [["Không xóa được lịch sử GreenAssistant. Hãy xóa dữ liệu trang web trong cài đặt trình duyệt."]] : []),
    ]);
    setAccount(null);
  };

  const changePassword = async ({ currentPassword, newPassword }) => {
    setIsChangingPassword(true);
    setPasswordChangeError(null);
    try {
      await clientRef.current.changePassword(currentPassword, newPassword);
      const historyCleared = clearAccountAssistantHistory();
      window.history.replaceState(null, '', '#/overview');
      setLoginError(null);
      setAccount(null);
      setSessionNotice([
        ["Mật khẩu đã được đổi. Hãy đăng nhập lại bằng mật khẩu mới."],
        ...(!historyCleared ? [["Không xóa được lịch sử GreenAssistant. Hãy xóa dữ liệu trang web trong cài đặt trình duyệt."]] : []),
      ]);
    } catch (error) {
      setPasswordChangeError({
        message: error?.message || 'Không thể đổi mật khẩu. Hãy thử lại.',
        correlationId: error?.correlationId || '',
      });
    } finally {
      setIsChangingPassword(false);
    }
  };

  const switchSite = async siteId => {
    if (!account || !siteId || siteId === account.activeSiteId || isSwitchingSite) return;
    setIsSwitchingSite(true);
    setSiteSwitchError(null);
    try {
      const user = await clientRef.current.switchSite(siteId);
      setAccount(createAuthenticatedAccount(user));
    } catch (error) {
      if (error?.name !== 'AbortError') {
        setSiteSwitchError(siteSwitchErrorView(error));
        // Requests from the previous revision were discarded; remount to reload the retained site.
        setWorkspaceReset(value => value + 1);
      }
    } finally {
      setIsSwitchingSite(false);
    }
  };

  if (!account) return <StaffLogin client={clientRef.current} onLogin={login} notice={sessionNotice.map(([key, ...args]) => phrase(key, ...args)).join(" ")} error={loginError} isLoading={isLoggingIn} />;
  if (account.mustChangePassword) return <PasswordChange username={account.username} onChangePassword={changePassword}
    onLogout={logout} error={passwordChangeError} isLoading={isChangingPassword} />;
  if (account.isResident) return <LazySection resetKey={account.workspaceKey} fallback={<p role="status">{copyText("Đang mở cổng cư dân…")}</p>}><ResidentPortalView key={`${account.workspaceKey}:${workspaceReset}`} onChangePassword={changePassword} passwordChangeError={passwordChangeError} onLogoutAll={() => { clearAccountAssistantHistory(); setAccount(null); setSessionNotice([["Đã thu hồi tất cả phiên. Hãy đăng nhập lại."]]); }} account={account} client={clientRef.current}
    onLogout={logout} onSwitchSite={switchSite} isSwitchingSite={isSwitchingSite} siteSwitchError={siteSwitchError} /></LazySection>;
  if (account.isMerchant) return <LazySection resetKey={account.workspaceKey} fallback={<p role="status">{copyText("Đang mở cổng đơn vị kinh doanh…")}</p>}><MerchantPortalView key={`${account.workspaceKey}:${workspaceReset}`} onChangePassword={changePassword} passwordChangeError={passwordChangeError} onLogoutAll={() => { clearAccountAssistantHistory(); setAccount(null); setSessionNotice([["Đã thu hồi tất cả phiên. Hãy đăng nhập lại."]]); }} account={account} client={clientRef.current}
    onLogout={logout} onSwitchSite={switchSite} isSwitchingSite={isSwitchingSite} siteSwitchError={siteSwitchError} /></LazySection>;
  if (account.isStaff) return <StaffWorkspace onChangePassword={changePassword} passwordChangeError={passwordChangeError} onLogoutAll={() => { clearAccountAssistantHistory(); setAccount(null); setSessionNotice([["Phiên đã được thu hồi. Hãy đăng nhập lại."]]); }} key={`${account.workspaceKey}:${workspaceReset}`} account={account} client={clientRef.current}
    onLogout={logout} onSwitchSite={switchSite} isSwitchingSite={isSwitchingSite} siteSwitchError={siteSwitchError} />;
  return <main className="desktop-page" role="alert"><section className="surface empty-state"><ShieldCheck size={38} aria-hidden="true" /><h1>{copyText("Tài khoản chưa có phạm vi cổng hợp lệ")}</h1><p>{copyText("Liên hệ Ban quản lý để kiểm tra lại phân quyền tài khoản của bạn.")}</p><button type="button" className="button-primary" onClick={logout}>{copyText("Đăng xuất")}</button></section></main>;
}

function StaffWorkspace({ account, client, onLogout, onSwitchSite, isSwitchingSite, siteSwitchError, onChangePassword, onLogoutAll, passwordChangeError }) {
  const { language } = usePreferences();
  const availableNav = useMemo(() => getAllowedNav(account), [account]);
  const [{ tab: currentTab, section: entrySection }, setRoute] = useState(routeFromLocation);
  const [overviewRole, setOverviewRole] = useState(null);
  const [overviewViewState, setOverviewViewState] = useState({
    period: 7,
    openQueueByScope: {},
    onlyPendingByScope: {},
    buildingByScope: {},
    pagingByScope: {},
  });
  const [financeSourcesFilters, setFinanceSourcesFilters] = useState({
    unitId: '',
    status: 'ALL',
    query: '',
  });
  const [financeOpenedFromOverview, setFinanceOpenedFromOverview] = useState(false);
  const [overviewRequestRevision, setOverviewRequestRevision] = useState(0);
  const [workflowRevision, setWorkflowRevision] = useState(0);
  const [collapsed, setCollapsed] = useState(false);
  const [searchOpen, setSearchOpen] = useState(false);
  const [selectedTask, setSelectedTask] = useState(null);
  const [calendarOrder, setCalendarOrder] = useState(null);
  const [calendarRevision, setCalendarRevision] = useState(0);
  const [filters, setFilters] = useState({ query: '', status: 'all', department: 'all', sort: 'asc' });
  const [page, setPage] = useState(1);
  const pageSize = 20;
  const [retryKey, setRetryKey] = useState(0);
  const shouldLoadRequests = account.canViewServiceRequests && (currentTab === 'tasks' || searchOpen);
  const [requestState, setRequestState] = useState(() => ({
    items: [],
    total: 0,
    statusCounts: {},
    loading: Boolean(account.canViewServiceRequests && currentTab === 'tasks'),
    error: null,
  }));
  const [unreadCount, setUnreadCount] = useState(0);
  const [notificationRevision, setNotificationRevision] = useState(0);
  const [supportCount, setSupportCount] = useState(0);
  const [supportRefreshRevision, setSupportRefreshRevision] = useState(0);
  const [dashboardAsOf, setDashboardAsOf] = useState(() => new Date().toISOString());
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [toast, setToast] = useState({ message: '', type: 'success', id: 0 });
  const [createRequestOpen, setCreateRequestOpen] = useState(false);
  const [createRequestDraft, setCreateRequestDraft] = useState(null);
  const mainRef = useRef(null);
  const positions = useRef({});

  const tasks = useMemo(() => requestState.items.map(item => ({
    ...item, status: copyText(item.status), priorityLabel: copyText(item.priorityLabel),
    location: [item.building, item.unitNumber ? phrase("Căn {0}", item.unitNumber) : copyText("Khu vực chung")].join(" · "),
    deadline: item.deadlineOrder === Number.MAX_SAFE_INTEGER ? copyText('Không xác định') : formatRequestDate(item.deadlineOrder),
    createdAt: item.createdAtOrder ? formatRequestDate(item.createdAtOrder) : copyText('Không xác định'),
  })), [requestState.items, language]);
  const showToast = useCallback((message, type = 'success') => setToast({ message, type, id: Date.now() }), []);

  useEffect(() => {
    if (!account.canViewServiceRequests) {
      setRequestState({ items: [], total: 0, statusCounts: {}, loading: false, error: null });
      return undefined;
    }
    if (!shouldLoadRequests) return undefined;
    const controller = new AbortController();
    setRequestState(previous => ({ ...previous, loading: true, error: null }));
    client.listServiceRequests({
      status: filters.status === 'all' ? undefined : filters.status,
      department: filters.department === 'all' ? undefined : filters.department,
      page,
      page_size: pageSize,
      signal: controller.signal,
    }).then(result => {
      setRequestState(previous => ({
        items: result.items.map(item => mapServiceRequest(item)),
        total: result.total,
        statusCounts: result.status_counts
          ? { ...result.status_counts }
          : { ...previous.statusCounts, [filters.status]: result.total },
        loading: false,
        error: null,
      }));
    }).catch(error => {
      if (error?.name !== 'AbortError') setRequestState(previous => ({ ...previous, loading: false, error }));
    });
    return () => controller.abort();
  }, [account.canViewServiceRequests, shouldLoadRequests, client, filters.status, filters.department, page, retryKey]);

  useEffect(() => {
    if (!toast.message) return undefined;
    const timer = setTimeout(() => setToast(previous => ({ ...previous, message: '' })), 5000);
    return () => clearTimeout(timer);
  }, [toast.id, toast.message]);

  useEffect(() => {
    if (!client?.listNotifications || (currentTab === 'notifications' && entrySection !== 'report')) return undefined;
    const controller = new AbortController();
    client.listNotifications({
      includeRead: false,
      signal: controller.signal,
    })
      .then(result => {
        setUnreadCount(result.items.length);
      })
      .catch(() => {});
    return () => controller.abort();
  }, [client, account.workspaceKey, currentTab, entrySection, notificationRevision]);

  const changeTab = useCallback((id, section = '') => {
    const nextTab = getStaffTabFromHash(`#/${id}`);
    if (nextTab !== 'finance') setFinanceOpenedFromOverview(false);
    if (nextTab === currentTab && section === entrySection) return;
    positions.current[currentTab] = mainRef.current?.scrollTop || 0;
    window.history.pushState(null, '', `#/${nextTab}${section ? '/' + section : ''}`);
    setRoute({ tab: nextTab, section });
  }, [currentTab, entrySection]);

  useRealtimeChannel(client, {
    enabled: Boolean(client?.listNotifications),
    onEvent: event => {
      if (event?.kind === 'notification') {
        setNotificationRevision(value => value + 1);
        showBrowserNotification({
          accountKey: account.workspaceKey || account.accountId,
          title: copyText(
            event.action === 'REPAIR_APPOINTMENT_REMINDER_STAFF'
              ? 'Nhắc lịch hẹn sửa chữa sắp tới'
              : 'Thông báo mới trên GreenCity',
          ),
          body: copyText('Nhấn để mở hộp thư thông báo.'),
          tag: `staff-notice:${event.action || 'general'}`,
          onClick: () => changeTab('notifications'),
        });
      }
    },
  });

  const navigateFromOverview = useCallback((id, section = '') => {
    const nextTab = getStaffTabFromHash(`#/${id}`);
    setFinanceOpenedFromOverview(nextTab === 'finance');
    changeTab(id, section);
  }, [changeTab]);

  useEffect(() => {
    const hash = `#/${currentTab}${entrySection ? '/' + entrySection : ''}`;
    if (window.location.hash !== hash) window.history.replaceState(null, '', hash);
    mainRef.current?.focus({ preventScroll: true });
    if (mainRef.current) mainRef.current.scrollTop = entrySection ? 0 : positions.current[currentTab] || 0;
  }, [currentTab, entrySection]);

  useEffect(() => {
    const onLocationChange = () => {
      const next = routeFromLocation();
      const hash = `#/${next.tab}${next.section ? '/' + next.section : ''}`;
      if (window.location.hash !== hash) window.history.replaceState(null, '', hash);
      setRoute(next);
    };
    const onKeyDown = event => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 'k' && !document.querySelector('dialog[open]')) {
        event.preventDefault();
        setSearchOpen(true);
      }
    };
    window.addEventListener('popstate', onLocationChange);
    window.addEventListener('hashchange', onLocationChange);
    window.addEventListener('keydown', onKeyDown);
    return () => {
      window.removeEventListener('popstate', onLocationChange);
      window.removeEventListener('hashchange', onLocationChange);
      window.removeEventListener('keydown', onKeyDown);
    };
  }, []);

  const updateFilters = next => {
    if (next.status !== filters.status || next.department !== filters.department) setPage(1);
    setFilters(next);
  };
  const filterFromDashboard = status => {
    setPage(1);
    setFilters({ query: '', status, department: 'all', sort: 'asc' });
    changeTab('tasks');
  };
  const closeTask = () => {
    if (selectedTask?.fromOverview) setOverviewRequestRevision(value => value + 1);
    setWorkflowRevision(value => value + 1);
    setSelectedTask(null);
  };
  const handleServiceRequestCreated = created => {
    setCreateRequestOpen(false);
    setCreateRequestDraft(null);
    setPage(1);
    setFilters(previous => ({ ...previous, status: 'all' }));
    setRequestState(previous => ({ ...previous, statusCounts: {} }));
    setRetryKey(value => value + 1);
    if (created.linkedFromChat) {
      setSupportRefreshRevision(value => value + 1);
      const count = created.linkedFromChat.transferred_count || 0;
      showToast(
        count > 0
          ? phrase('Đã tạo yêu cầu {0} và chuyển {1} ảnh từ trò chuyện.', created.code, count)
          : phrase('Đã tạo và liên kết yêu cầu {0} vào cuộc trò chuyện.', created.code),
      );
      return;
    }
    showToast(`Đã tạo yêu cầu ${created.code}.`);
  };
  const activeName = currentTab === 'executive-report' ? 'Báo cáo điều hành' : navItems.find(item => item.id === currentTab)?.label || 'Tổng quan';
  useEffect(() => { document.title = `${copyText(activeName)} · GreenCity`; }, [activeName, language]);
  const allowed = canViewTab(account, currentTab);
  const mountSupportHost = allowed
    ? (account.roles.includes('cskh') || currentTab === 'support-chat')
    : account.roles.includes('cskh');
  return <>
    <a className="skip-link" href="#main-content" onClick={event => { event.preventDefault(); mainRef.current?.focus(); }}>{copyText("Đến nội dung chính")}</a>
    <div className="desktop-shell">
      <Sidebar currentTab={currentTab} setCurrentTab={id => { setFinanceOpenedFromOverview(false); changeTab(id, id === 'notifications' && currentTab === 'executive-report' ? 'report' : ''); }} navItems={availableNav} collapsed={collapsed} setCollapsed={setCollapsed}
        activeSite={account.site} activeSiteId={account.activeSiteId} allowedSites={account.allowedSites}
        onSwitchSite={onSwitchSite} isSwitchingSite={isSwitchingSite} siteSwitchError={siteSwitchError}
        taskCount={requestState.statusCounts.all ?? requestState.total} unreadCount={unreadCount} supportCount={supportCount} account={account} onLogout={() => setLogoutOpen(true)} />
      <div className="desktop-content">
        <Header onSearch={() => setSearchOpen(true)} onNotifications={() => changeTab('notifications')} unreadCount={unreadCount} activeBreadcrumb={allowed ? activeName : 'Ngoài phạm vi'} roleLabel={account.label} />
        <main id="main-content" ref={mainRef} tabIndex={-1} className={`desktop-main${currentTab === 'support-chat' ? ' support-staff-main' : ''}`}>
          {mountSupportHost && (
            <LazySection
              resetKey={`support-host:${account.workspaceKey}`}
              fallback={allowed && currentTab === 'support-chat' ? <div className="desktop-page" role="status">{copyText("Đang tải màn hình…")}</div> : null}
            >
              <StaffSupportHost
                key={account.workspaceKey}
                client={client}
                accountKey={account.workspaceKey || account.accountId}
                isActiveTab={Boolean(allowed && currentTab === 'support-chat')}
                refreshRevision={supportRefreshRevision}
                onSupportCountChange={setSupportCount}
                onJumpToSupport={() => changeTab('support-chat')}
                onOpenUnit360={canViewTab(account, 'residents') ? targetUnitId => changeTab('residents', targetUnitId) : undefined}
                onOpenServiceRequest={account.canViewServiceRequests ? linked => setSelectedTask({
                  recordId: linked.id,
                  id: linked.code,
                  priority: linked.priority,
                }) : undefined}
                onCreateServiceRequest={account.canCreateServiceRequests ? draft => {
                  setCreateRequestDraft(draft);
                  setCreateRequestOpen(true);
                } : undefined}
              />
            </LazySection>
          )}
          {allowed ? (currentTab !== 'support-chat' && <LazySection resetKey={`${account.workspaceKey}:${currentTab}:${entrySection}`} fallback={<div className="desktop-page" role="status">{copyText("Đang tải màn hình…")}</div>}>
            {currentTab === 'settings' && <><StateForAccount error={passwordChangeError} /><SettingsPanel client={client} onChangePassword={onChangePassword} onLogoutAll={onLogoutAll} /></>}
            {currentTab === 'workforce' && <><StaffProvisioningPanel key={entrySection} client={client} initiallyOpen={entrySection === 'provisioning'} /><MyWorkPanel client={client} /></>}
            {currentTab === 'overview' && <StaffOverview account={account} client={client} selectedRole={overviewRole}
              onRoleChange={setOverviewRole} onNavigate={navigateFromOverview} onFilterTasks={filterFromDashboard}
              viewState={overviewViewState} onViewStateChange={setOverviewViewState}
              requestRevision={overviewRequestRevision} onOpenRequest={item => setSelectedTask({
                recordId: item.target_id, id: item.reference, priority: item.priority, fromOverview: true,
              })} />}
            {currentTab === 'executive-report' && <ExecutiveDashboardView account={account} client={client} onToast={showToast} onNavigate={changeTab}
              onOpenRequest={setSelectedTask}
              initialAsOf={dashboardAsOf} onAsOfChange={setDashboardAsOf} />}
            {currentTab === 'schedule' && <StaffCalendar key={account.workspaceKey} client={client}
              onOpenWorkOrder={setCalendarOrder} onOpenRequest={setSelectedTask} workRevision={calendarRevision} />}
            {currentTab === 'tasks' && <TasksDesktopView tasks={tasks} filters={filters} onFiltersChange={updateFilters} onSelectTask={setSelectedTask} loading={requestState.loading} error={requestState.error} onRetry={() => setRetryKey(value => value + 1)} pagination={{ page, pageSize, total: requestState.total }} statusCounts={requestState.statusCounts} onPageChange={setPage} canCreate={account.canCreateServiceRequests} onCreate={() => { setCreateRequestDraft(null); setCreateRequestOpen(true); }} client={client} workflowRevision={workflowRevision} showDepartmentFilter={account.roles.some(role => ['director', 'cskh'].includes(role))} />}
            {currentTab === 'maintenance' && <MaintenanceDesktopView key={entrySection} initialRecordId={entrySection} account={account} client={client} />}
            {currentTab === 'cleaning' && <CleaningDesktopView key={entrySection} account={account} client={client} onToast={showToast} initialRecordId={entrySection} />}
            {currentTab === 'security' && <SecurityDesktopView key={entrySection} account={account} client={client} onToast={showToast} initialRecordId={entrySection} />}
            {currentTab === 'parcels' && <ParcelDeskView key={entrySection} initialRecordId={entrySection} account={account} client={client} onToast={showToast} />}
            {currentTab === 'commercial' && <CommercialDesktopView key={entrySection} initialSection={entrySection} account={account} client={client} onToast={showToast} />}
            {currentTab === 'finance' && <FinanceWorkspace key={entrySection} initialSection={entrySection} account={account} client={client} onToast={showToast} onNavigate={changeTab}
              sourcesFilters={financeSourcesFilters} onSourcesFiltersChange={setFinanceSourcesFilters}
              onBackToOverview={financeOpenedFromOverview ? () => changeTab('overview') : undefined}
              onDataMutated={() => setOverviewRequestRevision(value => value + 1)} />}
            {currentTab === 'imports' && <ImportRunsView account={account} client={client} />}
            {currentTab === 'portal' && <PortalManagementView key={entrySection} initialSection={entrySection} account={account} client={client} />}
            {currentTab === 'assistant' && <GroundedAssistantWorkspace client={client} roles={account.roles} />}
            {currentTab === 'residents' && <Unit360View key={entrySection} initialUnitId={entrySection} client={client} account={account} />}
            {currentTab === 'notifications' && <NotificationsDesktopView key={entrySection} account={account} client={client} onToast={showToast}
              workflowRevision={workflowRevision}
              onUnreadChange={entrySection === 'report' ? undefined : setUnreadCount}
              asOf={account.canViewExecutiveDashboard && entrySection === 'report' ? dashboardAsOf : undefined}
              onShowLive={() => changeTab('notifications')}
              onOpenFinanceNotice={(section, id) => { if (account.canViewBilling) changeTab('finance', `${section}:${id}`); }} onOpen={item => {
              const taskId = item.taskId || item.template_snapshot?.task_id;
              if (taskId) {
                const matched = tasks.find(t => t.id === taskId || t.recordId === taskId);
                if (matched) setSelectedTask(matched);
                else if (account.canViewServiceRequests) setSelectedTask({ recordId: taskId, id: item.template_snapshot?.code || taskId });
              }
            }} />}
          </LazySection>) : <div className="desktop-page"><section className="surface empty-state"><ShieldCheck size={38} aria-hidden="true" /><h1>{copyText("Không có quyền xem phân hệ này")}</h1><p>{copyText("Bạn có thể mở các mục được cấp quyền trong thanh điều hướng.")}</p><button className="button-primary" onClick={() => changeTab('overview')}>{copyText("Về không gian của tôi")}</button></section></div>}
        </main>
        <footer className="desktop-statusbar"><span>{phrase("{0} · Phiên xác thực", copyText(account.site))}</span><span>{copyText("Ctrl K · Tìm trong trang dữ liệu hiện tại")}</span></footer>
      </div>
    </div>
    {searchOpen && <LazySection resetKey="search" fallback={null}><SearchDialog navItems={account.canViewExecutiveDashboard ? [...availableNav, { id: 'executive-report', label: 'Báo cáo điều hành', icon: 'LayoutDashboard' }] : availableNav} tasks={tasks} open={searchOpen} onClose={() => setSearchOpen(false)} onNavigate={changeTab} onSelectTask={setSelectedTask} /></LazySection>}
    {calendarOrder && <LazySection resetKey={calendarOrder} fallback={null}><WorkOrderDetailDialog id={calendarOrder} key={calendarOrder} client={client} account={account}
      onClose={() => setCalendarOrder(null)} onChange={() => setCalendarRevision(value => value + 1)} /></LazySection>}
    <Dialog open={Boolean(selectedTask)} onClose={closeTask} extraWide title={selectedTask?.id || copyText("Chi tiết yêu cầu")}>
      {selectedTask && <LazySection resetKey={selectedTask.recordId} fallback={<div className="dialog-body" role="status">{copyText("Đang tải hồ sơ công việc…")}</div>}><WorkOrderWorkspace key={selectedTask.recordId} account={account} client={client} selectedTask={selectedTask} /></LazySection>}
      <div className="dialog-actions"><button className="button-secondary" onClick={closeTask}>{copyText("Đóng chi tiết")}</button></div>
    </Dialog>
    <Dialog open={logoutOpen} onClose={() => setLogoutOpen(false)} title={copyText("Đăng xuất GreenCity?")}><div className="dialog-body"><p>{copyText("Khi đăng xuất, ứng dụng sẽ thử xóa lịch sử GreenAssistant của tài khoản trên thiết bị này.")}</p></div><div className="dialog-actions"><button className="button-secondary" onClick={() => setLogoutOpen(false)}>{copyText("Ở lại")}</button><button className="button-danger" onClick={onLogout}>{copyText("Đăng xuất")}</button></div></Dialog>
    <Dialog open={createRequestOpen} onClose={() => { setCreateRequestOpen(false); setCreateRequestDraft(null); }} title={copyText("Tạo yêu cầu dịch vụ")} busy={false} wide initialFocusId="service-request-building">
      {createRequestOpen && <LazySection resetKey={`create-request:${createRequestDraft?.sourceChatId || ''}:${createRequestDraft?.unitId || ''}`} fallback={<div className="dialog-body" role="status">{copyText("Đang tải màn hình…")}</div>}><CreateServiceRequestForm client={client} initialValues={createRequestDraft} onCreated={handleServiceRequestCreated} onClose={() => { setCreateRequestOpen(false); setCreateRequestDraft(null); }} /></LazySection>}
    </Dialog>
    <Toast message={copyText(toast.message)} type={toast.type} onClose={() => setToast(previous => ({ ...previous, message: '' }))} />
    <GreenAssistantLauncher accountId={account.accountId} client={client} onOpenTab={tabId => { if (canViewTab(account, tabId)) changeTab(tabId); }} historyKey={`${ASSISTANT_STORAGE_KEY}:${account.workspaceKey}`} suggestions={account.canViewBilling && !account.canViewServiceRequests ? ['Đối soát khoản thu chưa gắn', 'Hướng dẫn xem thông báo'] : account.canViewCleaning && !account.canViewServiceRequests ? ['Ca vệ sinh của tôi', 'Hướng dẫn xem thông báo'] : account.canViewSecurity && !account.canViewServiceRequests ? ['Ca trực của tôi', 'Hướng dẫn xem thông báo'] : account.roles.includes('admin') && !account.canViewServiceRequests ? ['Duyệt hồ sơ nhân sự', 'Hướng dẫn xem thông báo'] : ['Xem công việc quá hạn', 'Hướng dẫn xem thông báo']} />
  </>;
}

function StateForAccount({ error }) { return error ? <p role="alert">{errorMessage(error)}</p> : null; }
