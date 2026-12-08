import React, { useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2, CheckCircle2, CircleAlert, Download, FileCheck2, Hammer, IdCard,
  KeyRound, LoaderCircle, Plus, RefreshCw, Search, ShieldAlert, Sparkles, Store, ThumbsUp,
} from 'lucide-react';
import { codeLabel, errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { createIdempotencyKeyStore } from '../services/idempotencyAttempt.js';
import { COMMERCIAL_CATEGORIES } from '../data/commercialConstants.js';

const formatVnd = value => new Intl.NumberFormat(messageLocale(), {
  style: 'currency', currency: 'VND', maximumFractionDigits: 0,
}).format(Number(value || 0));

const formatVndWords = value => {
  if (value === null || value === undefined || value === '') return '—';
  const num = Number(value);
  if (!Number.isFinite(num)) return '—';
  return `${new Intl.NumberFormat('vi-VN', { maximumFractionDigits: 0 }).format(num)} đồng`;
};

function QueueErrorAlert({ title, error, onRetry }) {
  if (!error) return null;
  return (
    <div className="portal-error" role="alert" data-testid="commercial-queue-error">
      <p>
        <CircleAlert size={16} aria-hidden="true" style={{ verticalAlign: 'text-bottom', marginRight: 6 }} />
        <strong>{copyText(title)}:</strong> {errorMessage(error)}
      </p>
      {onRetry && (
        <button type="button" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden="true" style={{ verticalAlign: 'text-bottom', marginRight: 4 }} />
          {copyText('Thử tải lại')}
        </button>
      )}
    </div>
  );
}

const statusBadgeTone = status => {
  if (['ACTIVE', 'VERIFIED', 'APPROVED', 'COMPLETED', 'FULFILLED'].includes(status)) return 'badge badge-emerald';
  if (['SUSPENDED', 'REJECTED', 'REVOKED', 'CANCELLED', 'CLOSED', 'MISMATCH', 'UNREADABLE'].includes(status)) return 'badge badge-rose';
  if (['PENDING', 'SUBMITTED', 'UNDER_REVIEW', 'TECH_APPROVED', 'COMMERCIAL_REVIEWED', 'WAITING_INFO', 'OPEN', 'DRAFT'].includes(status)) return 'badge badge-amber';
  return 'badge';
};

const todayIso = () => new Date().toISOString().slice(0, 10);

const VALID_TABS = new Set([
  'onboarding', 'compliance', 'fitouts', 'staff-cards', 'leases', 'proposals', 'policies',
]);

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

export function CommercialDesktopView({ initialSection = '', account, client, onToast }) {
  const roles = account?.roles || [];
  const isDirector = roles.includes('director');
  const isCommercialAdmin = isDirector || roles.includes('commercial_manager');
  const isTech = roles.includes('technical_lead');
  const isFinance = roles.includes('accountant');
  const isSecurity = roles.includes('security');
  const isCskh = roles.includes('cskh');
  const isSecurityOnly = isSecurity && !isCommercialAdmin && !isTech && !isFinance;
  const isFinanceOnly = isFinance && !isCommercialAdmin && !isTech;

  const [initialTabPart, initialBusinessIdPart] = String(initialSection || '').split(':');
  const defaultTab = VALID_TABS.has(initialTabPart)
    ? initialTabPart
    : (isSecurityOnly ? 'staff-cards' : (isFinanceOnly ? 'fitouts' : 'onboarding'));

  const [tab, setTab] = useState(defaultTab);
  const [createBizOpen, setCreateBizOpen] = useState(false);
  const [options, setOptions] = useState({ buildings: [], commercial_spaces: [], commercial_leases: [] });
  const [businesses, setBusinesses] = useState([]);
  const [selectedId, setSelectedId] = useState(initialBusinessIdPart || '');
  const [detail, setDetail] = useState(null);
  const [leaseLedger, setLeaseLedger] = useState(null);
  const [complianceTasks, setComplianceTasks] = useState([]);
  const [fitouts, setFitouts] = useState([]);
  const [staffCards, setStaffCards] = useState([]);
  const [cardQuery, setCardQuery] = useState('');
  const [proposals, setProposals] = useState([]);
  const [demandSummary, setDemandSummary] = useState(null);
  const [policies, setPolicies] = useState([]);
  const [loadErrors, setLoadErrors] = useState({});

  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [feedback, setFeedback] = useState(null);
  const [refreshTick, setRefreshTick] = useState(0);

  const [issuedCounterSlip, setIssuedCounterSlip] = useState(null);
  const [bizCopilot, setBizCopilot] = useState(null);
  const [fitoutCopilotById, setFitoutCopilotById] = useState({});
  const [confirmDepositRefById, setConfirmDepositRefById] = useState({});
  const [settleFormById, setSettleFormById] = useState({});
  const [actionReason, setActionReason] = useState('Đã kiểm tra đối chiếu hồ sơ theo SOP-0413');
  const idemRef = useRef(null);
  if (!idemRef.current) idemRef.current = createIdempotencyKeyStore();

  useEffect(() => {
    setTab(defaultTab);
  }, [account?.accountId, defaultTab]);

  const getSettleDraft = fit => {
    const paid = Number(fit.deposit_paid_vnd || 0);
    return settleFormById[fit.id] || {
      deducted: '0',
      refunded: String(paid),
      reference: '',
    };
  };

  const updateSettleDraft = (fit, patch) => {
    setSettleFormById(prev => ({
      ...prev,
      [fit.id]: { ...getSettleDraft(fit), ...patch },
    }));
  };

  const [createBizForm, setCreateBizForm] = useState({
    building_id: '',
    property_node_id: '',
    commercial_lease_id: '',
    brand_name: '',
    legal_name: '',
    tax_code: '',
    category: 'SUPERMARKET',
    area_m2: '85.00',
    representative_name: '',
    representative_phone: '',
    identity_type: 'CCCD',
    identity_reference: '',
    resident_perk: '',
    has_heat_cooking: false,
    has_fresh_or_prepared_food: false,
    packaged_food_only: true,
    has_invasive_procedure: false,
    is_medical_clinic: false,
    is_pharmacy: false,
    mandatory_sports_enterprise: false,
    structural_or_mep_alteration: false,
  });

  const [inviteForm, setInviteForm] = useState({
    username: '',
    verification_reference: 'FM-0404-2026-001',
  });

  const [repChangeOpen, setRepChangeOpen] = useState(false);
  const [repForm, setRepForm] = useState({
    new_representative_name: '',
    new_representative_phone: '',
    identity_type: 'CCCD',
    identity_reference: '',
    new_username: '',
    verification_reference: 'FM-0404-REP-001',
    reason: 'Đổi người đại diện cùng pháp nhân theo văn bản ủy quyền',
  });

  const [policyForm, setPolicyForm] = useState({
    category: 'SUPERMARKET',
    policy_version: 2,
    effective_from: todayIso(),
    legal_basis: 'Nghị định 15/2018/NĐ-CP; Nghị định 105/2025/NĐ-CP; Quy chế BQL QD-0412',
    survey_vote_threshold: 20,
    default_max_staff_cards: 8,
    quiet_hours_rule: '22:00-06:00 hạn chế tiếng ồn bốc xếp hàng hóa',
  });

  const notify = (text, type = 'success') => {
    setFeedback({ type, text });
    if (type === 'success') onToast?.(text, 'success');
  };

  const reloadAll = () => setRefreshTick(v => v + 1);

  const canLoadCompliance = isCommercialAdmin;
  const canLoadFitouts = isCommercialAdmin || isTech || isFinance || isSecurity;
  const canLoadStaffCards = isCommercialAdmin || isSecurity;
  const canLoadProposals = isCommercialAdmin || isCskh;
  const canLoadDemandSummary = isCommercialAdmin;

  const [debouncedCardQuery, setDebouncedCardQuery] = useState('');
  const [tabLoading, setTabLoading] = useState({});
  const loadedTabsRef = useRef(new Set());
  const loadedDetailKeyRef = useRef('');
  const loadedLeaseKeyRef = useRef('');

  useEffect(() => {
    const trimmed = cardQuery.trim();
    if (!trimmed) {
      setDebouncedCardQuery('');
      return undefined;
    }
    const timer = setTimeout(() => setDebouncedCardQuery(trimmed), 250);
    return () => clearTimeout(timer);
  }, [cardQuery]);

  useEffect(() => {
    loadedTabsRef.current = new Set();
    loadedDetailKeyRef.current = '';
    loadedLeaseKeyRef.current = '';
    if (!client?.listCommercialBusinesses) {
      setLoading(false);
      return undefined;
    }
    const controller = new AbortController();
    setLoading(true);
    const optEmpty = { buildings: [], commercial_spaces: [], commercial_leases: [] };
    Promise.allSettled([
      client.getCommercialOptions ? client.getCommercialOptions({ signal: controller.signal }) : Promise.resolve(optEmpty),
      client.listCommercialBusinesses({ signal: controller.signal }),
      canLoadCompliance && client.listCommercialComplianceTasks
        ? client.listCommercialComplianceTasks({ status: 'OPEN', signal: controller.signal })
        : Promise.resolve({ items: [] }),
    ])
      .then(([optsRes, bizRes, taskRes]) => {
        if (controller.signal.aborted) return;
        const nextErrors = {};
        const pick = (res, key, fallback) => {
          if (res.status === 'fulfilled') return res.value ?? fallback;
          if (res.reason?.name !== 'AbortError') nextErrors[key] = res.reason;
          return fallback;
        };

        const safeOpts = pick(optsRes, 'options', optEmpty) || optEmpty;
        const bizData = pick(bizRes, 'businesses', { items: [] });
        const taskData = pick(taskRes, 'compliance', { items: [] });

        setLoadErrors(prev => ({
          ...prev,
          options: nextErrors.options || null,
          businesses: nextErrors.businesses || null,
          compliance: nextErrors.compliance || null,
        }));
        setOptions(safeOpts);
        const bizItems = Array.isArray(bizData?.items) ? bizData.items : [];
        setBusinesses(bizItems);
        setSelectedId(prev => (bizItems.some(b => b.id === prev) ? prev : (bizItems[0]?.id || '')));
        setComplianceTasks(Array.isArray(taskData?.items) ? taskData.items : []);
        if (safeOpts.buildings?.length) {
          setCreateBizForm(prev => {
            const bId = prev.building_id || safeOpts.buildings[0].id;
            const firstSpace = safeOpts.commercial_spaces.find(s => s.building_id === bId) || safeOpts.commercial_spaces[0];
            return {
              ...prev,
              building_id: bId,
              property_node_id: prev.property_node_id || firstSpace?.id || '',
            };
          });
        }
        setLoading(false);
      });
    return () => controller.abort();
  }, [client, refreshTick, canLoadCompliance, account?.activeSiteId]);

  useEffect(() => {
    if (!selectedId || !client?.getCommercialBusinessDetail) {
      setDetail(null);
      loadedDetailKeyRef.current = '';
      setLoadErrors(prev => ({ ...prev, detail: null }));
      return undefined;
    }
    if (tab !== 'onboarding' && tab !== 'compliance') {
      return undefined;
    }
    const cacheKey = `${account?.activeSiteId || ''}:${refreshTick}:${selectedId}`;
    if (loadedDetailKeyRef.current === cacheKey) {
      return undefined;
    }
    const controller = new AbortController();
    client.getCommercialBusinessDetail(selectedId, { signal: controller.signal })
      .then(val => {
        if (controller.signal.aborted) return;
        loadedDetailKeyRef.current = cacheKey;
        setDetail(val);
        setLoadErrors(prev => ({ ...prev, detail: null }));
      })
      .catch(err => {
        if (controller.signal.aborted || err?.name === 'AbortError') return;
        setDetail(null);
        setLoadErrors(prev => ({ ...prev, detail: err }));
      });
    return () => controller.abort();
  }, [client, selectedId, refreshTick, tab, account?.activeSiteId]);

  useEffect(() => {
    if (!selectedId || !(isCommercialAdmin || isFinance) || !client?.getCommercialLeaseLedger) {
      setLeaseLedger(null);
      loadedLeaseKeyRef.current = '';
      setLoadErrors(prev => ({ ...prev, leaseLedger: null }));
      return undefined;
    }
    if (tab !== 'leases') {
      return undefined;
    }
    const cacheKey = `${account?.activeSiteId || ''}:${refreshTick}:${selectedId}`;
    if (loadedLeaseKeyRef.current === cacheKey) {
      return undefined;
    }
    const controller = new AbortController();
    setTabLoading(prev => ({ ...prev, leases: true }));
    client.getCommercialLeaseLedger(selectedId, { signal: controller.signal })
      .then(val => {
        if (controller.signal.aborted) return;
        loadedLeaseKeyRef.current = cacheKey;
        setLeaseLedger(val);
        setLoadErrors(prev => ({ ...prev, leaseLedger: null }));
      })
      .catch(err => {
        if (controller.signal.aborted || err?.name === 'AbortError') return;
        setLeaseLedger(null);
        setLoadErrors(prev => ({ ...prev, leaseLedger: err }));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTabLoading(prev => ({ ...prev, leases: false }));
      });
    return () => controller.abort();
  }, [client, selectedId, refreshTick, tab, isCommercialAdmin, isFinance, account?.activeSiteId]);

  useEffect(() => {
    if (tab !== 'fitouts' || !canLoadFitouts || !client?.listCommercialFitouts) return undefined;
    const cacheKey = `fitouts:${account?.activeSiteId || ''}:${refreshTick}`;
    if (loadedTabsRef.current.has(cacheKey)) return undefined;
    const controller = new AbortController();
    setTabLoading(prev => ({ ...prev, fitouts: true }));
    client.listCommercialFitouts({ signal: controller.signal })
      .then(fitData => {
        if (controller.signal.aborted) return;
        loadedTabsRef.current.add(cacheKey);
        setFitouts(Array.isArray(fitData?.items) ? fitData.items : []);
        setLoadErrors(prev => ({ ...prev, fitouts: null }));
      })
      .catch(err => {
        if (controller.signal.aborted || err?.name === 'AbortError') return;
        setLoadErrors(prev => ({ ...prev, fitouts: err }));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTabLoading(prev => ({ ...prev, fitouts: false }));
      });
    return () => controller.abort();
  }, [tab, client, refreshTick, canLoadFitouts, account?.activeSiteId]);

  useEffect(() => {
    if (tab !== 'staff-cards' || !canLoadStaffCards || !client?.listCommercialStaffCards) return undefined;
    const controller = new AbortController();
    setTabLoading(prev => ({ ...prev, staffCards: true }));
    client.listCommercialStaffCards({ q: debouncedCardQuery || undefined, signal: controller.signal })
      .then(cardData => {
        if (controller.signal.aborted) return;
        setStaffCards(Array.isArray(cardData?.items) ? cardData.items : []);
        setLoadErrors(prev => ({ ...prev, staffCards: null }));
      })
      .catch(err => {
        if (controller.signal.aborted || err?.name === 'AbortError') return;
        setLoadErrors(prev => ({ ...prev, staffCards: err }));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTabLoading(prev => ({ ...prev, staffCards: false }));
      });
    return () => controller.abort();
  }, [tab, client, refreshTick, debouncedCardQuery, canLoadStaffCards, account?.activeSiteId]);

  useEffect(() => {
    if (tab !== 'proposals') return undefined;
    const cacheKey = `proposals:${account?.activeSiteId || ''}:${refreshTick}`;
    if (loadedTabsRef.current.has(cacheKey)) return undefined;
    if (!client?.listStaffAmenityProposals && !client?.getAmenityDemandSummary) return undefined;
    const controller = new AbortController();
    setTabLoading(prev => ({ ...prev, proposals: true }));
    Promise.allSettled([
      canLoadProposals && client.listStaffAmenityProposals
        ? client.listStaffAmenityProposals({ signal: controller.signal })
        : Promise.resolve({ items: [] }),
      canLoadDemandSummary && client.getAmenityDemandSummary
        ? client.getAmenityDemandSummary({ signal: controller.signal })
        : Promise.resolve(null),
    ])
      .then(([propRes, sumRes]) => {
        if (controller.signal.aborted) return;
        let propErr = null;
        let sumErr = null;
        if (propRes.status === 'fulfilled') {
          setProposals(Array.isArray(propRes.value?.items) ? propRes.value.items : []);
        } else if (propRes.reason?.name !== 'AbortError') {
          propErr = propRes.reason;
        }
        if (sumRes.status === 'fulfilled') {
          setDemandSummary(sumRes.value ?? null);
        } else if (sumRes.reason?.name !== 'AbortError') {
          sumErr = sumRes.reason;
        }
        if (!propErr && !sumErr) loadedTabsRef.current.add(cacheKey);
        setLoadErrors(prev => ({ ...prev, proposals: propErr, demandSummary: sumErr }));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTabLoading(prev => ({ ...prev, proposals: false }));
      });
    return () => controller.abort();
  }, [tab, client, refreshTick, canLoadProposals, canLoadDemandSummary, account?.activeSiteId]);

  useEffect(() => {
    if (tab !== 'policies' || !client?.listCommercialPolicies) return undefined;
    const cacheKey = `policies:${account?.activeSiteId || ''}:${refreshTick}`;
    if (loadedTabsRef.current.has(cacheKey)) return undefined;
    const controller = new AbortController();
    setTabLoading(prev => ({ ...prev, policies: true }));
    client.listCommercialPolicies({ signal: controller.signal })
      .then(polData => {
        if (controller.signal.aborted) return;
        loadedTabsRef.current.add(cacheKey);
        setPolicies(Array.isArray(polData?.items) ? polData.items : []);
        setLoadErrors(prev => ({ ...prev, policies: null }));
      })
      .catch(err => {
        if (controller.signal.aborted || err?.name === 'AbortError') return;
        setLoadErrors(prev => ({ ...prev, policies: err }));
      })
      .finally(() => {
        if (!controller.signal.aborted) setTabLoading(prev => ({ ...prev, policies: false }));
      });
    return () => controller.abort();
  }, [tab, client, refreshTick, account?.activeSiteId]);

  const filteredSpaces = useMemo(
    () => (options.commercial_spaces || []).filter(sp => !createBizForm.building_id || sp.building_id === createBizForm.building_id),
    [options.commercial_spaces, createBizForm.building_id],
  );

  const filteredLeases = useMemo(
    () => (options.commercial_leases || []).filter(ls => !createBizForm.building_id || ls.building_id === createBizForm.building_id),
    [options.commercial_leases, createBizForm.building_id],
  );

  const handleCreateBusiness = async event => {
    event.preventDefault();
    setBusy('create-biz');
    setFeedback(null);
    const payload = {
      building_id: createBizForm.building_id,
      property_node_id: createBizForm.property_node_id,
      commercial_lease_id: createBizForm.commercial_lease_id || null,
      brand_name: createBizForm.brand_name.trim(),
      legal_name: createBizForm.legal_name.trim(),
      tax_code: createBizForm.tax_code.trim(),
      category: createBizForm.category,
      area_m2: String(createBizForm.area_m2 || '50.00'),
      representative_name: createBizForm.representative_name.trim(),
      representative_phone: createBizForm.representative_phone.trim(),
      identity_type: createBizForm.identity_type,
      identity_reference: createBizForm.identity_reference.trim(),
      resident_perk: createBizForm.resident_perk.trim() || null,
      operating_hours: { daily: '07:00-22:00' },
      operation_profile: {
        has_heat_cooking: createBizForm.has_heat_cooking,
        has_fresh_or_prepared_food: createBizForm.has_fresh_or_prepared_food,
        packaged_food_only: createBizForm.packaged_food_only,
        has_invasive_procedure: createBizForm.has_invasive_procedure,
        is_medical_clinic: createBizForm.is_medical_clinic,
        is_pharmacy: createBizForm.is_pharmacy,
        mandatory_sports_enterprise: createBizForm.mandatory_sports_enterprise,
        structural_or_mep_alteration: createBizForm.structural_or_mep_alteration,
      },
    };
    const idempotencyKey = idemRef.current.getKey('create-biz', 'biz', payload);
    try {
      const created = await client.createCommercialBusiness(payload, { idempotencyKey });
      idemRef.current.clear('create-biz');
      setSelectedId(created.id);
      setCreateBizOpen(false);
      setCreateBizForm(prev => ({ ...prev, brand_name: '', legal_name: '', tax_code: '', representative_name: '', representative_phone: '', identity_reference: '' }));
      notify(`Đã tạo hồ sơ cơ sở ${created.code} (${created.brand_name}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleIssueCounterInvite = async event => {
    event.preventDefault();
    if (!detail) return;
    setBusy('issue-invite');
    setFeedback(null);
    const payload = {
      username: inviteForm.username.trim(),
      verification_reference: inviteForm.verification_reference.trim(),
    };
    const idempotencyKey = idemRef.current.getKey(`issue-invite:${detail.id}`, 'biz-inv', payload);
    try {
      const res = await client.issueCommercialInvitation(detail.id, payload, { idempotencyKey });
      idemRef.current.clear(`issue-invite:${detail.id}`);
      setIssuedCounterSlip({
        businessCode: detail.code,
        brandName: detail.brand_name,
        invitationId: res.invitation?.id,
        username: inviteForm.username.trim(),
        activationToken: res.activation_token,
        expiresAt: res.invitation?.expires_at,
      });
      setInviteForm(prev => ({ ...prev, username: '' }));
      notify(`Đã phát hành phiếu mã mời một lần tại quầy cho ${detail.code}.`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleInvitationAction = async action => {
    if (!detail?.active_invitation) return;
    setBusy(`inv-${action}`);
    setFeedback(null);
    try {
      const res = await client.actionCommercialInvitation(detail.id, detail.active_invitation.id, {
        action,
        expected_version: detail.active_invitation.version,
        reason: actionReason.trim() || 'Xử lý mã mời tại quầy theo yêu cầu đại diện.',
        verification_reference: inviteForm.verification_reference.trim() || 'FM-0404-REISSUE',
      });
      if (res.activation_token) {
        setIssuedCounterSlip({
          businessCode: detail.code,
          brandName: detail.brand_name,
          invitationId: res.invitation?.id,
          username: detail.active_invitation.email || 'merchant',
          activationToken: res.activation_token,
          expiresAt: res.invitation?.expires_at,
        });
      }
      notify(action === 'REISSUE' ? 'Đã cấp lại mã mời mới tại quầy.' : 'Đã thu hồi mã mời chưa kích hoạt.');
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleChangeRepresentative = async event => {
    event.preventDefault();
    if (!detail) return;
    setBusy('rep-change');
    setFeedback(null);
    const payload = {
      expected_version: detail.version,
      new_representative_name: repForm.new_representative_name.trim(),
      new_representative_phone: repForm.new_representative_phone.trim(),
      identity_type: repForm.identity_type,
      identity_reference: repForm.identity_reference.trim(),
      new_username: repForm.new_username.trim(),
      verification_reference: repForm.verification_reference.trim(),
      reason: repForm.reason.trim(),
    };
    const idempotencyKey = idemRef.current.getKey(`rep-change:${detail.id}`, 'biz-rep', payload);
    try {
      const res = await client.changeCommercialRepresentative(detail.id, payload, { idempotencyKey });
      idemRef.current.clear(`rep-change:${detail.id}`);
      setIssuedCounterSlip({
        businessCode: detail.code,
        brandName: detail.brand_name,
        invitationId: res.invitation?.id,
        username: repForm.new_username.trim(),
        activationToken: res.activation_token,
        expiresAt: res.invitation?.expires_at,
      });
      setRepChangeOpen(false);
      notify(`Đã khóa phiên đại diện cũ và cấp mã mời cho đại diện mới của ${detail.code}.`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleBusinessAction = async (action, extra = {}) => {
    if (!detail) return;
    setBusy(`biz-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialBusiness(detail.id, {
        action,
        expected_version: detail.version,
        reason: actionReason.trim() || `Thực hiện ${action}`,
        ...extra,
      });
      notify(`Đã cập nhật trạng thái cơ sở ${detail.code} (${action}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
      reloadAll();
    } finally {
      setBusy('');
    }
  };

  const handleLicenseAction = async (lic, action) => {
    setBusy(`lic-${lic.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialLicense(lic.id, {
        action,
        expected_version: lic.version,
        reason: actionReason.trim() || `Thẩm định giấy phép ${lic.license_number}`,
      });
      notify(`Đã xử lý giấy phép ${lic.license_number} (${codeLabel(action)}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleComplianceTaskAction = async (task, action) => {
    setBusy(`ctask-${task.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialComplianceTask(task.id, {
        action,
        expected_version: task.version,
        reason: actionReason.trim() || 'Xử lý hàng đợi tuân thủ giấy phép theo SOP-0413',
      });
      notify(`Đã xử lý việc tuân thủ (${action}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
      reloadAll();
    } finally {
      setBusy('');
    }
  };

  const handleFitoutAction = async (fit, action, extra = {}) => {
    setBusy(`fit-${fit.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialFitout(fit.id, {
        action,
        expected_version: fit.version,
        reason: actionReason.trim() || `Xử lý thi công ${fit.code}`,
        ...extra,
      });
      notify(`Đã cập nhật hồ sơ thi công ${fit.code} (${action}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleStaffCardAction = async (card, action) => {
    setBusy(`card-${card.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialStaffCard(card.id, {
        action,
        expected_version: card.version,
        reason: actionReason.trim() || `Xử lý thẻ nhân sự ${card.card_code}`,
      });
      notify(`Đã cập nhật thẻ nhân sự ${card.card_code} (${action}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleProposalAction = async (prop, action, fulfilledBusinessId = null) => {
    setBusy(`prop-${prop.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionStaffAmenityProposal(prop.id, {
        action,
        expected_version: prop.version,
        staff_response_note: actionReason.trim() || 'Phòng Kinh doanh cập nhật tiến độ khảo sát tiện ích cư dân.',
        fulfilled_business_id: fulfilledBusinessId || null,
      });
      notify(`Đã cập nhật đề xuất tiện ích ${prop.code} sang ${codeLabel(action)}.`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handleCreatePolicy = async event => {
    event.preventDefault();
    setBusy('create-policy');
    setFeedback(null);
    const payload = {
      category: policyForm.category,
      policy_version: Number(policyForm.policy_version || 1),
      effective_from: policyForm.effective_from,
      legal_basis: policyForm.legal_basis.trim(),
      survey_vote_threshold: Number(policyForm.survey_vote_threshold || 20),
      default_max_staff_cards: Number(policyForm.default_max_staff_cards || 6),
      quiet_hours_rule: policyForm.quiet_hours_rule.trim() || null,
    };
    const idempotencyKey = idemRef.current.getKey('create-policy', 'pol', payload);
    try {
      const created = await client.createCommercialPolicy(payload, { idempotencyKey });
      idemRef.current.clear('create-policy');
      notify(`Đã tạo dự thảo chính sách ngành ${codeLabel(created.category)} v${created.policy_version}.`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const handlePolicyAction = async (pol, action) => {
    setBusy(`pol-${pol.id}-${action}`);
    setFeedback(null);
    try {
      await client.actionCommercialPolicy(pol.id, {
        action,
        expected_version: pol.version,
        reason: actionReason.trim() || 'Phê duyệt chính sách ngành hàng thương mại nội khu',
      });
      notify(`Đã cập nhật chính sách ${codeLabel(pol.category)} v${pol.policy_version} (${action}).`);
      reloadAll();
    } catch (err) {
      notify(errorMessage(err), 'error');
    } finally {
      setBusy('');
    }
  };

  const tabs = [
    { id: 'onboarding', label: 'Hồ sơ & Mã mời tại quầy', icon: KeyRound },
    { id: 'compliance', label: 'Giấy phép & Đình chỉ', icon: ShieldAlert, count: complianceTasks.length },
    { id: 'fitouts', label: 'Thi công & Tiền cọc', icon: Hammer },
    { id: 'staff-cards', label: 'Thẻ nhân sự MSC', icon: IdCard },
    ...(isCommercialAdmin || isFinance ? [{ id: 'leases', label: 'Mặt bằng & Hợp đồng thuê', icon: Building2 }] : []),
    ...(isCommercialAdmin ? [{ id: 'proposals', label: 'Nhu cầu tiện ích cư dân', icon: ThumbsUp }] : []),
    { id: 'policies', label: 'Chính sách ngành hàng', icon: FileCheck2 },
  ];

  return (
    <div className="desktop-page portal-stack" data-workspace="commercial">
      <section className="surface portal-stack">
        <div className="commercial-hero-row">
          <div className="commercial-hero-title">
            <div className="commercial-hero-icon" aria-hidden="true">
              <Store size={22} />
            </div>
            <div>
              <h1>{copyText('Kinh doanh & Mặt bằng thương mại')}</h1>
              <p>{copyText('Quản lý đăng ký tại quầy, thẩm định giấy phép chuyên ngành, thi công fit-out, thẻ nhân sự và khảo sát tiện ích cư dân.')}</p>
            </div>
          </div>
          <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
            <span className="badge">{account?.label}</span>
            {isCommercialAdmin && tab === 'onboarding' && (
              <button
                type="button"
                className={createBizOpen ? 'button-secondary' : 'button-primary'}
                data-testid="toggle-create-biz-btn"
                onClick={() => setCreateBizOpen(v => !v)}
              >
                <Plus size={15} aria-hidden="true" />
                {createBizOpen ? copyText('Ẩn biểu mẫu tiếp nhận') : copyText('Tiếp nhận hồ sơ mới')}
              </button>
            )}
            <button type="button" className="button-secondary" onClick={reloadAll}>
              <RefreshCw size={15} aria-hidden="true" />
              {copyText('Làm mới')}
            </button>
          </div>
        </div>

        <div role="tablist" aria-label={copyText('Phân mục kinh doanh thương mại')} style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
          {tabs.map(item => {
            const Icon = item.icon;
            const active = tab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                role="tab"
                data-commercial-tab={item.id}
                aria-selected={active}
                className={active ? 'button-primary' : 'button-secondary'}
                onClick={() => setTab(item.id)}
              >
                <Icon size={15} aria-hidden="true" />
                <span>{copyText(item.label)}</span>
                {item.count > 0 && <span> ({item.count})</span>}
              </button>
            );
          })}
        </div>

        <div className="commercial-filter-bar">
          {businesses.length > 0 && (
            <label style={{ display: 'grid', gap: 7, flex: '1 1 260px' }}>
              <span>{copyText('Cơ sở kinh doanh đang chọn')}</span>
              <select value={selectedId} onChange={e => setSelectedId(e.target.value)}>
                {businesses.map(b => (
                  <option key={b.id} value={b.id}>
                    {b.code} · {b.brand_name} ({codeLabel(b.status)} · {b.property_node_code || b.building_code || 'Nội khu'})
                  </option>
                ))}
              </select>
            </label>
          )}
          <label style={{ display: 'grid', gap: 7, flex: '2 1 300px' }}>
            <span>{copyText('Ghi chú / căn cứ thao tác thẩm định')}</span>
            <input value={actionReason} onChange={e => setActionReason(e.target.value)} maxLength={1000} />
          </label>
        </div>

        <QueueErrorAlert title="Không tải được danh sách cơ sở kinh doanh" error={loadErrors.businesses} onRetry={reloadAll} />

        {feedback && (
          <div className={`resident-feedback resident-feedback-${feedback.type === 'error' ? 'error' : 'success'}`} role={feedback.type === 'error' ? 'alert' : 'status'}>
            <span>{feedback.text}</span>
            <button type="button" className="button-text" onClick={() => setFeedback(null)}>{copyText('Đóng')}</button>
          </div>
        )}

        {issuedCounterSlip && (
          <section className="portal-record" role="status" data-testid="counter-invitation-slip" style={{ borderLeft: '4px solid var(--emerald-600, #059669)', padding: 12 }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
              <strong>{copyText('Phiếu bàn giao Mã mời kích hoạt một lần tại quầy ([FM-0404])')}</strong>
              <button type="button" className="button-text" onClick={() => setIssuedCounterSlip(null)}>{copyText('Ẩn phiếu')}</button>
            </div>
            <p>
              {copyText('Cơ sở: ')}<strong>{issuedCounterSlip.businessCode} · {issuedCounterSlip.brandName}</strong>
              {' · '}{copyText('Tài khoản: ')}<code>{issuedCounterSlip.username}</code>
            </p>
            <p>
              {copyText('Mã định danh lời mời: ')}<code data-testid="slip-invitation-id">{issuedCounterSlip.invitationId}</code>
              {' · '}{copyText('Mã kích hoạt một lần (TTL 72h): ')}<code data-testid="slip-activation-token">{issuedCounterSlip.activationToken}</code>
            </p>
          </section>
        )}
      </section>

      {loading && (
        <section className="surface portal-stack" role="status">
          <p><LoaderCircle className="request-spinner" size={18} aria-hidden="true" /> {copyText('Đang tải dữ liệu phân hệ kinh doanh…')}</p>
        </section>
      )}

      {!loading && tab === 'onboarding' && (
        <div className="portal-stack">
          <QueueErrorAlert title="Không tải được chi tiết hồ sơ đang chọn" error={loadErrors.detail} onRetry={reloadAll} />

          {detail && (
            <section className="surface portal-stack" data-testid="selected-commercial-dossier">
              <div className="commercial-dossier-head">
                <div>
                  <p className="resident-eyebrow">{detail.code} · {detail.building_name} · {detail.property_node_code}</p>
                  <h2>{detail.brand_name} ({detail.legal_name})</h2>
                  <p className="commercial-dossier-meta">
                    MST: <code>{detail.tax_code || '—'}</code> · Đại diện: <strong>{detail.representative_name}</strong> ({detail.representative_phone_masked}) · Chính sách chốt: <code>v{detail.applied_policy_version || 1}</code>
                  </p>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'flex-start' }}>
                  <span className={statusBadgeTone(detail.status)}>{codeLabel(detail.status)}</span>
                  <span className={detail.directory_eligible_now ? 'badge badge-emerald' : 'badge badge-amber'}>
                    {detail.directory_eligible_now ? copyText('Đủ điều kiện Danh bạ') : copyText('Chưa hiển thị Danh bạ')}
                  </span>
                </div>
              </div>

              {isCommercialAdmin && !detail.owner_account_id && (
                <form className="portal-record resident-form-grid" onSubmit={handleIssueCounterInvite}>
                  <div className="resident-form-wide">
                    <strong>{copyText('Phát hành Mã mời mở tài khoản tại quầy ([FM-0404] — hiệu lực 72 giờ)')}</strong>
                  </div>
                  <label>
                    {copyText('Tên đăng nhập cấp cho đơn vị')}
                    <input value={inviteForm.username} onChange={e => setInviteForm(p => ({ ...p, username: e.target.value }))} required placeholder="merchant_store01" />
                  </label>
                  <label>
                    {copyText('Số biên bản đối chiếu tại quầy ([FM-0404])')}
                    <input value={inviteForm.verification_reference} onChange={e => setInviteForm(p => ({ ...p, verification_reference: e.target.value }))} required />
                  </label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={busy === 'issue-invite'}>
                      <KeyRound size={15} aria-hidden="true" />
                      {copyText('Cấp mã mời kích hoạt tại quầy')}
                    </button>
                    {detail.active_invitation && (
                      <>
                        <button type="button" className="button-secondary" onClick={() => handleInvitationAction('REISSUE')}>
                          {copyText('Cấp lại mã mới')}
                        </button>
                        <button type="button" className="button-secondary" onClick={() => handleInvitationAction('REVOKE')}>
                          {copyText('Thu hồi mã chờ')}
                        </button>
                      </>
                    )}
                  </div>
                </form>
              )}

              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                {isCommercialAdmin && ['SUBMITTED', 'UNDER_REVIEW'].includes(detail.status) && (
                  <button type="button" className="button-primary" onClick={() => handleBusinessAction('COMMERCIAL_REVIEW')}>
                    {copyText('Xác nhận thẩm định thương mại')}
                  </button>
                )}
                {isCommercialAdmin && ['SUBMITTED', 'UNDER_REVIEW', 'TECH_APPROVED'].includes(detail.status) && (
                  <button type="button" className="button-secondary" onClick={() => handleBusinessAction('REQUEST_INFO')}>
                    {copyText('Yêu cầu bổ sung hồ sơ')}
                  </button>
                )}
                {isTech && ['SUBMITTED', 'UNDER_REVIEW'].includes(detail.status) && detail.technical_review_required && detail.technical_review_status !== 'APPROVED' && (
                  <>
                    <button type="button" className="button-primary" onClick={() => handleBusinessAction('TECH_APPROVE')}>
                      {copyText('Chấp thuận kỹ thuật MEP / PCCC')}
                    </button>
                    <button type="button" className="button-secondary" onClick={() => handleBusinessAction('TECH_REJECT')}>
                      {copyText('Từ chối kỹ thuật MEP / PCCC')}
                    </button>
                  </>
                )}
                {isDirector && (detail.status === 'TECH_APPROVED' || (detail.status === 'UNDER_REVIEW' && Boolean(detail.commercial_reviewed_by_id) && !detail.technical_review_required)) && (
                  <button type="button" className="button-primary" onClick={() => handleBusinessAction('APPROVE')}>
                    {copyText('Giám đốc phê duyệt hoạt động (ACTIVE)')}
                  </button>
                )}
                {isDirector && detail.status === 'ACTIVE' && (
                  <button type="button" className="button-secondary" onClick={() => handleBusinessAction('SUSPEND', { reason_code: 'POLICY_VIOLATION' })}>
                    {copyText('Tạm đình chỉ (SUSPEND)')}
                  </button>
                )}
                {isDirector && detail.status === 'SUSPENDED' && (
                  <button type="button" className="button-primary" onClick={() => handleBusinessAction('RESUME')}>
                    {copyText('Khôi phục hoạt động (RESUME)')}
                  </button>
                )}
                {isDirector && detail.status !== 'CLOSED' && (
                  <>
                    <button type="button" className="button-secondary" onClick={() => setRepChangeOpen(v => !v)}>
                      {copyText('Đổi người đại diện cùng pháp nhân')}
                    </button>
                    <button type="button" className="button-secondary" onClick={() => handleBusinessAction('CLOSE')}>
                      {copyText('Thanh lý / Đóng cơ sở (CLOSE)')}
                    </button>
                  </>
                )}
                {(isCommercialAdmin || isTech) && (
                  <button
                    type="button"
                    className="button-secondary"
                    disabled={busy === 'biz-copilot'}
                    onClick={() => {
                      setBusy('biz-copilot');
                      client.runCommercialBusinessCopilot(detail.id)
                        .then(res => setBizCopilot(res))
                        .catch(err => notify(errorMessage(err), 'error'))
                        .finally(() => setBusy(''));
                    }}
                  >
                    <Sparkles size={15} aria-hidden="true" />
                    {busy === 'biz-copilot' ? copyText('Đang phân tích…') : copyText('AI Copilot rà soát hồ sơ')}
                  </button>
                )}
              </div>

              {repChangeOpen && isDirector && (
                <form className="portal-record resident-form-grid" onSubmit={handleChangeRepresentative}>
                  <div className="resident-form-wide">
                    <strong>{copyText('Đổi người đại diện cùng pháp nhân (thu hồi phiên cũ ngay lập tức, giữ nguyên MST)')}</strong>
                  </div>
                  <label>{copyText('Họ tên đại diện mới')}<input value={repForm.new_representative_name} onChange={e => setRepForm(p => ({ ...p, new_representative_name: e.target.value }))} required /></label>
                  <label>{copyText('Số điện thoại mới')}<input value={repForm.new_representative_phone} onChange={e => setRepForm(p => ({ ...p, new_representative_phone: e.target.value }))} required /></label>
                  <label>{copyText('Số giấy tờ định danh')}<input value={repForm.identity_reference} onChange={e => setRepForm(p => ({ ...p, identity_reference: e.target.value }))} required /></label>
                  <label>{copyText('Tên đăng nhập mới')}<input value={repForm.new_username} onChange={e => setRepForm(p => ({ ...p, new_username: e.target.value }))} required /></label>
                  <label>{copyText('Mã biên bản [FM-0404]')}<input value={repForm.verification_reference} onChange={e => setRepForm(p => ({ ...p, verification_reference: e.target.value }))} required /></label>
                  <label>{copyText('Lý do thay đổi')}<input value={repForm.reason} onChange={e => setRepForm(p => ({ ...p, reason: e.target.value }))} required /></label>
                  <div className="resident-form-actions resident-form-wide">
                    <button type="submit" className="button-primary" disabled={busy === 'rep-change'}>{copyText('Xác nhận đổi người đại diện')}</button>
                  </div>
                </form>
              )}

              {bizCopilot && (
                <section className="portal-record" aria-label={copyText('Kết quả AI Copilot thẩm định')}>
                  <strong>{copyText('AI Copilot rà soát hồ sơ')} · {bizCopilot.overall_readiness}</strong>
                  <p>{bizCopilot.executive_summary}</p>
                  <ul>
                    {(bizCopilot.checklist || []).map((item, idx) => (
                      <li key={`${item.code || idx}`}>{item.status}: {item.label} — {item.detail}</li>
                    ))}
                  </ul>
                </section>
              )}
            </section>
          )}

          {isCommercialAdmin && (createBizOpen || (!loadErrors.businesses && businesses.length === 0)) && (
            <section className="surface portal-stack" data-testid="create-commercial-business-form">
              <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', alignItems: 'center', gap: 8 }}>
                <h2>{copyText('Tiếp nhận đăng ký trực tiếp tại quầy Phòng Kinh doanh')}</h2>
                {businesses.length > 0 && (
                  <button type="button" className="button-text" onClick={() => setCreateBizOpen(false)}>
                    {copyText('Đóng biểu mẫu')}
                  </button>
                )}
              </div>
              <QueueErrorAlert title="Không tải được danh mục tòa nhà / mặt bằng" error={loadErrors.options} onRetry={reloadAll} />
              <form className="resident-form-grid" onSubmit={handleCreateBusiness}>
                <label>
                  {copyText('Tòa nhà')}
                  <select
                    value={createBizForm.building_id}
                    onChange={e => {
                      const bId = e.target.value;
                      const nextSpace = (options.commercial_spaces || []).find(s => s.building_id === bId);
                      setCreateBizForm(p => ({ ...p, building_id: bId, property_node_id: nextSpace?.id || '' }));
                    }}
                    required
                  >
                    <option value="">{copyText('— Chọn tòa nhà —')}</option>
                    {(options.buildings || []).map(b => <option key={b.id} value={b.id}>{b.code} · {b.name}</option>)}
                  </select>
                </label>
                <label>
                  {copyText('Mặt bằng thương mại (Shophouse / Kiot)')}
                  <select value={createBizForm.property_node_id} onChange={e => setCreateBizForm(p => ({ ...p, property_node_id: e.target.value }))} required>
                    <option value="">{copyText('— Chọn mặt bằng —')}</option>
                    {filteredSpaces.map(sp => <option key={sp.id} value={sp.id}>{sp.code} · {sp.name}</option>)}
                  </select>
                </label>
                <label>
                  {copyText('Hợp đồng thuê thương mại liên kết (nếu có)')}
                  <select value={createBizForm.commercial_lease_id} onChange={e => setCreateBizForm(p => ({ ...p, commercial_lease_id: e.target.value }))}>
                    <option value="">{copyText('— Liên kết sau —')}</option>
                    {filteredLeases.map(ls => <option key={ls.id} value={ls.id}>{ls.contract_number || ls.title} ({ls.legal_reference || '—'})</option>)}
                  </select>
                </label>
                <label>
                  {copyText('Nhóm ngành kinh doanh')}
                  <select value={createBizForm.category} onChange={e => setCreateBizForm(p => ({ ...p, category: e.target.value }))}>
                    {COMMERCIAL_CATEGORIES.map(([val, label]) => <option key={val} value={val}>{copyText(label)}</option>)}
                  </select>
                </label>
                <label>
                  {copyText('Tên thương hiệu biển hiệu')}
                  <input value={createBizForm.brand_name} onChange={e => setCreateBizForm(p => ({ ...p, brand_name: e.target.value }))} required placeholder="GreenMart Organic" />
                </label>
                <label>
                  {copyText('Tên pháp nhân / Hộ kinh doanh')}
                  <input value={createBizForm.legal_name} onChange={e => setCreateBizForm(p => ({ ...p, legal_name: e.target.value }))} required placeholder="Công ty TNHH Thực phẩm Xanh" />
                </label>
                <label>
                  {copyText('Mã số thuế / Số ĐKKD')}
                  <input value={createBizForm.tax_code} onChange={e => setCreateBizForm(p => ({ ...p, tax_code: e.target.value }))} required placeholder="0108889991" />
                </label>
                <label>
                  {copyText('Diện tích sử dụng (m²)')}
                  <input type="number" step="0.01" min="1" value={createBizForm.area_m2} onChange={e => setCreateBizForm(p => ({ ...p, area_m2: e.target.value }))} required />
                </label>
                <label>
                  {copyText('Người đại diện đối chiếu tại quầy')}
                  <input value={createBizForm.representative_name} onChange={e => setCreateBizForm(p => ({ ...p, representative_name: e.target.value }))} required />
                </label>
                <label>
                  {copyText('Điện thoại người đại diện')}
                  <input value={createBizForm.representative_phone} onChange={e => setCreateBizForm(p => ({ ...p, representative_phone: e.target.value }))} required />
                </label>
                <label>
                  {copyText('Loại giấy tờ định danh')}
                  <select value={createBizForm.identity_type} onChange={e => setCreateBizForm(p => ({ ...p, identity_type: e.target.value }))}>
                    <option value="CCCD">CCCD</option>
                    <option value="PASSPORT">Hộ chiếu</option>
                    <option value="TAX_ID">Giấy ĐKKD</option>
                  </select>
                </label>
                <label>
                  {copyText('Số giấy tờ đối chiếu gốc')}
                  <input value={createBizForm.identity_reference} onChange={e => setCreateBizForm(p => ({ ...p, identity_reference: e.target.value }))} required />
                </label>

                <fieldset className="resident-form-wide" style={{ border: '1px solid var(--line)', borderRadius: 8, padding: 12 }}>
                  <legend>{copyText('Đặc thù hoạt động thực tế (xác định bộ giấy phép bắt buộc)')}</legend>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14 }}>
                    {[
                      ['packaged_food_only', 'Chỉ bán thực phẩm đóng gói sẵn'],
                      ['has_fresh_or_prepared_food', 'Sơ chế / chế biến thực phẩm tươi sống'],
                      ['has_heat_cooking', 'Nấu nhiệt / bếp gas / hút khói'],
                      ['has_invasive_procedure', 'Thủ thuật xâm lấn / tiêm truyền / laser'],
                      ['is_medical_clinic', 'Phòng khám chuyên khoa'],
                      ['is_pharmacy', 'Nhà thuốc đạt chuẩn GPP'],
                      ['mandatory_sports_enterprise', 'Doanh nghiệp thể thao bắt buộc cấp GCN'],
                      ['structural_or_mep_alteration', 'Can thiệp hệ thống MEP / PCCC tòa nhà'],
                    ].map(([field, label]) => (
                      <label key={field} style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                        <input
                          type="checkbox"
                          checked={Boolean(createBizForm[field])}
                          onChange={e => setCreateBizForm(p => ({ ...p, [field]: e.target.checked }))}
                        />
                        <span>{copyText(label)}</span>
                      </label>
                    ))}
                  </div>
                </fieldset>

                <div className="resident-form-actions resident-form-wide">
                  <button type="submit" className="button-primary" disabled={busy === 'create-biz' || !createBizForm.building_id || !createBizForm.property_node_id}>
                    <Plus size={15} aria-hidden="true" />
                    {busy === 'create-biz' ? copyText('Đang khởi tạo…') : copyText('Tạo hồ sơ cơ sở kinh doanh')}
                  </button>
                </div>
              </form>
            </section>
          )}
        </div>
      )}

      {!loading && tab === 'compliance' && (
        <div className="portal-stack">
          <section className="surface portal-stack">
            <h2>{copyText('Hàng đợi xử lý đình chỉ do giấy phép hết hạn / chứng từ bị cách ly')}</h2>
            {loadErrors.compliance ? (
              <QueueErrorAlert title="Không tải được hàng đợi xử lý đình chỉ" error={loadErrors.compliance} onRetry={reloadAll} />
            ) : complianceTasks.length === 0 ? (
              <p>{copyText('Hiện không có cơ sở nào tồn đọng trong hàng đợi chờ đình chỉ.')}</p>
            ) : (
              complianceTasks.map(task => (
                <article key={task.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10 }}>
                  <div>
                    <strong>{codeLabel(task.kind)} · Cơ sở ID: {task.business_id.slice(0, 8)}</strong>
                    <div><small>Ngày phát hiện: {task.trigger_date} · Hạn xử lý SLA: {task.due_at}</small></div>
                  </div>
                  {isDirector && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      <button type="button" className="button-primary" onClick={() => handleComplianceTaskAction(task, 'SUSPEND_BUSINESS')}>
                        {copyText('Phê duyệt đình chỉ (SUSPEND)')}
                      </button>
                      <button type="button" className="button-secondary" onClick={() => handleComplianceTaskAction(task, 'RESOLVE_RENEWED')}>
                        {copyText('Đóng việc (đã gia hạn hợp lệ)')}
                      </button>
                    </div>
                  )}
                </article>
              ))
            )}
          </section>

          {detail && (
            <section className="surface portal-stack">
              <h2>{phrase('Giấy phép & Chứng từ của {0} ({1})', detail.brand_name, detail.code)}</h2>
              <p>
                {copyText('Giấy phép bắt buộc: ')}
                {(detail.live_compliance?.required_permits || []).map(codeLabel).join(' · ') || '—'}
              </p>
              <div className="portal-stack">
                {(detail.licenses || []).map(lic => (
                  <article key={lic.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10 }}>
                    <div>
                      <strong>{codeLabel(lic.license_type)} · {lic.license_number}</strong>
                      <div><small>{lic.issuing_authority} · Hiệu lực: {lic.effective_from} → {lic.expires_on || copyText('Không thời hạn')}</small></div>
                      <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, marginTop: 8 }}>
                        <span className={statusBadgeTone(lic.verification_status)}>{codeLabel(lic.verification_status)}</span>
                        <span className={statusBadgeTone(lic.ai_preflight_status)}>AI: {codeLabel(lic.ai_preflight_status)}</span>
                      </div>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      {isCommercialAdmin && lic.verification_status === 'PENDING' && (
                        <>
                          <button type="button" className="button-primary" onClick={() => handleLicenseAction(lic, 'VERIFY')}>
                            {copyText('Xác minh hợp lệ')}
                          </button>
                          <button type="button" className="button-secondary" onClick={() => handleLicenseAction(lic, 'REJECT')}>
                            {copyText('Từ chối')}
                          </button>
                        </>
                      )}
                      {isCommercialAdmin && lic.verification_status === 'VERIFIED' && (
                        <button type="button" className="button-secondary" onClick={() => handleLicenseAction(lic, 'REVOKE_LICENSE')}>
                          {copyText('Ghi nhận thu hồi giấy phép')}
                        </button>
                      )}
                      <button
                        type="button"
                        className="button-secondary"
                        onClick={() => client.runCommercialLicensePreflight(lic.id).then(reloadAll).catch(err => notify(errorMessage(err), 'error'))}
                      >
                        <Sparkles size={14} aria-hidden="true" />
                        {copyText('Chạy AI Preflight')}
                      </button>
                    </div>
                  </article>
                ))}
              </div>

              <h3>{copyText('Chứng từ đính kèm')}</h3>
              <div className="portal-stack">
                {(detail.documents || []).map(doc => (
                  <article key={doc.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
                    <div>
                      <strong>{doc.title}</strong>
                      <div><small>{doc.original_name} · {codeLabel(doc.doc_category)} {doc.quarantined ? '· [ĐÃ CÁCH LY]' : ''}</small></div>
                    </div>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap' }}>
                      {!doc.quarantined && (
                        <button
                          type="button"
                          className="button-secondary"
                          onClick={() => client.downloadCommercialDocument(doc.id).then(saveDownloadedFile).catch(err => notify(errorMessage(err), 'error'))}
                        >
                          <Download size={14} aria-hidden="true" />
                          {copyText('Tải xuống')}
                        </button>
                      )}
                      {isCommercialAdmin && (
                        <button
                          type="button"
                          className="button-secondary"
                          onClick={() => client.actionCommercialDocument(doc.id, {
                            action: doc.quarantined ? 'UNQUARANTINE' : 'QUARANTINE',
                            expected_version: doc.version,
                            reason: actionReason.trim() || 'Kiểm soát an toàn chứng từ',
                          }).then(reloadAll).catch(err => notify(errorMessage(err), 'error'))}
                        >
                          {doc.quarantined ? copyText('Gỡ cách ly') : copyText('Cách ly chứng từ')}
                        </button>
                      )}
                    </div>
                  </article>
                ))}
              </div>
            </section>
          )}
        </div>
      )}

      {!loading && tab === 'fitouts' && (
        <section className="surface portal-stack">
          <h2>{copyText('Thẩm định thi công Fit-out & Quyết toán tiền cọc ([SOP-0414])')}</h2>
          {loadErrors.fitouts ? (
            <QueueErrorAlert title="Không tải được danh sách hồ sơ thi công và tiền cọc" error={loadErrors.fitouts} onRetry={reloadAll} />
          ) : tabLoading.fitouts && fitouts.length === 0 ? (
            <p><LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải danh sách hồ sơ thi công…')}</p>
          ) : fitouts.length === 0 ? (
            <p>{copyText('Chưa có hồ sơ đăng ký thi công thương mại nào.')}</p>
          ) : (
            fitouts.map(fit => (
              <article key={fit.id} className="portal-record portal-stack">
                <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
                  <div>
                    <strong>{fit.code} · {fit.title} ({codeLabel(fit.work_type)})</strong>
                    <div><small>{fit.starts_on} → {fit.ends_on} · Nhà thầu: {fit.contractor_name} ({fit.contractor_contact})</small></div>
                  </div>
                  <span className="badge">{codeLabel(fit.status)}</span>
                </div>
                <p>{fit.scope_summary}</p>
                {fit.deposit_required_vnd != null && (
                  <small>
                    Cọc yêu cầu: {formatVndWords(fit.deposit_required_vnd)} · Đã xác nhận thu: {formatVndWords(fit.deposit_paid_vnd)} · Hoàn trả: {formatVndWords(fit.deposit_refunded_vnd)} · Khấu trừ: {formatVndWords(fit.deposit_deducted_vnd)}
                  </small>
                )}
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                  {isCommercialAdmin && fit.status === 'SUBMITTED' && (
                    <button type="button" className="button-primary" onClick={() => handleFitoutAction(fit, 'COMMERCIAL_REVIEW')}>
                      {copyText('Thẩm định thương mại')}
                    </button>
                  )}
                  {isTech && !fit.technical_approved_by_id && ['SUBMITTED', 'COMMERCIAL_REVIEWED'].includes(fit.status) && (
                    <button type="button" className="button-primary" onClick={() => handleFitoutAction(fit, 'TECH_APPROVE')}>
                      {copyText('Duyệt kỹ thuật MEP/PCCC')}
                    </button>
                  )}
                  {isFinance && ['SUBMITTED', 'COMMERCIAL_REVIEWED', 'TECH_APPROVED'].includes(fit.status) && Number(fit.deposit_required_vnd || 0) > 0 && Number(fit.deposit_paid_vnd || 0) < Number(fit.deposit_required_vnd || 0) && (() => {
                    const confirmRef = (confirmDepositRefById[fit.id] || '').trim();
                    const validConfirmRef = confirmRef.length >= 3;
                    return (
                      <div className="portal-record resident-form-grid" style={{ width: '100%' }} data-testid={`fitout-confirm-deposit-form-${fit.id}`}>
                        <div className="resident-form-wide">
                          <strong>{phrase('Xác nhận đã thu đủ cọc thi công ({0})', formatVndWords(fit.deposit_required_vnd))}</strong>
                        </div>
                        <label className="resident-form-wide">
                          {copyText('Mã chứng từ / ủy nhiệm chi thu cọc (bắt buộc)')}
                          <input
                            type="text"
                            required
                            minLength={3}
                            maxLength={150}
                            placeholder={`Ví dụ: UNC-${fit.code}`}
                            value={confirmDepositRefById[fit.id] || ''}
                            onChange={e => setConfirmDepositRefById(prev => ({ ...prev, [fit.id]: e.target.value }))}
                          />
                        </label>
                        {!validConfirmRef && (
                          <div className="resident-form-wide" role="alert">
                            <small>{copyText('Vui lòng nhập mã chứng từ / ủy nhiệm chi thực tế (tối thiểu 3 ký tự).')}</small>
                          </div>
                        )}
                        <div className="resident-form-actions resident-form-wide">
                          <button
                            type="button"
                            className="button-primary"
                            disabled={!validConfirmRef || busy === `fit-${fit.id}-CONFIRM_DEPOSIT`}
                            onClick={() => handleFitoutAction(fit, 'CONFIRM_DEPOSIT', {
                              deposit_paid_vnd: fit.deposit_required_vnd,
                              deposit_reference: confirmRef,
                            })}
                          >
                            {copyText('Kế toán xác nhận đã thu đủ cọc')}
                          </button>
                        </div>
                      </div>
                    );
                  })()}
                  {isDirector && ['COMMERCIAL_REVIEWED', 'TECH_APPROVED'].includes(fit.status) && (
                    <button type="button" className="button-primary" onClick={() => handleFitoutAction(fit, 'APPROVE')}>
                      {copyText('Giám đốc cấp phép thi công')}
                    </button>
                  )}
                  {(isCommercialAdmin || isTech) && fit.status === 'APPROVED' && (
                    <button type="button" className="button-secondary" onClick={() => handleFitoutAction(fit, 'START')}>
                      {copyText('Ghi nhận khởi công')}
                    </button>
                  )}
                  {isTech && ['APPROVED', 'IN_PROGRESS'].includes(fit.status) && (
                    <button type="button" className="button-primary" onClick={() => handleFitoutAction(fit, 'COMPLETE')}>
                      {copyText('Nghiệm thu kỹ thuật hoàn thành')}
                    </button>
                  )}
                  {isFinance && (fit.status === 'COMPLETED' || (['CANCELLED', 'REJECTED'].includes(fit.status) && Number(fit.deposit_paid_vnd || 0) > 0)) && (() => {
                    const paid = Number(fit.deposit_paid_vnd || 0);
                    const draft = getSettleDraft(fit);
                    const deductedNum = draft.deducted === '' ? Number.NaN : Number(draft.deducted);
                    const refundedNum = draft.refunded === '' ? Number.NaN : Number(draft.refunded);
                    const validSplit = Number.isInteger(deductedNum) && Number.isInteger(refundedNum)
                      && deductedNum >= 0 && refundedNum >= 0 && (deductedNum + refundedNum === paid);
                    const cleanRef = draft.reference.trim();
                    const validRef = paid === 0 || cleanRef.length >= 3;
                    return (
                      <div className="portal-record resident-form-grid" style={{ width: '100%' }} data-testid={`fitout-settle-form-${fit.id}`}>
                        <div className="resident-form-wide">
                          <strong>{phrase('Quyết toán tiền cọc thi công (Tổng cọc đã thu: {0})', formatVndWords(paid))}</strong>
                        </div>
                        <label>
                          {copyText('Số tiền khấu trừ (VND)')}
                          <input
                            type="number"
                            min="0"
                            max={paid}
                            step="1"
                            value={draft.deducted}
                            onChange={e => {
                              const raw = e.target.value;
                              const num = raw === '' ? Number.NaN : Number(raw);
                              const nextRefunded = Number.isInteger(num) && num >= 0 && num <= paid ? String(paid - num) : draft.refunded;
                              updateSettleDraft(fit, { deducted: raw, refunded: nextRefunded });
                            }}
                          />
                          <small data-testid={`fitout-deducted-preview-${fit.id}`}>
                            {copyText('Đọc bằng số: ')}<strong>{Number.isFinite(deductedNum) ? formatVndWords(deductedNum) : '—'}</strong>
                          </small>
                        </label>
                        <label>
                          {copyText('Số tiền hoàn trả (VND)')}
                          <input
                            type="number"
                            min="0"
                            max={paid}
                            step="1"
                            value={draft.refunded}
                            onChange={e => updateSettleDraft(fit, { refunded: e.target.value })}
                          />
                          <small data-testid={`fitout-refunded-preview-${fit.id}`}>
                            {copyText('Đọc bằng số: ')}<strong>{Number.isFinite(refundedNum) ? formatVndWords(refundedNum) : '—'}</strong>
                          </small>
                        </label>
                        <label>
                          {copyText('Mã chứng từ / phiếu chi quyết toán')}
                          <input
                            type="text"
                            required={paid > 0}
                            minLength={paid > 0 ? 3 : 0}
                            placeholder={`Ví dụ: PC-${fit.code}`}
                            value={draft.reference}
                            onChange={e => updateSettleDraft(fit, { reference: e.target.value })}
                            maxLength={150}
                          />
                        </label>
                        {!validSplit && (
                          <div className="resident-form-wide" role="alert">
                            <small>{phrase('Tổng hoàn trả và khấu trừ phải bằng đúng tiền cọc đã thu ({0}).', formatVndWords(paid))}</small>
                          </div>
                        )}
                        {!validRef && (
                          <div className="resident-form-wide" role="alert">
                            <small>{copyText('Vui lòng nhập mã phiếu chi / chứng từ quyết toán thực tế (tối thiểu 3 ký tự).')}</small>
                          </div>
                        )}
                        <div className="resident-form-actions resident-form-wide">
                          <button
                            type="button"
                            className="button-primary"
                            disabled={!validSplit || !validRef || busy === `fit-${fit.id}-SETTLE_DEPOSIT`}
                            onClick={() => handleFitoutAction(fit, 'SETTLE_DEPOSIT', {
                              deposit_deducted_vnd: deductedNum,
                              deposit_refunded_vnd: refundedNum,
                              deposit_reference: cleanRef,
                            })}
                          >
                            {fit.status === 'COMPLETED' ? copyText('Xác nhận quyết toán tiền cọc') : copyText('Hoàn trả / quyết toán cọc hồ sơ hủy')}
                          </button>
                        </div>
                      </div>
                    );
                  })()}
                  {(isCommercialAdmin || isTech) && (
                    <button
                      type="button"
                      className="button-secondary"
                      onClick={() => client.runCommercialFitoutCopilot(fit.id).then(res => setFitoutCopilotById(p => ({ ...p, [fit.id]: res }))).catch(err => notify(errorMessage(err), 'error'))}
                    >
                      <Sparkles size={14} aria-hidden="true" />
                      {copyText('AI rà soát rủi ro MEP/PCCC')}
                    </button>
                  )}
                </div>
                {fitoutCopilotById[fit.id] && (
                  <div className="portal-record">
                    <strong>AI Fit-out Copilot:</strong> {fitoutCopilotById[fit.id].executive_summary}
                  </div>
                )}
              </article>
            ))
          )}
        </section>
      )}

      {!loading && tab === 'staff-cards' && (
        <section className="surface portal-stack">
          <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10, alignItems: 'center' }}>
            <h2>{copyText('Quản lý & Tra cứu Thẻ nhân sự cơ sở kinh doanh (MSC-...)')}</h2>
            <label style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
              <Search size={16} aria-hidden="true" />
              <input
                value={cardQuery}
                onChange={e => setCardQuery(e.target.value)}
                placeholder={copyText('Tìm theo mã MSC-... hoặc họ tên')}
              />
            </label>
          </div>
          {loadErrors.staffCards ? (
            <QueueErrorAlert title="Không tải được danh sách thẻ nhân sự" error={loadErrors.staffCards} onRetry={reloadAll} />
          ) : tabLoading.staffCards && staffCards.length === 0 ? (
            <p><LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải danh sách thẻ nhân sự…')}</p>
          ) : staffCards.length === 0 ? (
            <p>{copyText('Không có thẻ nhân sự nào khớp bộ lọc.')}</p>
          ) : (
            staffCards.map(card => (
              <article key={card.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10, alignItems: 'center' }}>
                <div>
                  <strong>{card.card_code} · {card.staff_full_name} ({card.staff_role_title})</strong>
                  <div><small>{card.phone_masked} · Hiệu lực: {card.valid_from} → {card.valid_to} · Khu vực: {(card.access_areas || []).join(', ')}</small></div>
                </div>
                <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8, alignItems: 'center' }}>
                  <span className="badge">{codeLabel(card.status)}</span>
                  {isCommercialAdmin && card.status === 'PENDING' && (
                    <button type="button" className="button-primary" onClick={() => handleStaffCardAction(card, 'APPROVE')}>
                      {copyText('Duyệt cấp thẻ')}
                    </button>
                  )}
                  {isDirector && card.status === 'PENDING' && (
                    <button type="button" className="button-secondary" onClick={() => handleStaffCardAction(card, 'OVERRIDE_QUOTA_APPROVE')}>
                      {copyText('Giám đốc duyệt vượt hạn mức')}
                    </button>
                  )}
                  {(isCommercialAdmin || isSecurity) && card.status === 'ACTIVE' && (
                    <button type="button" className="button-secondary" onClick={() => handleStaffCardAction(card, 'SUSPEND')}>
                      {copyText('Tạm khóa thẻ')}
                    </button>
                  )}
                  {isCommercialAdmin && ['PENDING', 'ACTIVE', 'SUSPENDED'].includes(card.status) && (
                    <button type="button" className="button-secondary" onClick={() => handleStaffCardAction(card, 'REVOKE')}>
                      {copyText('Thu hồi vĩnh viễn')}
                    </button>
                  )}
                </div>
              </article>
            ))
          )}
        </section>
      )}

      {!loading && tab === 'leases' && (
        <section className="surface portal-stack">
          <h2>{copyText('Đối chiếu Mặt bằng Shophouse & Sổ công nợ Hợp đồng thuê')}</h2>
          {loadErrors.leaseLedger ? (
            <QueueErrorAlert title="Không tải được thông tin hợp đồng thuê và sổ công nợ" error={loadErrors.leaseLedger} onRetry={reloadAll} />
          ) : tabLoading.leases && !leaseLedger ? (
            <p><LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải sổ công nợ hợp đồng thuê…')}</p>
          ) : !leaseLedger?.lease ? (
            <p>{copyText('Cơ sở đang chọn chưa liên kết hợp đồng thuê thương mại.')}</p>
          ) : (
            <>
              <dl className="resident-detail-facts">
                <div><dt>{copyText('Hợp đồng')}</dt><dd>{leaseLedger.lease.contract_number || leaseLedger.lease.title}</dd></div>
                <div><dt>{copyText('Bên thuê trên hợp đồng')}</dt><dd>{leaseLedger.lease.party_name || '—'}</dd></div>
                <div><dt>{copyText('Hiệu lực thuê')}</dt><dd>{leaseLedger.lease.starts_on || '—'} → {leaseLedger.lease.ends_on || '—'}</dd></div>
                <div><dt>{copyText('Công nợ còn phải thu')}</dt><dd><strong>{formatVnd(leaseLedger.totals?.outstanding_vnd)}</strong></dd></div>
              </dl>
              {Array.isArray(leaseLedger.ledger_items) && leaseLedger.ledger_items.length > 0 && (
                <div style={{ overflowX: 'auto' }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>{copyText('Kỳ')}</th>
                        <th>{copyText('Khoản mục')}</th>
                        <th>{copyText('Phải thu')}</th>
                        <th>{copyText('Đã thu')}</th>
                        <th>{copyText('Trạng thái')}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {leaseLedger.ledger_items.map(it => (
                        <tr key={it.id}>
                          <td>{it.period_label || it.starts_on}</td>
                          <td>{codeLabel(it.kind)}</td>
                          <td>{formatVnd(it.amount_vnd)}</td>
                          <td>{formatVnd(it.received_vnd)}</td>
                          <td>{codeLabel(it.status)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </>
          )}
        </section>
      )}

      {!loading && tab === 'proposals' && (
        <div className="portal-stack">
          <QueueErrorAlert title="Không tải được báo cáo AI tổng hợp nhu cầu" error={loadErrors.demandSummary} onRetry={reloadAll} />
          {demandSummary && (
            <section className="surface portal-stack" aria-label={copyText('Báo cáo AI tổng hợp nhu cầu tiện ích cư dân')}>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <Sparkles size={18} aria-hidden="true" />
                <h2>{copyText('AI Tổng hợp nhu cầu tiện ích cư dân (Ẩn danh — bảo vệ dữ liệu căn hộ)')}</h2>
              </div>
              <p>{demandSummary.summary_text || copyText('Chưa đủ số lượng đề xuất tối thiểu (≥ 3 đề xuất) để tổng hợp ẩn danh.')}</p>
            </section>
          )}

          <section className="surface portal-stack">
            <h2>{copyText('Danh sách đề xuất & khảo sát hộ cư dân ([SOP-0416])')}</h2>
            {loadErrors.proposals ? (
              <QueueErrorAlert title="Không tải được danh sách đề xuất tiện ích" error={loadErrors.proposals} onRetry={reloadAll} />
            ) : tabLoading.proposals && proposals.length === 0 ? (
              <p><LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải danh sách đề xuất tiện ích…')}</p>
            ) : proposals.length === 0 ? (
              <p>{copyText('Chưa có đề xuất tiện ích nào từ cư dân.')}</p>
            ) : (
              proposals.map(prop => (
                <article key={prop.id} className="portal-record portal-stack">
                  <div style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 8 }}>
                    <div>
                      <strong>{prop.code} · {prop.title} ({codeLabel(prop.category)})</strong>
                      <div>
                        <small>
                          {prop.progress_label || phrase('{0} căn hộ ủng hộ, mốc khảo sát {1} căn hộ', prop.supported_units_count ?? 0, prop.survey_threshold_units ?? 20)}
                          {prop.target_building_code ? ` · Tòa ${prop.target_building_code}` : ' · Toàn khu'}
                        </small>
                      </div>
                    </div>
                    <span className="badge">{codeLabel(prop.status)}</span>
                  </div>
                  <p>{prop.description}</p>
                  {isCommercialAdmin && (
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                      <button type="button" className="button-secondary" onClick={() => handleProposalAction(prop, 'UNDER_STUDY')}>
                        {copyText('Đưa vào khảo sát khả thi')}
                      </button>
                      <button type="button" className="button-primary" onClick={() => handleProposalAction(prop, 'LEASING_OPEN')}>
                        {copyText('Mở mời thầu mặt bằng')}
                      </button>
                      {selectedId && (
                        <button type="button" className="button-primary" onClick={() => handleProposalAction(prop, 'FULFILLED', selectedId)}>
                          {copyText('Đánh dấu Đã đáp ứng bởi cơ sở đang chọn')}
                        </button>
                      )}
                      <button type="button" className="button-secondary" onClick={() => handleProposalAction(prop, 'ARCHIVED')}>
                        {copyText('Lưu trữ')}
                      </button>
                    </div>
                  )}
                </article>
              ))
            )}
          </section>
        </div>
      )}

      {!loading && tab === 'policies' && (
        <div className="portal-stack">
          {isCommercialAdmin && (
            <section className="surface portal-stack">
              <h2>{copyText('Ban hành phiên bản Chính sách ngành hàng mới ([PL-0404])')}</h2>
              <form className="resident-form-grid" onSubmit={handleCreatePolicy}>
                <label>
                  {copyText('Ngành hàng')}
                  <select value={policyForm.category} onChange={e => setPolicyForm(p => ({ ...p, category: e.target.value }))}>
                    {COMMERCIAL_CATEGORIES.map(([val, label]) => <option key={val} value={val}>{copyText(label)}</option>)}
                  </select>
                </label>
                <label>
                  {copyText('Phiên bản chính sách')}
                  <input type="number" min="1" value={policyForm.policy_version} onChange={e => setPolicyForm(p => ({ ...p, policy_version: e.target.value }))} required />
                </label>
                <label>
                  {copyText('Ngày bắt đầu hiệu lực')}
                  <input type="date" value={policyForm.effective_from} onChange={e => setPolicyForm(p => ({ ...p, effective_from: e.target.value }))} required />
                </label>
                <label>
                  {copyText('Mốc khảo sát hộ cư dân')}
                  <input type="number" min="1" value={policyForm.survey_vote_threshold} onChange={e => setPolicyForm(p => ({ ...p, survey_vote_threshold: e.target.value }))} required />
                </label>
                <label className="resident-form-wide">
                  {copyText('Căn cứ pháp lý & quy chế áp dụng')}
                  <input value={policyForm.legal_basis} onChange={e => setPolicyForm(p => ({ ...p, legal_basis: e.target.value }))} required />
                </label>
                <div className="resident-form-actions resident-form-wide">
                  <button type="submit" className="button-primary" disabled={busy === 'create-policy'}>
                    {copyText('Lưu dự thảo chính sách')}
                  </button>
                </div>
              </form>
            </section>
          )}

          <section className="surface portal-stack">
            <h2>{copyText('Danh mục phiên bản Chính sách ngành hàng')}</h2>
            {loadErrors.policies ? (
              <QueueErrorAlert title="Không tải được danh mục chính sách ngành hàng" error={loadErrors.policies} onRetry={reloadAll} />
            ) : tabLoading.policies && policies.length === 0 ? (
              <p><LoaderCircle className="request-spinner" size={16} aria-hidden="true" /> {copyText('Đang tải danh mục chính sách ngành hàng…')}</p>
            ) : policies.length === 0 ? (
              <p>{copyText('Chưa có phiên bản chính sách ngành hàng nào.')}</p>
            ) : policies.map(pol => (
              <article key={pol.id} className="portal-record" style={{ display: 'flex', flexWrap: 'wrap', justifyContent: 'space-between', gap: 10 }}>
                <div>
                  <strong>{codeLabel(pol.category)} · v{pol.policy_version}</strong>
                  <div><small>Hiệu lực: {pol.effective_from} → {pol.effective_to || copyText('Đang áp dụng')} · Mốc khảo sát: {pol.survey_vote_threshold} căn hộ</small></div>
                  <div><small>{pol.legal_basis}</small></div>
                </div>
                <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                  <span className="badge">{codeLabel(pol.status)}</span>
                  {isDirector && pol.status === 'DRAFT' && (
                    <button type="button" className="button-primary" onClick={() => handlePolicyAction(pol, 'APPROVE')}>
                      {copyText('Giám đốc phê duyệt hiệu lực')}
                    </button>
                  )}
                  {isDirector && pol.status === 'APPROVED' && (
                    <button type="button" className="button-secondary" onClick={() => handlePolicyAction(pol, 'RETIRE')}>
                      {copyText('Ngưng hiệu lực (RETIRE)')}
                    </button>
                  )}
                </div>
              </article>
            ))}
          </section>
        </div>
      )}
    </div>
  );
}
