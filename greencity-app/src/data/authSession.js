import { navItems } from './navigation.js';

export const INTERNAL_STAFF_ROLES = new Set([
  'admin',
  'director',
  'commercial_manager',
  'accountant',
  'cskh',
  'technical_lead',
  'technician',
  'cleaning',
  'security',
]);

const SERVICE_REQUEST_ROLES = new Set([
  'director', 'cskh', 'technical_lead', 'technician',
]);

const UNIT_360_ROLES = new Set([
  'admin', 'director', 'accountant', 'cskh', 'technical_lead', 'security',
]);

const COMMERCIAL_WORKSPACE_ROLES = new Set([
  'director', 'commercial_manager', 'accountant', 'technical_lead', 'cskh', 'security', 'cleaning',
]);

const CLEANING_ROLES = new Set(['director', 'cleaning']);
const CLEANING_MANAGER_ROLES = new Set(['director']);
const SECURITY_ROLES = new Set(['director', 'security']);
const SECURITY_MANAGER_ROLES = new Set(['director']);
const PARCEL_ROLES = new Set(['director', 'cskh', 'security']);
const BILLING_ROLES = new Set(['director', 'accountant']);
const OUTBOX_ROLES = new Set(['admin', 'director']);
const EXECUTIVE_ROLES = new Set(['admin', 'director']);
const AUDIT_ROLES = new Set(['admin', 'director', 'accountant']);
const IMPORT_ROLES = new Set(['admin', 'director', 'cskh']);
const MAINTENANCE_ROLES = new Set(['director', 'technical_lead', 'technician']);
const PORTAL_UI_ROLES = new Set(['admin', 'director', 'cskh']);
const STAFF_WORKSPACE_TABS = new Set([
  'settings', 'workforce', 'overview', 'executive-report', 'schedule', 'tasks', 'maintenance', 'cleaning', 'security', 'parcels', 'residents', 'commercial', 'finance', 'imports', 'notifications', 'portal', 'assistant', 'support-chat',
]);

const ROLE_POLICIES = {
  admin: { label: 'Quản trị hệ thống', title: 'Quản trị hệ thống và tài khoản', summary: 'Quản lý tài khoản, phân quyền, nội quy và cấu hình hệ thống.' },
  director: { label: 'Giám đốc', title: 'Tổng quan điều hành', summary: 'Theo dõi vận hành, tài chính, khai thác thương mại và chất lượng dịch vụ trong phạm vi điều hành.' },
  commercial_manager: { label: 'Phòng Kinh doanh', title: 'Khai thác mặt bằng & cơ sở kinh doanh', summary: 'Tiếp nhận đăng ký hộ kinh doanh, cấp mã mời tại quầy, thẩm định giấy phép và quản lý mặt bằng thương mại.' },
  accountant: { label: 'Kế toán', title: 'Tài chính và công nợ', summary: 'Quản lý thu phí, đối soát khoản thu, tiền cọc thi công và công nợ trong phạm vi được phân quyền.' },
  cskh: { label: 'CSKH', title: 'Tiếp nhận & chăm sóc cư dân', summary: 'Theo dõi yêu cầu tại các tòa nhà được phân quyền.' },
  technical_lead: { label: 'Trưởng kỹ thuật', title: 'Điều phối yêu cầu kỹ thuật', summary: 'Thẩm định MEP/PCCC và điều phối yêu cầu kỹ thuật tại các tòa nhà được phân quyền.' },
  technician: { label: 'Kỹ thuật viên', title: 'Yêu cầu liên quan công việc của tôi', summary: 'Chỉ đọc yêu cầu có công việc được giao cho bạn.' },
  cleaning: { label: 'Vệ sinh', title: 'Ca vệ sinh của tôi', summary: 'Thực hiện checklist cho các khu vực được máy chủ phân công.' },
  security: { label: 'An ninh', title: 'Ca trực và tuần tra của tôi', summary: 'Ghi nhận tuần tra, kiểm soát thẻ cửa hàng, nhà thầu và sự cố trong ca được phân công.' },
  resident: { label: 'Cư dân', title: 'Cổng cư dân GreenCity', summary: 'Theo dõi yêu cầu, công nợ, tiện ích đề xuất và thông báo của các căn hộ được máy chủ xác nhận.' },
  merchant: { label: 'Đơn vị kinh doanh', title: 'Cổng Đơn vị kinh doanh GreenCity', summary: 'Quản lý hồ sơ cơ sở, giấy phép chuyên ngành, thi công fit-out, thẻ nhân sự và công nợ mặt bằng.' },
};

const initialsFor = name => String(name || '').trim().split(/\s+/).filter(Boolean).slice(-2).map(part => part[0]).join('').toUpperCase() || 'GC';

