import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import {
  Building2, CheckCircle2, Clock, Compass, Gift, MessageSquareWarning,
  Plus, RefreshCw, Search, ShieldCheck, Sparkles, Store, ThumbsUp, Undo2, X,
} from 'lucide-react';
import { codeLabel, errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { createIdempotencyKeyStore } from '../services/idempotencyAttempt.js';
import { Badge, Field, Page, State } from './PortalPanels';
import { DraftTranslationBar, TranslatedRecord } from './TranslationControls';

export const COMMERCIAL_CATEGORIES = [
  ['GYM', 'Phòng Gym & Thể hình'],
  ['SUPERMARKET', 'Siêu thị & Thực phẩm'],
  ['CLINIC', 'Phòng khám & Nhà thuốc'],
  ['FNB', 'Ẩm thực & Cà phê'],
  ['BEAUTY_SPA', 'Thẩm mỹ & Spa'],
  ['EDUCATION', 'Giáo dục & Kỹ năng'],
  ['RETAIL', 'Bán lẻ & Tiện ích'],
  ['OTHER', 'Dịch vụ khác'],
];

const DAY_LABELS = [
  ['mon', 'Thứ 2'],
  ['tue', 'Thứ 3'],
  ['wed', 'Thứ 4'],
  ['thu', 'Thứ 5'],
  ['fri', 'Thứ 6'],
  ['sat', 'Thứ 7'],
  ['sun', 'Chủ nhật'],
  ['daily', 'Hằng ngày'],
];

function openStateBadgeStyle(openState) {
  if (openState === 'OPEN_NOW') {
    return { background: 'var(--badge-emerald-bg)', color: 'var(--badge-emerald-ink)', borderColor: 'var(--badge-emerald-line)' };
  }
  if (openState === 'CLOSING_SOON') {
    return { background: 'var(--badge-amber-bg)', color: 'var(--badge-amber-ink)', borderColor: 'var(--badge-amber-line)' };
  }
  return { background: 'var(--surface-subtle)', color: 'var(--muted)', borderColor: 'var(--line)' };
}

export function ResidentCommercialQuickStrip({ client, unitId, onOpenCommercial }) {
  const [state, setState] = useState({ items: [], loading: true });

  useEffect(() => {
    if (!client?.getResidentBusinessRecommendations) {
      setState({ items: [], loading: false });
      return undefined;
    }
    const controller = new AbortController();
    client.getResidentBusinessRecommendations({ unitId: unitId || undefined, limit: 3, signal: controller.signal })
      .then(res => {
        if (!controller.signal.aborted) {
          setState({ items: Array.isArray(res?.items) ? res.items : [], loading: false });
        }
      })
      .catch(() => {
        if (!controller.signal.aborted) setState({ items: [], loading: false });
      });
    return () => controller.abort();
  }, [client, unitId]);

  if (state.loading || !state.items.length) {
    return (
      <section className="surface portal-record" aria-label={copyText('Tiện ích & Cửa hàng nội khu')}>
        <div className="portal-record-head">
          <h2><Store size={18} aria-hidden="true" />{copyText('Tiện ích & Cửa hàng nội khu')}</h2>
          {onOpenCommercial && (
            <button type="button" className="button-secondary" onClick={onOpenCommercial}>
              {copyText('Mở danh bạ & Đề xuất tiện ích')}
            </button>
          )}
        </div>
        <p>{copyText('Tra cứu cơ sở kinh doanh đã xác minh giấy phép và bình chọn mở thêm tiện ích mới cho tòa nhà.')}</p>
      </section>
    );
  }

  return (
    <section className="surface portal-record" aria-label={copyText('Gợi ý tiện ích nội khu cho căn hộ')}>
      <div className="portal-record-head">
        <h2><Sparkles size={18} aria-hidden="true" />{copyText('Cửa hàng & Ưu đãi nội khu gợi ý cho bạn')}</h2>
        {onOpenCommercial && (
          <button type="button" className="button-secondary" onClick={onOpenCommercial}>
            {copyText('Xem tất cả & Bình chọn tiện ích')}
          </button>
        )}
      </div>
      <div className="portal-grid">
        {state.items.map(store => (
          <article key={store.id} className="portal-payment-card is-primary">
            <div className="portal-payment-card-heading">
              <Store size={17} aria-hidden="true" />
              <strong>{store.brand_name}</strong>
            </div>
            <small>{codeLabel(store.category)} · {[store.building_code, store.floor_label].filter(Boolean).join(' · ') || copyText('Nội khu')}</small>
            {store.resident_perk && <p><Gift size={14} aria-hidden="true" /> {store.resident_perk}</p>}
            {store.recommendation_reasons?.length > 0 && (
              <small>{store.recommendation_reasons.join(' · ')}</small>
            )}
          </article>
        ))}
      </div>
    </section>
  );
}

export function ResidentCommercialPanel({
  client,
  unitId,
  units = [],
  onSelectUnit,
  onComplainAboutStore,
  onOpenAssistant,
}) {
  const [subTab, setSubTab] = useState('directory');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [buildingOnly, setBuildingOnly] = useState(false);
  const [searchQuery, setSearchQuery] = useState('');
  const [refreshTick, setRefreshTick] = useState(0);

  const [recState, setRecState] = useState({ items: [], context: null, loading: true, error: null });
  const [dirState, setDirState] = useState({ items: [], loading: true, error: null });
  const [selectedStore, setSelectedStore] = useState(null);

  const [propState, setPropState] = useState({ items: [], loading: true, error: null });
  const [propStatusFilter, setPropStatusFilter] = useState('');
  const [showCreateForm, setShowCreateForm] = useState(false);
  const [proposalUnitId, setProposalUnitId] = useState(unitId || units[0]?.id || '');
  const [proposalForm, setProposalForm] = useState({
    category: 'CLINIC',
    scopeMode: 'BUILDING',
    title: '',
    description: '',
    preferred_hours_note: '',
  });
  const [similarState, setSimilarState] = useState({ items: [], checked: false, loading: false });
  const [actionBusy, setActionBusy] = useState('');
  const [actionFeedback, setActionFeedback] = useState(null);

  useEffect(() => {
    if (unitId) setProposalUnitId(unitId);
    else if (units[0]?.id) setProposalUnitId(prev => prev || units[0].id);
  }, [unitId, units]);

  const activeUnit = useMemo(
    () => units.find(u => u.id === (proposalUnitId || unitId)) || units[0] || null,
    [units, proposalUnitId, unitId],
  );
  const activeBuildingId = activeUnit?.building_id || '';

  useEffect(() => {
    const controller = new AbortController();
    setRecState(prev => ({ ...prev, loading: true, error: null }));
    client.getResidentBusinessRecommendations({
      unitId: activeUnit?.id || undefined,
      limit: 4,
      signal: controller.signal,
    }).then(res => {
      if (!controller.signal.aborted) {
        setRecState({
          items: Array.isArray(res?.items) ? res.items : [],
          context: res?.context || null,
          loading: false,
          error: null,
        });
      }
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setRecState({ items: [], context: null, loading: false, error });
      }
    });
    return () => controller.abort();
  }, [client, activeUnit?.id, refreshTick]);

  useEffect(() => {
    const controller = new AbortController();
    setDirState(prev => ({ ...prev, loading: true, error: null }));
    client.listResidentBusinesses({
      category: categoryFilter || undefined,
      buildingId: buildingOnly && activeBuildingId ? activeBuildingId : undefined,
      q: searchQuery.trim() || undefined,
      signal: controller.signal,
    }).then(res => {
      if (!controller.signal.aborted) {
        const items = Array.isArray(res?.items) ? res.items : [];
        setDirState({ items, loading: false, error: null });
        setSelectedStore(prev => (prev ? items.find(x => x.id === prev.id) || null : null));
      }
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setDirState({ items: [], loading: false, error });
      }
    });
    return () => controller.abort();
  }, [client, categoryFilter, buildingOnly, activeBuildingId, searchQuery, refreshTick]);

  useEffect(() => {
    const controller = new AbortController();
    setPropState(prev => ({ ...prev, loading: true, error: null }));
    client.listResidentAmenityProposals({
      unitId: activeUnit?.id || undefined,
      status: propStatusFilter || undefined,
      signal: controller.signal,
    }).then(res => {
      if (!controller.signal.aborted) {
        setPropState({
          items: Array.isArray(res?.items) ? res.items : [],
          loading: false,
          error: null,
        });
      }
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setPropState({ items: [], loading: false, error });
      }
    });
    return () => controller.abort();
  }, [client, activeUnit?.id, propStatusFilter, refreshTick]);

  const refreshAll = useCallback(() => {
    setActionFeedback(null);
    setRefreshTick(v => v + 1);
  }, []);
  const idemRef = useRef(null);
  if (!idemRef.current) idemRef.current = createIdempotencyKeyStore();

  const handleCheckSimilar = async () => {
    if (!activeUnit?.id || proposalForm.title.trim().length < 5 || proposalForm.description.trim().length < 10) {
      setActionFeedback({ type: 'error', text: 'Vui lòng nhập tiêu đề (tối thiểu 5 ký tự) và mô tả nhu cầu (tối thiểu 10 ký tự) trước khi kiểm tra trùng.' });
      return;
    }
    setSimilarState({ items: [], checked: false, loading: true });
    setActionFeedback(null);
    try {
      const res = await client.checkSimilarAmenityProposals({
        unit_id: activeUnit.id,
        target_building_id: proposalForm.scopeMode === 'BUILDING' ? activeUnit.building_id : null,
        category: proposalForm.category,
        title: proposalForm.title.trim(),
        description: proposalForm.description.trim(),
      });
      setSimilarState({ items: Array.isArray(res?.items) ? res.items : [], checked: true, loading: false });
    } catch (error) {
      setSimilarState({ items: [], checked: false, loading: false });
      setActionFeedback({ type: 'error', text: errorMessage(error) });
    }
  };

  const handleCreateProposal = async event => {
    event.preventDefault();
    if (!activeUnit?.id) {
      setActionFeedback({ type: 'error', text: 'Cần chọn căn hộ đại diện để gửi đề xuất tiện ích.' });
      return;
    }
    if (proposalForm.title.trim().length < 5 || proposalForm.description.trim().length < 10) {
      setActionFeedback({ type: 'error', text: 'Tiêu đề cần ít nhất 5 ký tự và mô tả nhu cầu cần ít nhất 10 ký tự.' });
      return;
    }
    setActionBusy('create-proposal');
    setActionFeedback(null);
    const payload = {
      unit_id: activeUnit.id,
      target_building_id: proposalForm.scopeMode === 'BUILDING' ? activeUnit.building_id : null,
      category: proposalForm.category,
      title: proposalForm.title.trim(),
      description: proposalForm.description.trim(),
      preferred_hours_note: proposalForm.preferred_hours_note.trim() || null,
    };
    const idempotencyKey = idemRef.current.getKey('create-proposal', 'prop', payload);
    try {
      const created = await client.createResidentAmenityProposal(payload, { idempotencyKey });
      idemRef.current.clear('create-proposal');
      setProposalForm({ category: 'CLINIC', scopeMode: 'BUILDING', title: '', description: '', preferred_hours_note: '' });
      setSimilarState({ items: [], checked: false, loading: false });
      setShowCreateForm(false);
      setRefreshTick(v => v + 1);
      setActionFeedback({
        type: 'notice',
        text: `Đã đăng đề xuất ${created.code} và ghi nhận 1 phiếu ủng hộ của căn ${activeUnit.unit_number}.`,
      });
    } catch (error) {
      setActionFeedback({ type: 'error', text: errorMessage(error) });
    } finally {
      setActionBusy('');
    }
  };

  const handleToggleVote = async proposal => {
    if (!activeUnit?.id) {
      setActionFeedback({ type: 'error', text: 'Cần chọn căn hộ để bình chọn.' });
      return;
    }
    setActionBusy(`vote-${proposal.id}`);
    setActionFeedback(null);
    try {
      const updated = proposal.viewer_unit_supported
        ? await client.withdrawResidentAmenityVote(proposal.id, activeUnit.id)
        : await client.castResidentAmenityVote(proposal.id, activeUnit.id);
      setPropState(prev => ({
        ...prev,
        items: prev.items.map(it => (it.id === updated.id ? updated : it)),
      }));
      setActionFeedback({
        type: 'notice',
        text: updated.viewer_unit_supported
          ? `Đã ghi nhận phiếu ủng hộ của căn ${activeUnit.unit_number} (${updated.progress_label}).`
          : `Đã rút phiếu ủng hộ của căn ${activeUnit.unit_number} (${updated.progress_label}).`,
      });
    } catch (error) {
      setActionFeedback({ type: 'error', text: errorMessage(error) });
    } finally {
      setActionBusy('');
    }
  };

  return (
    <Page
      title="Tiện ích & Cửa hàng nội khu"
      description="Danh bạ cơ sở kinh doanh đã được Ban quản lý xác minh giấy phép theo thời gian thực và kênh đề xuất tiện ích mới theo hộ gia đình."
      onRefresh={refreshAll}
    >
      <div className="portal-actions" role="tablist" aria-label={copyText('Chế độ xem tiện ích thương mại')}>
        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'directory'}
          className={subTab === 'directory' ? 'resident-primary' : 'button-secondary'}
          onClick={() => setSubTab('directory')}
        >
          <Store size={16} aria-hidden="true" /> {copyText('Danh bạ cửa hàng & Ưu đãi')} ({dirState.items.length})
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={subTab === 'proposals'}
          className={subTab === 'proposals' ? 'resident-primary' : 'button-secondary'}
          onClick={() => setSubTab('proposals')}
        >
          <ThumbsUp size={16} aria-hidden="true" /> {copyText('Đề xuất & Bình chọn tiện ích')} ({propState.items.length})
        </button>
      </div>

      {actionFeedback && (
        <div
          className={actionFeedback.type === 'error' ? 'portal-error' : 'portal-notice'}
          role={actionFeedback.type === 'error' ? 'alert' : 'status'}
        >
          <p>{actionFeedback.text}</p>
        </div>
      )}

      {subTab === 'directory' && (
        <>
          {recState.items.length > 0 && (
            <section className="surface portal-record" aria-label={copyText('Gợi ý thông minh cho căn hộ')}>
              <div className="portal-record-head">
                <h2>
                  <Sparkles size={18} aria-hidden="true" />
                  {copyText('Gợi ý phù hợp cho bạn ngay lúc này')}
                </h2>
                {recState.context?.building_code && (
                  <span className="portal-badge">{phrase('Ưu tiên quanh {0}', recState.context.building_code)}</span>
                )}
              </div>
              <div className="portal-grid">
                {recState.items.map(store => (
                  <article key={store.id} className="portal-payment-card is-primary">
                    <div className="portal-payment-card-heading">
                      <Store size={17} aria-hidden="true" />
                      <strong>{store.brand_name}</strong>
                    </div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 6 }}>
                      <span className="portal-badge" style={openStateBadgeStyle(store.open_state)}>
                        {codeLabel(store.open_state)}
                      </span>
                      <span className="portal-badge status-configured">
                        <ShieldCheck size={13} aria-hidden="true" /> {copyText('Đã xác minh giấy phép')}
                      </span>
                    </div>
                    <small>{codeLabel(store.category)} · {[store.building_code, store.floor_label].filter(Boolean).join(' · ') || copyText('Nội khu')}</small>
                    {store.resident_perk && (
                      <p style={{ fontWeight: 600, color: 'var(--primary)' }}>
                        <Gift size={14} aria-hidden="true" /> {store.resident_perk}
                      </p>
                    )}
                    {store.recommendation_reasons?.length > 0 && (
                      <small>{store.recommendation_reasons.join(' · ')}</small>
                    )}
                    <button
                      type="button"
                      className="button-secondary portal-payment-action"
                      onClick={() => setSelectedStore(store)}
                    >
                      {copyText('Xem chi tiết & Chỉ dẫn đường đi')}
                    </button>
                  </article>
                ))}
              </div>
            </section>
          )}

          <section className="surface portal-form" aria-label={copyText('Bộ lọc danh bạ cửa hàng')}>
            <div className="portal-grid">
              <Field label="Tìm theo tên cửa hàng, dịch vụ, ưu đãi">
                <input
                  type="search"
                  value={searchQuery}
                  onChange={e => setSearchQuery(e.target.value)}
                  placeholder={copyText('Ví dụ: gym, yoga, nhà thuốc, siêu thị, giảm giá…')}
                />
              </Field>
              <Field label="Nhóm ngành dịch vụ">
                <select value={categoryFilter} onChange={e => setCategoryFilter(e.target.value)}>
                  <option value="">{copyText('Tất cả ngành hàng')}</option>
                  {COMMERCIAL_CATEGORIES.map(([code, label]) => (
                    <option key={code} value={code}>{copyText(label)}</option>
                  ))}
                </select>
              </Field>
              {activeBuildingId && (
                <div className="portal-permissions" style={{ display: 'flex', alignItems: 'center' }}>
                  <label>
                    <input
                      type="checkbox"
                      checked={buildingOnly}
                      onChange={e => setBuildingOnly(e.target.checked)}
                    />
                    <span>{phrase('Chỉ hiện cửa hàng tại tòa của căn {0}', activeUnit?.unit_number || '')}</span>
                  </label>
                </div>
              )}
            </div>
          </section>

          <State state={{ loading: dirState.loading, error: dirState.error, refresh: refreshAll }} />

          {selectedStore && (
            <section className="surface portal-record" aria-label={copyText('Chi tiết cơ sở kinh doanh')}>
              <TranslatedRecord
                client={client}
                resourceType="COMMERCIAL_BUSINESS"
                resourceId={selectedStore.id}
                version={selectedStore.version || 1}
                unitId={activeUnit?.id}
                original={{
                  title: selectedStore.brand_name,
                  description: selectedStore.description || '',
                  resident_perk: selectedStore.resident_perk || '',
                  wayfinding_note: selectedStore.wayfinding_note || '',
                }}
              >
                {({ values, controls }) => (
                  <>
                    <div className="portal-record-head">
                      <div>
                        <small>{selectedStore.code} · {codeLabel(selectedStore.category)}</small>
                        <h2><Store size={19} aria-hidden="true" /> {values.title}</h2>
                      </div>
                      <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                        <span className="portal-badge" style={openStateBadgeStyle(selectedStore.open_state)}>
                          <Clock size={13} aria-hidden="true" /> {codeLabel(selectedStore.open_state)}
                        </span>
                        {selectedStore.verified_badge && (
                          <span className="portal-badge status-configured">
                            <CheckCircle2 size={13} aria-hidden="true" /> {copyText('BQL đã xác minh giấy phép còn hiệu lực')}
                          </span>
                        )}
                        <button
                          type="button"
                          className="button-secondary"
                          aria-label={copyText('Đóng chi tiết cửa hàng')}
                          onClick={() => setSelectedStore(null)}
                        >
                          <X size={16} aria-hidden="true" /> {copyText('Đóng')}
                        </button>
                      </div>
                    </div>

                    {controls}

                    {values.description && <p>{values.description}</p>}

                    {values.resident_perk && (
                      <div className="portal-payment-balance">
                        <Gift size={18} aria-hidden="true" />
                        <span>{copyText('Ưu đãi dành riêng cho cư dân:')}</span>
                        <strong>{values.resident_perk}</strong>
                      </div>
                    )}

                    <dl className="portal-facts">
                      <div>
                        <dt>{copyText('Vị trí mặt bằng')}</dt>
                        <dd>{[selectedStore.building_name || selectedStore.building_code, selectedStore.floor_label, selectedStore.space_name].filter(Boolean).join(' · ') || copyText('Khu thương mại chân đế')}</dd>
                      </div>
                      <div>
                        <dt>{copyText('Hướng dẫn di chuyển')}</dt>
                        <dd><Compass size={14} aria-hidden="true" /> {values.wayfinding_note || copyText('Đi theo biển chỉ dẫn sảnh thương mại tầng đế.')}</dd>
                      </div>
                      <div>
                        <dt>{copyText('Hotline phục vụ cư dân')}</dt>
                        <dd>{selectedStore.hotline || copyText('Liên hệ quầy lễ tân tòa nhà')}</dd>
                      </div>
                      <div>
                        <dt>{copyText('Giấy phép bắt buộc đã xác minh')}</dt>
                        <dd>{phrase('{0} giấy phép đang còn hiệu lực', selectedStore.verified_permit_count || 1)}</dd>
                      </div>
                    </dl>

                    {selectedStore.operating_hours && Object.keys(selectedStore.operating_hours).length > 0 && (
                      <div className="portal-detail">
                        <strong>{copyText('Khung giờ hoạt động (GMT+7)')}</strong>
                        <dl className="portal-facts" style={{ marginTop: 8 }}>
                          {DAY_LABELS.filter(([key]) => selectedStore.operating_hours[key]).map(([key, label]) => (
                            <div key={key}>
                              <dt>{copyText(label)}</dt>
                              <dd>{selectedStore.operating_hours[key]}</dd>
                            </div>
                          ))}
                        </dl>
                      </div>
                    )}

                    <div className="portal-actions">
                      {onComplainAboutStore && (
                        <button
                          type="button"
                          className="button-secondary"
                          onClick={() => onComplainAboutStore(selectedStore)}
                        >
                          <MessageSquareWarning size={16} aria-hidden="true" />
                          {copyText('Gửi phản ánh dịch vụ / tiếng ồn về cơ sở này')}
                        </button>
                      )}
                      {onOpenAssistant && (
                        <button type="button" className="button-secondary" onClick={onOpenAssistant}>
                          <Sparkles size={16} aria-hidden="true" />
                          {copyText('Hỏi GreenAssistant về quy định tiện ích')}
                        </button>
                      )}
                    </div>
                  </>
                )}
              </TranslatedRecord>
            </section>
          )}

          {!dirState.loading && !dirState.error && (
            dirState.items.length === 0 ? (
              <p className="surface portal-empty">
                {copyText('Chưa có cơ sở kinh doanh nào khớp bộ lọc hiện tại (chỉ các cơ sở đủ giấy phép còn hiệu lực mới xuất hiện trên danh bạ).')}
              </p>
            ) : (
              <div className="portal-grid" data-testid="resident-business-grid">
                {dirState.items.map(store => (
                  <article key={store.id} className="surface portal-record">
                    <div className="portal-record-head">
                      <div>
                        <small>{store.code} · {codeLabel(store.category)}</small>
                        <h3><Store size={17} aria-hidden="true" /> {store.brand_name}</h3>
                      </div>
                      <span className="portal-badge" style={openStateBadgeStyle(store.open_state)}>
                        {codeLabel(store.open_state)}
                      </span>
                    </div>
                    <p>{store.description || copyText('Cơ sở thương mại phục vụ cư dân nội khu.')}</p>
                    <small>
                      <Building2 size={13} aria-hidden="true" />{' '}
                      {[store.building_name || store.building_code, store.floor_label].filter(Boolean).join(' · ') || copyText('Nội khu')}
                    </small>
                    {store.resident_perk && (
                      <p style={{ marginTop: 8, fontWeight: 600, color: 'var(--primary)' }}>
                        <Gift size={14} aria-hidden="true" /> {store.resident_perk}
                      </p>
                    )}
                    <div className="portal-actions">
                      <button type="button" className="button-secondary" onClick={() => setSelectedStore(store)}>
                        {copyText('Xem chi tiết')}
                      </button>
                    </div>
                  </article>
                ))}
              </div>
            )
          )}
        </>
      )}

      {subTab === 'proposals' && (
        <>
          <section className="portal-terms">
            <strong>{copyText('Quy tắc bình chọn minh bạch theo hộ gia đình: ')}</strong>
            <span>
              {copyText('Mỗi căn hộ có tối đa 1 phiếu ủng hộ cho mỗi đề xuất (1 căn hộ = 1 phiếu). Đề xuất đạt mốc khảo sát 20 căn hộ sẽ được Phòng Kinh doanh đưa vào danh mục khảo sát mặt bằng và mời gọi thương hiệu.')}
            </span>
          </section>

          <div className="surface portal-form">
            <div className="portal-record-head">
              <div>
                <h2>{copyText('Cộng đồng đề xuất tiện ích còn thiếu')}</h2>
                <p>{copyText('Chọn căn hộ đại diện để bình chọn hoặc đề xuất loại hình dịch vụ bạn mong muốn có thêm tại khu đô thị.')}</p>
              </div>
              <button
                type="button"
                className="resident-primary"
                onClick={() => setShowCreateForm(v => !v)}
              >
                <Plus size={16} aria-hidden="true" />
                {copyText(showCreateForm ? 'Ẩn biểu mẫu đề xuất' : 'Đề xuất tiện ích mới')}
              </button>
            </div>

            <div className="portal-grid">
              <Field label="Căn hộ đại diện bình chọn">
                <select
                  aria-label={copyText('Căn hộ đại diện bình chọn')}
                  value={activeUnit?.id || ''}
                  onChange={e => {
                    setProposalUnitId(e.target.value);
                    onSelectUnit?.(e.target.value);
                  }}
                >
                  {units.map(u => (
                    <option key={u.id} value={u.id}>{u.unit_number} · {u.building_name}</option>
                  ))}
                </select>
              </Field>
              <Field label="Lọc theo trạng thái xử lý">
                <select value={propStatusFilter} onChange={e => setPropStatusFilter(e.target.value)}>
                  <option value="">{copyText('Tất cả đề xuất')}</option>
                  <option value="OPEN">{copyText('Đang mở lấy ý kiến')}</option>
                  <option value="UNDER_STUDY">{copyText('Đang khảo sát mặt bằng')}</option>
                  <option value="LEASING_OPEN">{copyText('Đang mời gọi đơn vị thuê')}</option>
                  <option value="FULFILLED">{copyText('Đã mở cửa hàng phục vụ')}</option>
                  <option value="NOT_FEASIBLE">{copyText('Chưa khả thi kỹ thuật / mặt bằng')}</option>
                </select>
              </Field>
            </div>

            {showCreateForm && (
              <form className="portal-action-form" onSubmit={handleCreateProposal}>
                <h3>{copyText('Gửi đề xuất mở thêm tiện ích thương mại')}</h3>
                <div className="portal-grid">
                  <Field label="Nhóm ngành đề xuất">
                    <select
                      value={proposalForm.category}
                      onChange={e => setProposalForm(prev => ({ ...prev, category: e.target.value }))}
                    >
                      {COMMERCIAL_CATEGORIES.map(([code, label]) => (
                        <option key={code} value={code}>{copyText(label)}</option>
                      ))}
                    </select>
                  </Field>
                  <Field label="Phạm vi đề xuất">
                    <select
                      value={proposalForm.scopeMode}
                      onChange={e => setProposalForm(prev => ({ ...prev, scopeMode: e.target.value }))}
                    >
                      <option value="BUILDING">{phrase('Tại tòa của căn {0}', activeUnit?.unit_number || '')}</option>
                      <option value="SITE">{copyText('Toàn khu đô thị')}</option>
                    </select>
                  </Field>
                  <Field label="Khung giờ phục vụ mong muốn (không bắt buộc)">
                    <input
                      value={proposalForm.preferred_hours_note}
                      onChange={e => setProposalForm(prev => ({ ...prev, preferred_hours_note: e.target.value }))}
                      maxLength={200}
                      placeholder={copyText('Ví dụ: 06:30 - 22:30 hằng ngày')}
                    />
                  </Field>
                </div>
                <Field label="Tiêu đề đề xuất">
                  <input
                    value={proposalForm.title}
                    onChange={e => setProposalForm(prev => ({ ...prev, title: e.target.value }))}
                    minLength={5}
                    maxLength={200}
                    required
                    placeholder={copyText('Ví dụ: Mở thêm Nhà thuốc đạt chuẩn GPP phục vụ tối muộn')}
                  />
                </Field>
                <Field label="Mô tả nhu cầu thực tế của cư dân">
                  <textarea
                    rows={3}
                    value={proposalForm.description}
                    onChange={e => setProposalForm(prev => ({ ...prev, description: e.target.value }))}
                    minLength={10}
                    maxLength={4000}
                    required
                    placeholder={copyText('Nêu nhu cầu sử dụng của các hộ gia đình để Ban quản lý làm căn cứ mời gọi đối tác…')}
                  />
                </Field>
                <DraftTranslationBar
                  client={client}
                  text={proposalForm.description}
                  suggestedTargetLanguage="vi"
                  onReplace={val => setProposalForm(prev => ({ ...prev, description: val }))}
                  onAppendBilingual={val => setProposalForm(prev => ({ ...prev, description: val }))}
                />

                {similarState.checked && (
                  <div className="surface" style={{ padding: 12, borderRadius: 10 }}>
                    {similarState.items.length === 0 ? (
                      <small>{copyText('Chưa có đề xuất tương tự đang mở — bạn có thể đăng đề xuất mới ngay bên dưới.')}</small>
                    ) : (
                      <>
                        <strong>{copyText('Phát hiện đề xuất tương tự đang lấy ý kiến — bạn có thể dồn phiếu ủng hộ để sớm đạt mốc khảo sát:')}</strong>
                        <div className="portal-records" style={{ marginTop: 8 }}>
                          {similarState.items.map(sim => (
                            <div key={sim.id} className="person-lookup-row">
                              <div className="person-summary">
                                <strong>{sim.code} · {sim.title}</strong>
                                <small>{sim.progress_label}</small>
                              </div>
                              {!sim.viewer_unit_supported && (
                                <button
                                  type="button"
                                  className="button-secondary"
                                  disabled={Boolean(actionBusy)}
                                  onClick={() => handleToggleVote(sim)}
                                >
                                  <ThumbsUp size={15} aria-hidden="true" /> {copyText('Ủng hộ đề xuất này')}
                                </button>
                              )}
                            </div>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                )}

                <div className="portal-actions">
                  <button
                    type="button"
                    className="button-secondary"
                    disabled={similarState.loading || Boolean(actionBusy)}
                    onClick={handleCheckSimilar}
                  >
                    <Search size={15} aria-hidden="true" />
                    {copyText(similarState.loading ? 'Đang kiểm tra…' : 'Kiểm tra đề xuất tương tự (AI)')}
                  </button>
                  <button
                    type="submit"
                    className="resident-primary"
                    disabled={actionBusy === 'create-proposal'}
                  >
                    {copyText(actionBusy === 'create-proposal' ? 'Đang đăng…' : 'Đăng đề xuất & Ghi phiếu ủng hộ đầu tiên')}
                  </button>
                </div>
              </form>
            )}
          </div>

          <State state={{ loading: propState.loading, error: propState.error, refresh: refreshAll }} />

          {!propState.loading && !propState.error && (
            propState.items.length === 0 ? (
              <p className="surface portal-empty">
                {copyText('Chưa có đề xuất tiện ích nào trong phạm vi này. Hãy là hộ cư dân đầu tiên gửi đề xuất!')}
              </p>
            ) : (
              <div className="portal-records" data-testid="resident-proposals-list">
                {propState.items.map(prop => {
                  const pct = Math.min(
                    100,
                    Math.round(((prop.supported_units_count || 0) / Math.max(1, prop.survey_threshold_units || 20)) * 100),
                  );
                  const votingOpen = ['OPEN', 'UNDER_STUDY', 'LEASING_OPEN'].includes(prop.status);
                  return (
                    <article key={prop.id} className="surface portal-record">
                      <TranslatedRecord
                        client={client}
                        resourceType="AMENITY_PROPOSAL"
                        resourceId={prop.id}
                        version={prop.version || 1}
                        unitId={activeUnit?.id}
                        original={{
                          title: prop.title,
                          description: prop.description,
                          staff_response_note: prop.staff_response_note || '',
                        }}
                      >
                        {({ values, controls }) => (
                          <>
                            <div className="portal-record-head">
                              <div>
                                <small>
                                  {prop.code} · {codeLabel(prop.category)} ·{' '}
                                  {prop.target_building_code ? phrase('Tòa {0}', prop.target_building_code) : copyText('Toàn khu đô thị')}
                                </small>
                                <h3>{values.title}</h3>
                              </div>
                              <Badge status={prop.status} />
                            </div>

                            {controls}

                            <p>{values.description}</p>
                            {prop.preferred_hours_note && (
                              <small>{phrase('Khung giờ mong muốn: {0}', prop.preferred_hours_note)}</small>
                            )}

                            <div style={{ marginTop: 12 }}>
                              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, fontWeight: 700, fontSize: 13.5 }}>
                                <span>{prop.progress_label}</span>
                                <span>{pct}%</span>
                              </div>
                              <div
                                role="progressbar"
                                aria-valuenow={prop.supported_units_count}
                                aria-valuemin={0}
                                aria-valuemax={prop.survey_threshold_units || 20}
                                style={{
                                  height: 9,
                                  borderRadius: 999,
                                  background: 'var(--surface-subtle)',
                                  border: '1px solid var(--line)',
                                  overflow: 'hidden',
                                  marginTop: 6,
                                }}
                              >
                                <div
                                  style={{
                                    width: `${pct}%`,
                                    height: '100%',
                                    background: prop.threshold_reached ? 'var(--action-primary, #0f766e)' : 'var(--primary-vivid, #14b8a6)',
                                  }}
                                />
                              </div>
                            </div>

                            {values.staff_response_note && (
                              <div className="portal-detail">
                                <strong>{copyText('Phản hồi chính thức từ Phòng Kinh doanh:')}</strong>
                                <p>{values.staff_response_note}</p>
                                {prop.fulfilled_business_brand_name && (
                                  <small>
                                    <CheckCircle2 size={14} aria-hidden="true" />{' '}
                                    {phrase('Cơ sở đã khai trương phục vụ: {0}', prop.fulfilled_business_brand_name)}
                                  </small>
                                )}
                              </div>
                            )}

                            {votingOpen && activeUnit && (
                              <div className="portal-actions" style={{ scrollMarginBottom: 96 }}>
                                <button
                                  type="button"
                                  className={prop.viewer_unit_supported ? 'button-secondary' : 'resident-primary'}
                                  disabled={actionBusy === `vote-${prop.id}`}
                                  onClick={() => handleToggleVote(prop)}
                                >
                                  {prop.viewer_unit_supported ? (
                                    <><Undo2 size={15} aria-hidden="true" /> {phrase('Rút ủng hộ của căn {0}', activeUnit.unit_number)}</>
                                  ) : (
                                    <><ThumbsUp size={15} aria-hidden="true" /> {phrase('Ủng hộ cho căn {0}', activeUnit.unit_number)}</>
                                  )}
                                </button>
                              </div>
                            )}
                          </>
                        )}
                      </TranslatedRecord>
                    </article>
                  );
                })}
              </div>
            )
          )}
        </>
      )}
    </Page>
  );
}
