import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2, CheckCircle2, CircleAlert, Download, FileCheck2, Hammer, IdCard,
  LoaderCircle, LogOut, Plus, RefreshCw, ShieldCheck, Sparkles, Store, Upload,
} from 'lucide-react';
import { GreenCityLogo } from './GreenCityLogo';
import { GreenAssistant } from './assistant/GreenAssistant';
import { ASSISTANT_STORAGE_KEY } from '../data/assistantStore';
import { requestAssistantReply } from '../services/greenAssistant';
import { createIdempotencyKeyStore } from '../services/idempotencyAttempt.js';
import { LanguageSelect, ThemeToggle } from '../preferences/Preferences.jsx';
import { codeLabel, errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { SettingsPanel } from './PortalExtraPanels';
import { COMMERCIAL_CATEGORIES } from './ResidentCommercialPanel';

export const LICENSE_TYPE_OPTIONS = [
  ['BUSINESS_REGISTRATION', 'Đăng ký kinh doanh / Hộ kinh doanh'],
  ['FIRE_SAFETY_DOSSIER', 'Hồ sơ phương án PCCC cơ sở'],
  ['FIRE_ACCEPTANCE_DOC', 'Văn bản nghiệm thu PCCC'],
  ['FOOD_SAFETY_CERT', 'Giấy chứng nhận ATTP'],
  ['FOOD_SAFETY_COMMITMENT', 'Cam kết bảo đảm ATTP'],
  ['MEDICAL_PRACTICE_LICENSE', 'Giấy phép hoạt động khám chữa bệnh'],
  ['MEDICAL_WASTE_CONTRACT', 'Hợp đồng xử lý chất thải y tế'],
  ['PHARMACY_ELIGIBILITY_GPP', 'Giấy đủ điều kiện kinh doanh dược (GPP)'],
  ['SPORTS_ELIGIBILITY_CERT', 'Giấy đủ điều kiện kinh doanh thể thao'],
  ['EDUCATION_OPERATION_PERMIT', 'Giấy phép hoạt động giáo dục / đào tạo'],
  ['ENVIRONMENTAL', 'Hồ sơ môi trường'],
  ['BQL_COMMERCIAL_APPROVAL', 'Chấp thuận phương án kinh doanh BQL'],
  ['BQL_MEP_APPROVAL', 'Chấp thuận kỹ thuật MEP BQL'],
  ['OTHER', 'Giấy phép chuyên ngành khác'],
];

export const FITOUT_WORK_TYPES = [
  ['FITOUT', 'Thi công nội thất khai trương (Fit-out)'],
  ['SIGNAGE', 'Lắp đặt biển hiệu mặt dựng'],
  ['RENOVATION', 'Cải tạo nâng cấp định kỳ'],
  ['DISMANTLE', 'Tháo dỡ hoàn trả mặt bằng'],
];

const merchantStatusBadge = status => {
  if (['ACTIVE', 'VERIFIED', 'APPROVED', 'COMPLETED'].includes(status)) return 'badge badge-emerald';
  if (['SUSPENDED', 'REJECTED', 'REVOKED', 'CANCELLED', 'CLOSED', 'MISMATCH', 'UNREADABLE'].includes(status)) return 'badge badge-rose';
  if (['PENDING', 'SUBMITTED', 'UNDER_REVIEW', 'TECH_APPROVED', 'COMMERCIAL_REVIEWED', 'WAITING_INFO', 'DRAFT'].includes(status)) return 'badge badge-amber';
  return 'badge';
};

export const DOC_CATEGORY_OPTIONS = [
  ['PERMIT', 'Giấy phép pháp lý / chuyên ngành'],
  ['FITOUT_DRAWING', 'Bản vẽ thi công MEP / PCCC'],
  ['LEASE_SUPPORT', 'Phụ lục / biên bản bàn giao mặt bằng'],
  ['COUNTER_MEMO', 'Biên bản đối chiếu / ủy quyền tại quầy'],
  ['OTHER', 'Tài liệu khác'],
];

const formatVnd = value => new Intl.NumberFormat(messageLocale(), {
  style: 'currency', currency: 'VND', maximumFractionDigits: 0,
}).format(Number(value || 0));

const todayIso = () => new Date().toISOString().slice(0, 10);
const plusDaysIso = days => {
  const d = new Date();
  d.setDate(d.getDate() + days);
  return d.toISOString().slice(0, 10);
};

function saveDownloadedFile(downloaded) {
  if (!downloaded?.blob || typeof document === 'undefined') return;
  const url = URL.createObjectURL(downloaded.blob);
  const anchor = document.createElement('a');
  anchor.href = url;
  anchor.download = downloaded.filename || 'chung-tu-thuong-mai.pdf';
  document.body.appendChild(anchor);
  anchor.click();
  anchor.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function MerchantPortalView({
  account,
  client,
  onLogout,
  onSwitchSite,
  isSwitchingSite = false,
  siteSwitchError = null,
  onChangePassword,
  onLogoutAll,
  passwordChangeError = null,
}) {
  const [section, setSection] = useState('overview');
  const [businesses, setBusinesses] = useState([]);
  const [selectedId, setSelectedId] = useState('');
  const [detail, setDetail] = useState(null);
  const [leaseState, setLeaseState] = useState({ loading: false, data: null, error: null, loaded: false });
  const [leaseRetryTick, setLeaseRetryTick] = useState(0);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [profileForm, setProfileForm] = useState({
    brand_name: '',
    description: '',
    resident_perk: '',
    hotline: '',
    floor_label: '',
    wayfinding_note: '',
    daily_hours: '07:00-22:00',
    directory_visible: true,
  });

  const [docTitle, setDocTitle] = useState('');
  const [docCategory, setDocCategory] = useState('PERMIT');
  const [docFile, setDocFile] = useState(null);

  const [licForm, setLicForm] = useState({
    authority_kind: 'STATE_AUTHORITY',
    license_type: 'BUSINESS_REGISTRATION',
    license_number: '',
    issuing_authority: '',
    issued_on: todayIso(),
    effective_from: todayIso(),
    expires_on: plusDaysIso(365),
    commercial_document_id: '',
    replaces_license_id: '',
  });

  const [fitoutForm, setFitoutForm] = useState({
    work_type: 'FITOUT',
    title: '',
    scope_summary: '',
    contractor_name: '',
    contractor_contact: '',
    starts_on: todayIso(),
    ends_on: plusDaysIso(14),
    noisy_hours_note: '08:30-11:30, 13:30-17:00',
    deposit_required_vnd: 20000000,
    document_id: '',
  });

  const [cardForm, setCardForm] = useState({
    staff_full_name: '',
    staff_role_title: '',
    phone: '',
    identity_reference: '',
    access_areas: 'LOBBY_G, LOADING_BAY',
    valid_from: todayIso(),
    valid_to: plusDaysIso(180),
  });

  const assistantReply = useCallback(args => requestAssistantReply({ client, ...args }), [client]);

  useEffect(() => {
    if (!client?.listCommercialBusinesses) {
      setLoading(false);
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    client.listCommercialBusinesses({ signal: controller.signal })
      .then(res => {
        if (controller.signal.aborted) return;
        const items = Array.isArray(res?.items) ? res.items : [];
        setBusinesses(items);
        setSelectedId(prev => (items.some(it => it.id === prev) ? prev : (items[0]?.id || '')));
        if (!items.length) setLoading(false);
      })
      .catch(err => {
        if (!controller.signal.aborted) {
          setFeedback({ type: 'error', text: errorMessage(err) });
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [client, refreshTick, account?.activeSiteId]);

  useEffect(() => {
    if (!selectedId || !client?.getCommercialBusinessDetail) {
      setDetail(null);
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    client.getCommercialBusinessDetail(selectedId, { signal: controller.signal })
      .then(bizDetail => {
        if (controller.signal.aborted) return;
        setDetail(bizDetail);
        setProfileForm({
          brand_name: bizDetail.brand_name || '',
          description: bizDetail.description || '',
          resident_perk: bizDetail.resident_perk || '',
          hotline: bizDetail.hotline || '',
          floor_label: bizDetail.floor_label || '',
          wayfinding_note: bizDetail.wayfinding_note || '',
          daily_hours: bizDetail.operating_hours?.daily || bizDetail.operating_hours?.mon || '07:00-22:00',
          directory_visible: Boolean(bizDetail.directory_visible),
        });
        setLoading(false);
      })
      .catch(err => {
        if (!controller.signal.aborted) {
          setFeedback({ type: 'error', text: errorMessage(err) });
          setLoading(false);
        }
      });
    return () => controller.abort();
  }, [client, selectedId, refreshTick]);

  useEffect(() => {
    if (!selectedId) {
      setLeaseState({ loading: false, data: null, error: null, loaded: false });
      return undefined;
    }
    if (!client?.getCommercialLeaseLedger) {
      setLeaseState({ loading: false, data: null, error: null, loaded: true });
      return undefined;
    }
    const controller = new AbortController();
    setLeaseState(prev => ({ loading: true, data: prev.data, error: null, loaded: false }));
    client.getCommercialLeaseLedger(selectedId, { signal: controller.signal })
      .then(ledger => {
        if (!controller.signal.aborted) {
          setLeaseState({ loading: false, data: ledger || {}, error: null, loaded: true });
        }
      })
      .catch(err => {
        if (!controller.signal.aborted && err?.name !== 'AbortError') {
          setLeaseState({ loading: false, data: null, error: err, loaded: false });
        }
      });
    return () => controller.abort();
  }, [client, selectedId, refreshTick, leaseRetryTick]);

  const compliance = detail?.live_compliance || {
    is_compliant: false,
    required_permits: [],
    missing_or_invalid_permits: [],
  };

  const activeStaffCardsCount = useMemo(
    () => (detail?.staff_cards || []).filter(c => c.status === 'ACTIVE').length,
    [detail?.staff_cards],
  );

  const reloadAll = () => setRefreshTick(v => v + 1);
  const idemRef = useRef(null);
  if (!idemRef.current) idemRef.current = createIdempotencyKeyStore();

  const handleSaveProfile = async event => {
    event.preventDefault();
    if (!detail) return;
    setBusy('save-profile');
    setFeedback(null);
    try {
      const hours = { ...(detail.operating_hours || {}), daily: profileForm.daily_hours.trim() || '08:00-21:00' };
      await client.updateCommercialBusiness(detail.id, {
        expected_version: detail.version,
        brand_name: profileForm.brand_name.trim(),
        description: profileForm.description.trim(),
        resident_perk: profileForm.resident_perk.trim() || null,
        hotline: profileForm.hotline.trim() || null,
        floor_label: profileForm.floor_label.trim() || null,
        wayfinding_note: profileForm.wayfinding_note.trim() || null,
        operating_hours: hours,
        directory_visible: Boolean(profileForm.directory_visible),
      });
      setFeedback({ type: 'success', text: 'Đã cập nhật thông tin cơ sở kinh doanh.' });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleSubmitDossier = async () => {
    if (!detail) return;
    setBusy('submit-dossier');
    setFeedback(null);
    try {
      await client.actionCommercialBusiness(detail.id, {
        action: 'SUBMIT',
        expected_version: detail.version,
        reason: 'Đơn vị kinh doanh nộp hồ sơ thẩm định từ Cổng Đơn vị kinh doanh.',
      });
      setFeedback({ type: 'success', text: 'Đã gửi hồ sơ cơ sở tới Phòng Kinh doanh để thẩm định.' });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleUploadDocument = async event => {
    event.preventDefault();
    if (!detail || !docFile) return;
    setBusy('upload-doc');
    setFeedback(null);
    const title = docTitle.trim() || docFile.name;
    const idempotencyKey = idemRef.current.getKey(`upload-doc:${detail.id}`, 'biz-doc', {
      title,
      docCategory,
      name: docFile.name,
      size: docFile.size,
      lastModified: docFile.lastModified,
    });
    try {
      const uploaded = await client.uploadCommercialDocument(detail.id, docFile, {
        title,
        docCategory,
        idempotencyKey,
      });
      idemRef.current.clear(`upload-doc:${detail.id}`);
      setDocFile(null);
      setDocTitle('');
      setLicForm(prev => ({ ...prev, commercial_document_id: uploaded.id }));
      setFeedback({ type: 'success', text: `Đã tải lên chứng từ "${uploaded.title}".` });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleCreateLicense = async event => {
    event.preventDefault();
    if (!detail) return;
    if (!licForm.commercial_document_id) {
      setFeedback({
        type: 'error',
        text: 'Vui lòng tải lên và chọn chứng từ minh chứng hợp lệ trước khi nộp hoặc gia hạn giấy phép.',
      });
      return;
    }
    setBusy('create-license');
    setFeedback(null);
    const payload = {
      authority_kind: licForm.authority_kind,
      license_type: licForm.license_type,
      license_number: licForm.license_number.trim(),
      issuing_authority: licForm.issuing_authority.trim(),
      issued_on: licForm.issued_on,
      effective_from: licForm.effective_from,
      expires_on: licForm.expires_on || null,
      commercial_document_id: licForm.commercial_document_id,
      replaces_license_id: licForm.replaces_license_id || null,
    };
    const idempotencyKey = idemRef.current.getKey(`create-lic:${detail.id}`, 'lic', payload);
    try {
      const created = await client.createCommercialLicense(detail.id, payload, { idempotencyKey });
      idemRef.current.clear(`create-lic:${detail.id}`);
      setLicForm(prev => ({ ...prev, license_number: '', replaces_license_id: '' }));
      setFeedback({ type: 'success', text: `Đã nộp giấy phép ${created.license_number} chờ xác minh.` });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRunPreflight = async licenseId => {
    setBusy(`preflight-${licenseId}`);
    setFeedback(null);
    try {
      const res = await client.runCommercialLicensePreflight(licenseId);
      setFeedback({
        type: res.preflight_status === 'MISMATCH' || res.preflight_status === 'UNREADABLE' ? 'error' : 'success',
        text: `Kiểm tra trước AI (${codeLabel(res.preflight_status)}): ${(res.findings || []).join(' · ') || 'Hợp lệ'}`,
      });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleCreateFitout = async event => {
    event.preventDefault();
    if (!detail) return;
    setBusy('create-fitout');
    setFeedback(null);
    const payload = {
      work_type: fitoutForm.work_type,
      title: fitoutForm.title.trim(),
      scope_summary: fitoutForm.scope_summary.trim(),
      contractor_name: fitoutForm.contractor_name.trim(),
      contractor_contact: fitoutForm.contractor_contact.trim(),
      starts_on: fitoutForm.starts_on,
      ends_on: fitoutForm.ends_on,
      noisy_hours_note: fitoutForm.noisy_hours_note.trim() || null,
      deposit_required_vnd: Number(fitoutForm.deposit_required_vnd || 0),
      document_ids: fitoutForm.document_id ? [fitoutForm.document_id] : [],
      submit_now: true,
    };
    const idempotencyKey = idemRef.current.getKey(`create-fit:${detail.id}`, 'fit', payload);
    try {
      const created = await client.createCommercialFitout(detail.id, payload, { idempotencyKey });
      idemRef.current.clear(`create-fit:${detail.id}`);
      setFitoutForm(prev => ({ ...prev, title: '', scope_summary: '' }));
      setFeedback({ type: 'success', text: `Đã gửi hồ sơ đăng ký thi công ${created.code}.` });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleCreateStaffCard = async event => {
    event.preventDefault();
    if (!detail) return;
    setBusy('create-card');
    setFeedback(null);
    const areas = cardForm.access_areas.split(',').map(s => s.trim()).filter(Boolean);
    const payload = {
      staff_full_name: cardForm.staff_full_name.trim(),
      staff_role_title: cardForm.staff_role_title.trim(),
      phone: cardForm.phone.trim(),
      identity_reference: cardForm.identity_reference.trim(),
      access_areas: areas.length ? areas : ['LOBBY_G'],
      valid_from: cardForm.valid_from,
      valid_to: cardForm.valid_to,
    };
    const idempotencyKey = idemRef.current.getKey(`create-card:${detail.id}`, 'msc', payload);
    try {
      const created = await client.createCommercialStaffCard(detail.id, payload, { idempotencyKey });
      idemRef.current.clear(`create-card:${detail.id}`);
      setCardForm(prev => ({ ...prev, staff_full_name: '', phone: '', identity_reference: '' }));
      setFeedback({ type: 'success', text: `Đã gửi đề nghị cấp thẻ nhân sự ${created.card_code}.` });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const handleRevokeStaffCard = async card => {
    setBusy(`revoke-${card.id}`);
    setFeedback(null);
    try {
      await client.actionCommercialStaffCard(card.id, {
        action: 'REVOKE',
        expected_version: card.version,
        reason: 'Đơn vị kinh doanh báo nghỉ việc / thu hồi thẻ nhân sự.',
      });
      setFeedback({ type: 'success', text: `Đã thu hồi thẻ nhân sự ${card.card_code}.` });
      reloadAll();
    } catch (err) {
      setFeedback({ type: 'error', text: errorMessage(err) });
    } finally {
      setBusy('');
    }
  };

  const navItems = [
    { id: 'overview', label: 'Cơ sở & Hợp đồng thuê', icon: Store },
    { id: 'permits', label: 'Giấy phép & Chứng từ', icon: FileCheck2, badge: compliance.missing_or_invalid_permits?.length || 0 },
    { id: 'fitouts', label: 'Thi công Fit-out', icon: Hammer },
    { id: 'staff-cards', label: 'Thẻ nhân sự ra vào', icon: IdCard },
    { id: 'settings', label: 'Tài khoản & Bảo mật', icon: ShieldCheck },
  ];

  return (
    <div className="resident-shell merchant-shell" data-portal="merchant">
      <header className="resident-header">
        <div className="resident-brand">
          <GreenCityLogo />
          <span className="resident-brand-divider" />
          <div><strong>{copyText('Cổng Đơn vị kinh doanh')}</strong></div>
        </div>
        <div className="resident-header-scope">
          <Building2 size={17} aria-hidden="true" />
          <label htmlFor="merchant-site-select">{copyText('Site hiện hành')}</label>
          <select
            id="merchant-site-select"
            value={account.activeSiteId || ''}
            disabled={isSwitchingSite || account.allowedSites.length < 2}
            onChange={event => onSwitchSite?.(event.target.value)}
          >
            {account.allowedSites.map(site => <option key={site.id} value={site.id}>{site.name}</option>)}
          </select>
          {siteSwitchError && <small role="alert">{copyText(errorMessage(siteSwitchError))}</small>}
        </div>
        <div className="resident-header-user">
          <LanguageSelect />
          <ThemeToggle />
          <div>
            <strong>{account.name}</strong>
            <span>{copyText(account.site)}</span>
          </div>
          <button type="button" className="resident-logout" onClick={onLogout}>
            <LogOut size={16} aria-hidden="true" />
            {copyText('Đăng xuất')}
          </button>
        </div>
      </header>

      {businesses.length > 0 && (
        <div className="portal-unit-selector">
          <label htmlFor="merchant-business-select">
            {copyText('Cơ sở kinh doanh đang quản lý')}
            <select
              id="merchant-business-select"
              value={selectedId}
              onChange={e => setSelectedId(e.target.value)}
            >
              {businesses.map(b => (
                <option key={b.id} value={b.id}>
                  {b.code} · {b.brand_name} ({b.property_node_code || b.building_code || 'Nội khu'})
                </option>
              ))}
            </select>
          </label>
          <button type="button" className="button-secondary" onClick={reloadAll}>
            <RefreshCw size={15} aria-hidden="true" />
            {copyText('Làm mới')}
          </button>
        </div>
      )}

      <div className="resident-body">
        <aside className="resident-nav" aria-label={copyText('Điều hướng cổng đơn vị kinh doanh')}>
          {navItems.map(item => {
            const Icon = item.icon;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                data-section={item.id}
                aria-selected={section === item.id}
                className={section === item.id ? 'is-active' : ''}
                onClick={() => setSection(item.id)}
              >
                <Icon size={18} aria-hidden="true" />
                <span>{copyText(item.label)}</span>
                {item.badge > 0 && <b>{item.badge}</b>}
              </button>
            );
          })}
          <div className="resident-nav-note">
            <ShieldCheck size={18} aria-hidden="true" />
            <p>
              <strong>{copyText('Cô lập dữ liệu đối tác')}</strong>
              {copyText('Tài khoản chỉ truy cập hồ sơ, hợp đồng thuê và công nợ của đúng pháp nhân được gắn mã mời.')}
            </p>
          </div>
        </aside>

        <main className="resident-main" role="tabpanel" tabIndex={-1}>
          <div className="resident-page merchant-page">
          {feedback && (
            <div className={`resident-feedback resident-feedback-${feedback.type === 'error' ? 'error' : 'success'}`} role={feedback.type === 'error' ? 'alert' : 'status'}>
              <span>{feedback.text}</span>
              <button type="button" className="button-text" onClick={() => setFeedback(null)}>{copyText('Đóng')}</button>
            </div>
          )}

          {section === 'settings' && (
            <>
              {passwordChangeError && <p role="alert">{errorMessage(passwordChangeError)}</p>}
              <SettingsPanel client={client} onChangePassword={onChangePassword} onLogoutAll={onLogoutAll} />
            </>
          )}

          {section !== 'settings' && loading && (
            <section className="surface portal-stack" role="status">
              <p><LoaderCircle className="request-spinner" size={18} aria-hidden="true" /> {copyText('Đang tải hồ sơ cơ sở kinh doanh…')}</p>
            </section>
          )}

          {section !== 'settings' && !loading && !detail && (
            <section className="surface portal-stack">
              <h1>{copyText('Hoàn thiện hồ sơ cơ sở kinh doanh')}</h1>
              <p>{copyText('Tài khoản hiện chưa có hồ sơ cơ sở kinh doanh đang hoạt động trong khu đô thị này. Vui lòng liên hệ Phòng Kinh doanh để đối chiếu mã mời mặt bằng hoặc bấm tải lại sau khi hồ sơ được gắn quyền.')}</p>
              <div>
                <button type="button" className="button-secondary" onClick={() => setRefreshTick(v => v + 1)}>
                  <RefreshCw size={15} aria-hidden="true" /> {copyText('Tải lại hồ sơ cơ sở')}
                </button>
              </div>
            </section>
          )}

          {section === 'overview' && !loading && detail && (
            <div className="portal-stack">
              <section className="surface portal-stack">
                <div className="commercial-dossier-head">
                  <div>
                    <p className="resident-eyebrow">{detail.code} · {detail.building_name || detail.building_code} · {detail.property_node_code}</p>
                    <h1>{detail.brand_name}</h1>
                    <p className="commercial-dossier-meta">{detail.legal_name} · MST/ĐKKD: <code>{detail.tax_code || '—'}</code> · Ngành: <strong>{codeLabel(detail.category)}</strong></p>
                  </div>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    <span className={merchantStatusBadge(detail.status)}>{codeLabel(detail.status)}</span>
                    <span className={detail.directory_eligible_now ? 'badge badge-emerald' : 'badge badge-amber'}>
                      {detail.directory_eligible_now
                        ? copyText('Đang hiển thị trên Danh bạ cư dân')
                        : copyText('Tạm ẩn trên Danh bạ cư dân')}
                    </span>
                  </div>
                </div>

                <div className={`portal-record commercial-compliance-callout ${compliance.is_compliant ? 'is-ok' : 'is-warn'}`}>
                  <div style={{ display: 'flex', alignItems: 'flex-start', gap: 10 }}>
                    {compliance.is_compliant ? <CheckCircle2 size={19} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} /> : <CircleAlert size={19} aria-hidden="true" style={{ flexShrink: 0, marginTop: 2 }} />}
                    <strong>
                      {compliance.is_compliant
                        ? copyText('Đủ 100% giấy phép bắt buộc còn hiệu lực (6 điều kiện kiểm tra thời gian thực)')
                        : phrase('Thiếu hoặc hết hạn {0} giấy phép bắt buộc: {1}', compliance.missing_or_invalid_permits.length, compliance.missing_or_invalid_permits.map(codeLabel).join(', '))}
                    </strong>
                  </div>
                  {['DRAFT', 'WAITING_INFO'].includes(detail.status) && (
                    <div style={{ marginTop: 10 }}>
                      <button
                        type="button"
                        className="button-primary"
                        disabled={busy === 'submit-dossier'}
                        onClick={handleSubmitDossier}
                      >
                        {busy === 'submit-dossier' ? copyText('Đang gửi hồ sơ…') : copyText('Gửi hồ sơ đề nghị Phòng Kinh doanh thẩm định')}
                      </button>
                    </div>
                  )}
                </div>

                <form className="resident-form-grid" onSubmit={handleSaveProfile}>
                  <label>
                    {copyText('Tên thương hiệu hiển thị')}
                    <input value={profileForm.brand_name} onChange={e => setProfileForm(p => ({ ...p, brand_name: e.target.value }))} minLength={2} maxLength={200} required />
                  </label>
                  <label>
                    {copyText('Khung giờ mở cửa hằng ngày (GMT+7)')}
                    <input value={profileForm.daily_hours} onChange={e => setProfileForm(p => ({ ...p, daily_hours: e.target.value }))} placeholder="07:00-22:00" />
                  </label>
                  <label>
                    {copyText('Hotline cửa hàng')}
                    <input value={profileForm.hotline} onChange={e => setProfileForm(p => ({ ...p, hotline: e.target.value }))} placeholder="0901234567" />
                  </label>
                  <label>
                    {copyText('Tầng / Vị trí quầy')}
                    <input value={profileForm.floor_label} onChange={e => setProfileForm(p => ({ ...p, floor_label: e.target.value }))} placeholder="Tầng 1 - Shophouse G01" />
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Chỉ dẫn lối đi nội khu cho cư dân')}
                    <input value={profileForm.wayfinding_note} onChange={e => setProfileForm(p => ({ ...p, wayfinding_note: e.target.value }))} maxLength={300} />
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Ưu đãi dành riêng cho cư dân GreenCity')}
                    <input value={profileForm.resident_perk} onChange={e => setProfileForm(p => ({ ...p, resident_perk: e.target.value }))} maxLength={1500} placeholder="Ví dụ: Giảm 10% cho cư dân xuất trình thẻ căn hộ" />
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Giới thiệu dịch vụ')}
                    <textarea rows={3} value={profileForm.description} onChange={e => setProfileForm(p => ({ ...p, description: e.target.value }))} maxLength={4000} />
                  </label>
                  <label className="resident-form-wide resident-checkbox-label">
                    <input type="checkbox" checked={profileForm.directory_visible} onChange={e => setProfileForm(p => ({ ...p, directory_visible: e.target.checked }))} />
                    <span>{copyText('Cho phép hiển thị trên Danh bạ tiện ích cư dân khi đủ điều kiện pháp lý')}</span>
                  </label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={busy === 'save-profile'}>
                      {busy === 'save-profile' ? copyText('Đang lưu…') : copyText('Lưu thông tin hiển thị')}
                    </button>
                  </div>
                </form>
              </section>

              <section className="surface portal-stack" aria-label={copyText('Hợp đồng thuê & Sổ công nợ mặt bằng')}>
                <h2>{copyText('Hợp đồng thuê & Sổ công nợ mặt bằng')}</h2>
                {leaseState.loading && (
                  <p role="status">
                    <LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải hợp đồng thuê và sổ công nợ…')}
                  </p>
                )}
                {!leaseState.loading && leaseState.error && (
                  <div className="resident-error" role="alert">
                    <CircleAlert size={18} aria-hidden="true" />
                    <div>
                      <strong>{copyText('Chưa tải được sổ công nợ')}</strong>
                      <p>{errorMessage(leaseState.error)}</p>
                    </div>
                    <button type="button" className="button-secondary" onClick={() => setLeaseRetryTick(v => v + 1)}>
                      <RefreshCw size={15} aria-hidden="true" /> {copyText('Thử lại')}
                    </button>
                  </div>
                )}
                {!leaseState.loading && !leaseState.error && leaseState.loaded && !leaseState.data?.lease && (
                  <p>{copyText('Hồ sơ cơ sở hiện chưa gắn hợp đồng thuê thương mại trên sổ kế toán.')}</p>
                )}
                {!leaseState.loading && !leaseState.error && leaseState.data?.lease && (
                  <>
                    <dl className="resident-detail-facts">
                      <div><dt>{copyText('Số hợp đồng')}</dt><dd>{leaseState.data.lease.contract_number || leaseState.data.lease.title}</dd></div>
                      <div><dt>{copyText('Thời hạn thuê')}</dt><dd>{leaseState.data.lease.starts_on || '—'} → {leaseState.data.lease.ends_on || '—'}</dd></div>
                      <div><dt>{copyText('Phát sinh cộng dồn')}</dt><dd>{formatVnd(leaseState.data.totals?.amount_vnd)}</dd></div>
                      <div><dt>{copyText('Công nợ còn phải thanh toán')}</dt><dd><strong>{formatVnd(leaseState.data.totals?.outstanding_vnd)}</strong></dd></div>
                    </dl>
                    {Array.isArray(leaseState.data.ledger_items) && leaseState.data.ledger_items.length > 0 && (
                      <div style={{ overflowX: 'auto' }}>
                        <table className="data-table">
                          <thead>
                            <tr>
                              <th>{copyText('Kỳ / Nội dung')}</th>
                              <th>{copyText('Loại')}</th>
                              <th>{copyText('Phải thu')}</th>
                              <th>{copyText('Đã thu')}</th>
                              <th>{copyText('Trạng thái')}</th>
                            </tr>
                          </thead>
                          <tbody>
                            {leaseState.data.ledger_items.map(item => (
                              <tr key={item.id}>
                                <td>{item.period_label || item.starts_on}</td>
                                <td>{codeLabel(item.kind)}</td>
                                <td>{formatVnd(item.amount_vnd)}</td>
                                <td>{formatVnd(item.received_vnd)}</td>
                                <td>{codeLabel(item.status)}</td>
                              </tr>
                            ))}
                          </tbody>
                        </table>
                      </div>
                    )}
                  </>
                )}
              </section>
            </div>
          )}

          {section === 'permits' && !loading && detail && (
            <div className="portal-stack">
              <section className="surface portal-stack">
                <h2>{copyText('1. Tải chứng từ scan / PDF vào kho lưu trữ bảo mật')}</h2>
                <form className="resident-form-grid" onSubmit={handleUploadDocument}>
                  <label>
                    {copyText('Tên chứng từ')}
                    <input value={docTitle} onChange={e => setDocTitle(e.target.value)} placeholder="Ví dụ: Giấy chứng nhận ATTP 2026" required />
                  </label>
                  <label>
                    {copyText('Phân loại hồ sơ')}
                    <select value={docCategory} onChange={e => setDocCategory(e.target.value)}>
                      {DOC_CATEGORY_OPTIONS.map(([val, label]) => <option key={val} value={val}>{copyText(label)}</option>)}
                    </select>
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Tệp chứng từ (PDF, PNG, JPEG — tối đa 10 MB)')}
                    <input type="file" accept="application/pdf,image/png,image/jpeg" onChange={e => setDocFile(e.target.files?.[0] || null)} required />
                  </label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={!docFile || busy === 'upload-doc'}>
                      <Upload size={15} aria-hidden="true" />
                      {busy === 'upload-doc' ? copyText('Đang tải lên…') : copyText('Tải chứng từ lên')}
                    </button>
                  </div>
                </form>

                {(detail.documents || []).length > 0 && (
                  <ul className="portal-stack" style={{ listStyle: 'none', padding: 0 }}>
                    {detail.documents.map(doc => (
                      <li key={doc.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                        <div>
                          <strong>{doc.title}</strong>
                          <div><small>{codeLabel(doc.doc_category)} · {doc.original_name} {doc.quarantined ? '· [ĐÃ CÁCH LY]' : ''}</small></div>
                        </div>
                        <button
                          type="button"
                          className="button-secondary"
                          disabled={Boolean(doc.quarantined)}
                          onClick={() => client.downloadCommercialDocument(doc.id).then(saveDownloadedFile).catch(err => setFeedback({ type: 'error', text: errorMessage(err) }))}
                        >
                          <Download size={14} aria-hidden="true" />
                          {copyText('Tải xuống')}
                        </button>
                      </li>
                    ))}
                  </ul>
                )}
              </section>

              <section className="surface portal-stack">
                <h2>{copyText('2. Khai báo & Gia hạn Giấy phép chuyên ngành')}</h2>
                <p>
                  {copyText('Danh mục bắt buộc theo hoạt động thực tế: ')}
                  {(compliance.required_permits || []).map(codeLabel).join(' · ') || copyText('Theo chính sách ngành')}
                </p>
                <form className="resident-form-grid" onSubmit={handleCreateLicense}>
                  <label>
                    {copyText('Loại giấy phép')}
                    <select value={licForm.license_type} onChange={e => setLicForm(p => ({ ...p, license_type: e.target.value }))}>
                      {LICENSE_TYPE_OPTIONS.map(([val, label]) => <option key={val} value={val}>{copyText(label)}</option>)}
                    </select>
                  </label>
                  <label>
                    {copyText('Thẩm quyền cấp')}
                    <select value={licForm.authority_kind} onChange={e => setLicForm(p => ({ ...p, authority_kind: e.target.value }))}>
                      <option value="STATE_AUTHORITY">{copyText('Cơ quan nhà nước có thẩm quyền')}</option>
                      <option value="BQL_APPROVAL">{copyText('Văn bản chấp thuận Ban quản lý')}</option>
                    </select>
                  </label>
                  <label>
                    {copyText('Số hiệu giấy phép')}
                    <input value={licForm.license_number} onChange={e => setLicForm(p => ({ ...p, license_number: e.target.value }))} required placeholder="GP-2026-001" />
                  </label>
                  <label>
                    {copyText('Cơ quan cấp')}
                    <input value={licForm.issuing_authority} onChange={e => setLicForm(p => ({ ...p, issuing_authority: e.target.value }))} required placeholder="Sở Y tế / Sở Công Thương / Cảnh sát PCCC" />
                  </label>
                  <label>
                    {copyText('Ngày cấp')}
                    <input type="date" value={licForm.issued_on} onChange={e => setLicForm(p => ({ ...p, issued_on: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Ngày bắt đầu hiệu lực')}
                    <input type="date" value={licForm.effective_from} onChange={e => setLicForm(p => ({ ...p, effective_from: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Ngày hết hạn (bỏ trống nếu vô thời hạn)')}
                    <input type="date" value={licForm.expires_on} onChange={e => setLicForm(p => ({ ...p, expires_on: e.target.value }))} />
                  </label>
                  <label>
                    {copyText('Đính kèm chứng từ đã tải (bắt buộc)')}
                    <select
                      required
                      value={licForm.commercial_document_id}
                      onChange={e => setLicForm(p => ({ ...p, commercial_document_id: e.target.value }))}
                    >
                      <option value="">{copyText('— Chọn chứng từ minh chứng —')}</option>
                      {(detail.documents || []).filter(d => !d.quarantined && !d.revoked_at).map(d => (
                        <option key={d.id} value={d.id}>{d.title} ({d.original_name})</option>
                      ))}
                    </select>
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Gia hạn thay thế giấy phép cũ (nếu có)')}
                    <select value={licForm.replaces_license_id} onChange={e => setLicForm(p => ({ ...p, replaces_license_id: e.target.value }))}>
                      <option value="">{copyText('— Nộp mới lần đầu —')}</option>
                      {(detail.licenses || []).filter(l => l.license_type === licForm.license_type).map(l => (
                        <option key={l.id} value={l.id}>{l.license_number} · hết hạn {l.expires_on || 'vô thời hạn'}</option>
                      ))}
                    </select>
                  </label>
                  {!licForm.commercial_document_id && (
                    <div className="resident-form-wide" role="alert">
                      <small>
                        {(detail.documents || []).some(d => !d.quarantined && !d.revoked_at)
                          ? copyText('Bắt buộc chọn chứng từ minh chứng ở trên trước khi gửi hoặc gia hạn giấy phép.')
                          : copyText('Chưa có chứng từ hợp lệ nào. Hãy tải tệp PDF/ảnh chứng từ ở mục 2 trước khi nộp hoặc gia hạn giấy phép.')}
                      </small>
                    </div>
                  )}
                  <div className="resident-form-actions resident-form-wide">
                    <button
                      type="submit"
                      className="button-primary"
                      disabled={busy === 'create-license' || !licForm.commercial_document_id}
                    >
                      <Plus size={15} aria-hidden="true" />
                      {busy === 'create-license' ? copyText('Đang gửi…') : copyText('Gửi hồ sơ giấy phép')}
                    </button>
                  </div>
                </form>

                <div className="portal-stack">
                  {(detail.licenses || []).map(lic => (
                    <article key={lic.id} className="portal-record portal-stack">
                      <div>
                        <strong>{codeLabel(lic.license_type)} · {lic.license_number}</strong>
                        <div><small>{lic.issuing_authority} · Hiệu lực: {lic.effective_from} → {lic.expires_on || copyText('Không thời hạn')}</small></div>
                        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center', marginTop: 6 }}>
                          <span className="badge">{codeLabel(lic.verification_status)}</span>
                          <span className="badge">AI: {codeLabel(lic.ai_preflight_status)}</span>
                          <button
                            type="button"
                            className="button-secondary"
                            disabled={busy === `preflight-${lic.id}`}
                            onClick={() => handleRunPreflight(lic.id)}
                          >
                            <Sparkles size={14} aria-hidden="true" />
                            {busy === `preflight-${lic.id}` ? copyText('Đang kiểm tra…') : copyText('Kiểm tra trước bằng AI')}
                          </button>
                        </div>
                        {lic.rejection_reason && <p role="alert">{lic.rejection_reason}</p>}
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          )}

          {section === 'fitouts' && !loading && detail && (
            <div className="portal-stack">
              <section className="surface portal-stack">
                <h2>{copyText('Đăng ký thi công & cải tạo mặt bằng (Fit-out)')}</h2>
                <form className="resident-form-grid" onSubmit={handleCreateFitout}>
                  <label>
                    {copyText('Loại hình thi công')}
                    <select value={fitoutForm.work_type} onChange={e => setFitoutForm(p => ({ ...p, work_type: e.target.value }))}>
                      {FITOUT_WORK_TYPES.map(([val, label]) => <option key={val} value={val}>{copyText(label)}</option>)}
                    </select>
                  </label>
                  <label>
                    {copyText('Tiêu đề hạng mục')}
                    <input value={fitoutForm.title} onChange={e => setFitoutForm(p => ({ ...p, title: e.target.value }))} required placeholder="Lắp đặt quầy kệ và hệ thống hút mùi" />
                  </label>
                  <label>
                    {copyText('Nhà thầu thi công')}
                    <input value={fitoutForm.contractor_name} onChange={e => setFitoutForm(p => ({ ...p, contractor_name: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Liên hệ chỉ huy công trường')}
                    <input value={fitoutForm.contractor_contact} onChange={e => setFitoutForm(p => ({ ...p, contractor_contact: e.target.value }))} required placeholder="Ông Nguyễn Văn B - 0909123456" />
                  </label>
                  <label>
                    {copyText('Từ ngày')}
                    <input type="date" value={fitoutForm.starts_on} onChange={e => setFitoutForm(p => ({ ...p, starts_on: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Đến ngày')}
                    <input type="date" value={fitoutForm.ends_on} onChange={e => setFitoutForm(p => ({ ...p, ends_on: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Khung giờ phát sinh tiếng ồn')}
                    <input value={fitoutForm.noisy_hours_note} onChange={e => setFitoutForm(p => ({ ...p, noisy_hours_note: e.target.value }))} />
                  </label>
                  <label>
                    {copyText('Đính kèm bản vẽ MEP/PCCC')}
                    <select value={fitoutForm.document_id} onChange={e => setFitoutForm(p => ({ ...p, document_id: e.target.value }))}>
                      <option value="">{copyText('— Chọn bản vẽ đã tải —')}</option>
                      {(detail.documents || []).filter(d => !d.quarantined).map(d => (
                        <option key={d.id} value={d.id}>{d.title}</option>
                      ))}
                    </select>
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Phạm vi kỹ thuật MEP / PCCC chi tiết')}
                    <textarea rows={3} value={fitoutForm.scope_summary} onChange={e => setFitoutForm(p => ({ ...p, scope_summary: e.target.value }))} required minLength={5} />
                  </label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={busy === 'create-fitout'}>
                      {busy === 'create-fitout' ? copyText('Đang gửi…') : copyText('Gửi hồ sơ đăng ký thi công')}
                    </button>
                  </div>
                </form>

                <div className="portal-stack">
                  {(detail.fitouts || []).map(fit => (
                    <article key={fit.id} className="portal-record">
                      <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
                        <strong>{fit.code} · {fit.title} ({codeLabel(fit.work_type)})</strong>
                        <span className="badge">{codeLabel(fit.status)}</span>
                      </div>
                      <p>{fit.scope_summary}</p>
                      <small>
                        {fit.starts_on} → {fit.ends_on} · Cọc yêu cầu: {formatVnd(fit.deposit_required_vnd)} · Đã thu: {formatVnd(fit.deposit_paid_vnd)} · Hoàn trả: {formatVnd(fit.deposit_refunded_vnd)}
                      </small>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          )}

          {section === 'staff-cards' && !loading && detail && (
            <div className="portal-stack">
              <section className="surface portal-stack">
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                  <h2>{copyText('Thẻ nhân sự ra vào cơ sở kinh doanh')}</h2>
                  <span className="badge">
                    {phrase('Đang hiệu lực {0}/{1} thẻ định mức', activeStaffCardsCount, detail.max_staff_cards)}
                  </span>
                </div>
                <form className="resident-form-grid" onSubmit={handleCreateStaffCard}>
                  <label>
                    {copyText('Họ và tên nhân sự')}
                    <input value={cardForm.staff_full_name} onChange={e => setCardForm(p => ({ ...p, staff_full_name: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Chức danh / Vị trí')}
                    <input value={cardForm.staff_role_title} onChange={e => setCardForm(p => ({ ...p, staff_role_title: e.target.value }))} required placeholder="Quản lý ca / Huấn luyện viên / Thu ngân" />
                  </label>
                  <label>
                    {copyText('Số điện thoại liên hệ')}
                    <input value={cardForm.phone} onChange={e => setCardForm(p => ({ ...p, phone: e.target.value }))} required placeholder="0903123456" />
                  </label>
                  <label>
                    {copyText('Số CCCD / Hộ chiếu (băm bảo mật tại máy chủ)')}
                    <input value={cardForm.identity_reference} onChange={e => setCardForm(p => ({ ...p, identity_reference: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Hiệu lực từ ngày')}
                    <input type="date" value={cardForm.valid_from} onChange={e => setCardForm(p => ({ ...p, valid_from: e.target.value }))} required />
                  </label>
                  <label>
                    {copyText('Đến ngày')}
                    <input type="date" value={cardForm.valid_to} onChange={e => setCardForm(p => ({ ...p, valid_to: e.target.value }))} required />
                  </label>
                  <label className="resident-form-wide">
                    {copyText('Khu vực được phép ra vào (ngăn cách bằng dấu phẩy)')}
                    <input value={cardForm.access_areas} onChange={e => setCardForm(p => ({ ...p, access_areas: e.target.value }))} required />
                  </label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={busy === 'create-card'}>
                      {busy === 'create-card' ? copyText('Đang gửi…') : copyText('Đề nghị cấp thẻ nhân sự')}
                    </button>
                  </div>
                </form>

                <div className="portal-stack">
                  {(detail.staff_cards || []).map(card => (
                    <article key={card.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8, alignItems: 'center' }}>
                      <div>
                        <strong>{card.card_code} · {card.staff_full_name} ({card.staff_role_title})</strong>
                        <div><small>{card.phone_masked} · Hiệu lực: {card.valid_from} → {card.valid_to} · Khu vực: {(card.access_areas || []).join(', ')}</small></div>
                      </div>
                      <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                        <span className="badge">{codeLabel(card.status)}</span>
                        {['PENDING', 'ACTIVE', 'SUSPENDED'].includes(card.status) && (
                          <button
                            type="button"
                            className="button-secondary"
                            disabled={busy === `revoke-${card.id}`}
                            onClick={() => handleRevokeStaffCard(card)}
                          >
                            {copyText('Thu hồi thẻ')}
                          </button>
                        )}
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            </div>
          )}
          </div>
        </main>
      </div>

      <GreenAssistant
        accountId={account.accountId || 'merchant'}
        client={client}
        launcherLabel="Trợ lý Đơn vị kinh doanh GreenAssistant"
        historyKey={`${ASSISTANT_STORAGE_KEY}:merchant:${account.workspaceKey || account.accountId || 'merchant'}`}
        requestReply={assistantReply}
        suggestions={[
          'Kiểm tra giấy phép sắp hết hạn của cơ sở của tôi',
          'Quy định thi công fit-out nội khu',
          'Quy định cấp thẻ nhân sự cơ sở kinh doanh',
        ]}
        onOpenTab={tabId => {
          if (['overview', 'permits', 'fitouts', 'staff-cards', 'settings'].includes(tabId)) {
            setSection(tabId);
          }
        }}
      />
    </div>
  );
}