export const canAccessServiceRequests = value => (value?.roles || []).some(role => SERVICE_REQUEST_ROLES.has(role));
export const canAccessUnit360 = value => (value?.roles || []).some(role => UNIT_360_ROLES.has(role));
export const canAccessCommercialWorkspace = value => (value?.roles || []).some(role => COMMERCIAL_WORKSPACE_ROLES.has(role));
export const canAccessCleaning = value => (value?.roles || []).some(role => CLEANING_ROLES.has(role));
export const canManageCleaning = value => (value?.roles || []).some(role => CLEANING_MANAGER_ROLES.has(role));
export const canAccessSecurity = value => (value?.roles || []).some(role => SECURITY_ROLES.has(role));
export const canManageSecurity = value => (value?.roles || []).some(role => SECURITY_MANAGER_ROLES.has(role));
export const canAccessParcel = value => (value?.roles || []).some(role => PARCEL_ROLES.has(role));
export const canAccessBilling = value => (value?.roles || []).some(role => BILLING_ROLES.has(role));
export const canManageOutbox = value => (value?.roles || []).some(role => OUTBOX_ROLES.has(role));
export const canAccessExecutiveDashboard = value => (value?.roles || []).some(role => EXECUTIVE_ROLES.has(role));
export const canAccessAuditEvents = value => (value?.roles || []).some(role => AUDIT_ROLES.has(role));
export const canCreateServiceRequests = value => (value?.roles || []).includes('cskh');
export const getWorkspaceKey = account => `${account?.accountId || 'anonymous'}:${account?.activeSiteId || 'no-site'}`;
export const getStaffTabFromHash = hash => {
  const [id] = String(hash || '').replace(/^#\/?/, '').split('/');
  return STAFF_WORKSPACE_TABS.has(id) ? id : 'overview';
};

export function createAuthenticatedAccount(user) {
  const roles = [...new Set((user?.roles || []).filter(role => typeof role === 'string'))];
  const hasMerchant = roles.includes('merchant');
  const hasInternalStaff = roles.some(role => INTERNAL_STAFF_ROLES.has(role));
  const isMerchant = hasMerchant && roles.every(role => role === 'merchant');
  const hasInvalidMerchantMix = hasMerchant && !isMerchant;
  const isResident = !hasMerchant && !hasInternalStaff && roles.length > 0 && roles.every(role => role === 'resident');
  const isStaff = !hasMerchant && hasInternalStaff && roles.every(role => INTERNAL_STAFF_ROLES.has(role) || role === 'resident');
  const policies = hasInvalidMerchantMix ? [] : roles.map(role => ROLE_POLICIES[role]).filter(Boolean);
  const primary = policies[0] || { label: 'Nhân viên', title: 'Không gian làm việc', summary: 'Quyền hiển thị được lấy từ hồ sơ máy chủ.' };
  const activeSite = (user?.allowed_sites || []).find(site => site.id === user.active_site_id) || null;
  const allowedSites = (user?.allowed_sites || []).map(site => ({ id: site.id, code: site.code, name: site.name }));
  const canListRequests = !hasInvalidMerchantMix && roles.some(role => SERVICE_REQUEST_ROLES.has(role));
  const canViewUnits = !hasInvalidMerchantMix && roles.some(role => UNIT_360_ROLES.has(role));
  const canViewCommercial = !hasInvalidMerchantMix && roles.some(role => COMMERCIAL_WORKSPACE_ROLES.has(role));
  const canViewCleaning = !hasInvalidMerchantMix && roles.some(role => CLEANING_ROLES.has(role));
  const canManageCleaningTasks = !hasInvalidMerchantMix && roles.some(role => CLEANING_MANAGER_ROLES.has(role));
  const canViewSecurity = !hasInvalidMerchantMix && roles.some(role => SECURITY_ROLES.has(role));
  const canManageSecurityShifts = !hasInvalidMerchantMix && roles.some(role => SECURITY_MANAGER_ROLES.has(role));
  const canViewParcels = !hasInvalidMerchantMix && roles.some(role => PARCEL_ROLES.has(role));
  const canViewBilling = !hasInvalidMerchantMix && roles.some(role => BILLING_ROLES.has(role));
  const canImportUnits = !hasInvalidMerchantMix && roles.some(role => IMPORT_ROLES.has(role));
  const canViewMaintenance = !hasInvalidMerchantMix && roles.some(role => MAINTENANCE_ROLES.has(role));
  const canManageOutboxEvents = !hasInvalidMerchantMix && roles.some(role => OUTBOX_ROLES.has(role));
  const canViewExecutive = !hasInvalidMerchantMix && roles.some(role => EXECUTIVE_ROLES.has(role));
  const canViewAudit = !hasInvalidMerchantMix && roles.some(role => AUDIT_ROLES.has(role));
  const canCreateRequests = !hasInvalidMerchantMix && roles.includes('cskh');
  const canViewPortal = !hasInvalidMerchantMix && roles.some(role => PORTAL_UI_ROLES.has(role));
  const menu = hasInvalidMerchantMix ? [] : ['overview'];
  if (!hasInvalidMerchantMix) {
    if (canListRequests) menu.push('tasks');
    if (canViewMaintenance) menu.push('maintenance');
    if (canViewCleaning) menu.push('cleaning');
    if (canViewSecurity) menu.push('security');
    if (canViewParcels) menu.push('parcels');
    if (canViewCommercial) menu.push('commercial');
    if (canViewBilling) menu.push('finance');
    if (canViewUnits) menu.push('residents');
    if (canImportUnits) menu.push('imports');
    if (canViewPortal) menu.push('portal');
    if (roles.some(r => ['cskh', 'director', 'admin'].includes(r))) menu.push('support-chat');
    if (roles.some(r => INTERNAL_STAFF_ROLES.has(r))) menu.push('assistant');
    if (roles.some(r => INTERNAL_STAFF_ROLES.has(r))) menu.push('workforce', 'schedule');
    if (policies.length) menu.push('settings');
    menu.push('notifications');
  }
  const roleLabel = policies.length ? policies.map(policy => policy.label).join(' · ') : primary.label;

  const account = {
    accountId: user.account_id,
    activeSiteId: user.active_site_id,
    mustChangePassword: user.must_change_password === true,
    allowedSites,
    id: roles[0] || 'staff',
    username: user.username,
    name: user.full_name,
    initials: initialsFor(user.full_name),
    roles,
    label: roleLabel,
    title: primary.title,
    summary: primary.summary,
    site: activeSite?.name || 'Chưa có site đang hoạt động',
    menu,
    primary: canListRequests ? 'tasks' : canViewCommercial && roles.includes('commercial_manager') ? 'commercial' : canViewBilling ? 'finance' : canViewCleaning ? 'cleaning' : canViewSecurity ? 'security' : canViewPortal ? 'portal' : canViewUnits ? 'residents' : 'notifications',
    primaryLabel: canListRequests ? 'Mở danh sách yêu cầu' : canViewCommercial && roles.includes('commercial_manager') ? 'Mở kinh doanh & mặt bằng' : canViewBilling ? 'Mở tài chính & công nợ' : canViewCleaning ? 'Mở ca vệ sinh' : canViewSecurity ? 'Mở ca trực an ninh' : canViewPortal ? 'Mở quản trị hệ thống' : canViewUnits ? 'Tra cứu căn hộ 360°' : 'Xem thông báo phiên',
    canViewServiceRequests: canListRequests,
    canCreateServiceRequests: canCreateRequests,
    canViewUnit360: canViewUnits,
    canViewCommercial,
    canViewCleaning,
    canManageCleaning: canManageCleaningTasks,
    canViewSecurity,
    canManageSecurity: canManageSecurityShifts,
    canViewParcels,
    canViewBilling,
    canImportUnits,
    canViewMaintenance,
    canManageOutbox: canManageOutboxEvents,
    canViewExecutiveDashboard: canViewExecutive,
    canViewAuditEvents: canViewAudit,
    isResident,
    isMerchant,
    isStaff,
    residentPersonId: user.resident_person_id || null,
    residentUnitIds: Array.isArray(user.resident_unit_ids) ? [...user.resident_unit_ids] : [],
    allowed: canListRequests
      ? ['Theo dõi và xử lý yêu cầu dịch vụ theo phạm vi phụ trách', ...(canViewUnits ? ['Tra cứu thông tin căn hộ và cư dân theo quyền được cấp'] : []), ...(canViewCleaning ? ['Xem và thực hiện các ca vệ sinh được phân công'] : []), ...(canViewBilling ? ['Thiết lập biểu phí, hóa đơn và theo dõi công nợ'] : []), 'Lọc trạng thái và tìm kiếm nhanh danh sách công việc']
      : roles.includes('commercial_manager')
        ? ['Tiếp nhận đăng ký hộ kinh doanh, cấp mã mời tại quầy, thẩm định giấy phép và quản lý mặt bằng thương mại']
      : canViewBilling
        ? ['Thiết lập biểu phí, đối soát khoản thu và quản lý công nợ trong phạm vi được phân quyền', ...(canViewUnits ? ['Tra cứu thông tin căn hộ và cư dân theo quyền được cấp'] : [])]
      : canViewCleaning
        ? ['Xem và thực hiện các ca vệ sinh được phân công']
      : canViewSecurity
          ? ['Xem và thực hiện ca trực, tuần tra theo phân công']
        : canViewParcels
          ? ['Tiếp nhận, chuẩn bị và bàn giao bưu phẩm tại quầy']
        : canViewUnits
          ? ['Tra cứu thông tin căn hộ và cư dân theo quyền được cấp']
          : ['Xem thông tin tài khoản và quyền truy cập hiện tại'],
    restricted: 'Quyền xem và thao tác luôn được áp dụng đúng theo phân công của tài khoản.',
  };
  return { ...account, workspaceKey: getWorkspaceKey(account) };
}

export const getAllowedNav = account => navItems.filter(item => (
  STAFF_WORKSPACE_TABS.has(item.id) && account?.menu?.includes(item.id)
));
export const canViewTab = (account, tab) => tab === 'executive-report'
  ? canAccessExecutiveDashboard(account)
  : STAFF_WORKSPACE_TABS.has(tab) && Boolean(account?.menu?.includes(tab));
