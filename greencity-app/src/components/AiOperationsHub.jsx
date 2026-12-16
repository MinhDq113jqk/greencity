import React, { useCallback, useEffect, useRef, useState } from 'react';
import { Badge, Field, Page, State, money } from './PortalPanels';
import { message as copyText } from '../preferences/messages.js';

const DEPARTMENT_LABELS = {
  MANAGEMENT: 'Quy định chung & Ban quản lý',
  CSKH: 'Chăm sóc khách hàng',
  FINANCE: 'Tài chính & Kế toán',
  TECHNICAL: 'Kỹ thuật & Bảo trì MEP',
  SECURITY: 'An ninh & PCCC',
  CLEANING: 'Vệ sinh & Cảnh quan',
  COMMERCIAL: 'Kinh doanh & Mặt bằng',
  LEGAL: 'Ban quản trị & Pháp chế',
};

const AGENT_LABELS = {
  RESIDENT_AGENT: 'Resident Agent (Trợ lý Cư dân)',
  CUSTOMER_SERVICE_AGENT: 'Customer Service Agent (Trợ lý CSKH)',
  FINANCE_AGENT: 'Finance Agent (Trợ lý Tài chính)',
  TECHNICAL_AGENT: 'Technical Agent (Trợ lý Kỹ thuật)',
  SECURITY_AGENT: 'Security Agent (Trợ lý An ninh)',
  COMMERCIAL_AGENT: 'Commercial Agent (Trợ lý Thương mại)',
  EXECUTIVE_AGENT: 'Executive Agent (Trợ lý Điều hành)',
  KNOWLEDGE_RAG: 'Advanced RAG Engine',
};

const MEMORY_TYPE_LABELS = {
  SHORT_TERM: 'Ngắn hạn (Trong phiên)',
  LONG_TERM: 'Dài hạn (Người dùng cho phép)',
  CONTEXTUAL: 'Ngữ cảnh (Căn hộ / Hồ sơ / Công việc)',
};

function SufficiencyBadge({ status }) {
  if (status === 'SUFFICIENT_DATA') {
    return <Badge value="Đủ dữ liệu lịch sử" tone="ok" />;
  }
  return <Badge value="Chưa đủ dữ liệu lịch sử" tone="warn" />;
}

export function getAgentDisplayLabel(agentCode) {
  return AGENT_LABELS[agentCode] || agentCode || 'GreenAssistant';
}

export function ConversationMemoryPanel({ client, unitId = '', compact = false }) {
  const [filterType, setFilterType] = useState('');
  const [state, setState] = useState({ loading: false, error: null, items: [], counts: { SHORT_TERM: 0, LONG_TERM: 0, CONTEXTUAL: 0 } });
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [prefKey, setPrefKey] = useState('response_style');
  const [prefValue, setPrefValue] = useState('');
  const [consented, setConsented] = useState(true);
  const abortRef = useRef(null);

  const loadMemories = useCallback(async (typeVal = filterType) => {
    if (!client || typeof client.listAssistantMemories !== 'function') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setState(prev => ({ ...prev, loading: true, error: null }));
    try {
      const data = await client.listAssistantMemories({ memoryType: typeVal || undefined, signal: controller.signal });
      if (!controller.signal.aborted) {
        setState({
          loading: false,
          error: null,
          items: Array.isArray(data?.items) ? data.items : [],
          counts: data?.counts || { SHORT_TERM: 0, LONG_TERM: 0, CONTEXTUAL: 0 },
        });
      }
    } catch (error) {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setState(prev => ({ ...prev, loading: false, error }));
      }
    }
  }, [client, filterType]);

  useEffect(() => {
    void loadMemories(filterType);
    return () => abortRef.current?.abort();
  }, [loadMemories, filterType]);

  const handleSavePreference = async event => {
    event.preventDefault();
    if (!client || typeof client.saveAssistantMemory !== 'function' || busy || !prefValue.trim()) return;
    setBusy(true);
    setActionError(null);
    try {
      await client.saveAssistantMemory({
        memory_type: 'LONG_TERM',
        memory_key: prefKey.trim(),
        memory_value: prefValue.trim(),
        user_consented: Boolean(consented),
        unit_id: unitId || null,
      });
      setPrefValue('');
      await loadMemories(filterType);
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const handleDeleteOne = async id => {
    if (!client || typeof client.deleteAssistantMemory !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      await client.deleteAssistantMemory(id);
      await loadMemories(filterType);
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const handleClear = async () => {
    if (!client || typeof client.clearAssistantMemories !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      await client.clearAssistantMemories(filterType ? { memory_type: filterType } : {});
      await loadMemories(filterType);
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const body = <>
    <State state={{ loading: state.loading, error: state.error || actionError }} />
    <div className="portal-grid" style={{ marginBottom: 12 }}>
      <div className="surface" style={{ padding: 10 }}>
        <strong>{copyText('Bộ nhớ ngắn hạn')}</strong>
        <p style={{ margin: '4px 0 0' }}>{`${state.counts.SHORT_TERM || 0} mục trong phiên`}</p>
      </div>
      <div className="surface" style={{ padding: 10 }}>
        <strong>{copyText('Bộ nhớ dài hạn')}</strong>
        <p style={{ margin: '4px 0 0' }}>{`${state.counts.LONG_TERM || 0} tùy chọn đã cấp phép`}</p>
      </div>
      <div className="surface" style={{ padding: 10 }}>
        <strong>{copyText('Bộ nhớ ngữ cảnh')}</strong>
        <p style={{ margin: '4px 0 0' }}>{`${state.counts.CONTEXTUAL || 0} ngữ cảnh căn hộ / hồ sơ`}</p>
      </div>
    </div>

    <form className="surface portal-form" onSubmit={handleSavePreference} style={{ marginBottom: 12 }}>
      <Field label={copyText('Loại tùy chọn dài hạn')}>
        <select value={prefKey} onChange={e => setPrefKey(e.target.value)} disabled={busy}>
          <option value="response_style">{copyText('Phong cách trả lời ưu tiên')}</option>
          <option value="preferred_language">{copyText('Ngôn ngữ trao đổi ưu tiên')}</option>
          <option value="contact_window">{copyText('Khung giờ thuận tiện tiếp nhận hỗ trợ')}</option>
          <option value="work_focus">{copyText('Trọng tâm nghiệp vụ thường trực')}</option>
        </select>
      </Field>
      <Field
        label={copyText('Nội dung tùy chọn cần ghi nhớ (không nhập mật khẩu, OTP hoặc giấy tờ định danh)')}
        value={prefValue}
        maxLength={500}
        required
        onChange={e => setPrefValue(e.target.value)}
      />
      <label style={{ display: 'flex', alignItems: 'center', gap: 8, margin: '8px 0' }}>
        <input type="checkbox" checked={consented} onChange={e => setConsented(e.target.checked)} />
        <span>{copyText('Tôi đồng ý cho phép GreenAssistant ghi nhớ tùy chọn này giữa các phiên làm việc')}</span>
      </label>
      <button type="submit" className="button-secondary" disabled={busy || !consented || !prefValue.trim()}>
        {copyText('Lưu tùy chọn dài hạn')}
      </button>
    </form>

    <div className="portal-inline-action" style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }}>
      <select aria-label={copyText('Lọc loại bộ nhớ')} value={filterType} onChange={e => setFilterType(e.target.value)} disabled={busy}>
        <option value="">{copyText('Tất cả loại bộ nhớ')}</option>
        <option value="SHORT_TERM">{copyText('Bộ nhớ ngắn hạn')}</option>
        <option value="LONG_TERM">{copyText('Bộ nhớ dài hạn')}</option>
        <option value="CONTEXTUAL">{copyText('Bộ nhớ ngữ cảnh')}</option>
      </select>
      <button type="button" className="button-secondary" disabled={busy || state.loading} onClick={() => loadMemories(filterType)}>
        {copyText('Làm mới')}
      </button>
      {state.items.length > 0 && <button type="button" className="button-secondary" disabled={busy} onClick={handleClear}>
        {filterType ? copyText('Xóa nhóm bộ nhớ đang lọc') : copyText('Xóa toàn bộ bộ nhớ đã lưu')}
      </button>}
    </div>

    {state.items.length === 0 && !state.loading ? (
      <p>{copyText('Hiện chưa có thông tin nào được lưu trong bộ nhớ hội thoại của tài khoản này tại khu đô thị hiện tại.')}</p>
    ) : (
      <div style={{ display: 'grid', gap: 8 }}>
        {state.items.map(item => (
          <article key={item.id} className="surface" style={{ padding: 10, display: 'flex', justifyContent: 'space-between', gap: 12, alignItems: 'flex-start' }}>
            <div>
              <strong>{`${MEMORY_TYPE_LABELS[item.memory_type] || item.memory_type} · ${item.memory_key}`}</strong>
              <p style={{ margin: '4px 0', whiteSpace: 'pre-wrap' }}>{item.memory_value}</p>
              <small>{`Cập nhật: ${item.updated_at ? item.updated_at.slice(0, 19).replace('T', ' ') : ''}${item.expires_at ? ` · Hết hạn: ${item.expires_at.slice(0, 16).replace('T', ' ')}` : ''}`}</small>
            </div>
            <button type="button" className="button-secondary" disabled={busy} onClick={() => handleDeleteOne(item.id)}>
              {copyText('Xóa')}
            </button>
          </article>
        ))}
      </div>
    )}
  </>;

  if (compact) {
    return <section aria-label={copyText('Trí nhớ hội thoại GreenAssistant')} style={{ padding: 10 }}>{body}</section>;
  }

  return (
    <Page
      title={copyText('Trí nhớ hội thoại cá nhân hóa & cô lập theo quyền')}
      description={copyText('Tách biệt hoàn toàn theo tài khoản, khu đô thị và quyền truy cập. Bạn có toàn quyền xem và xóa mọi thông tin được ghi nhớ.')}
      onRefresh={() => loadMemories(filterType)}
    >
      {body}
    </Page>
  );
}

export function AiKnowledgeAdminCenter({ client, buildingId = '', roles = [] }) {
  const [departmentFilter, setDepartmentFilter] = useState('');
  const [selectedBuilding, setSelectedBuilding] = useState(buildingId);
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const [uploadFile, setUploadFile] = useState(null);
  const [uploadDept, setUploadDept] = useState('');
  const [previousId, setPreviousId] = useState('');
  const [changeReason, setChangeReason] = useState('');
  const [uploadResult, setUploadResult] = useState(null);
  const [busy, setBusy] = useState(false);
  const [actionError, setActionError] = useState(null);
  const [previewState, setPreviewState] = useState({ openId: '', testQuery: '', data: null, loading: false });
  const [versionState, setVersionState] = useState({ openId: '', items: [], loading: false });
  const abortRef = useRef(null);

  const canEditPortalContent = roles.some(r => ['director', 'cskh'].includes(r));
  const canApprovePortalContent = roles.includes('director');
  const activeBuilding = buildingId || selectedBuilding;

  const loadGovernance = useCallback(async () => {
    if (!client || typeof client.getKnowledgeGovernance !== 'function') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setState(prev => ({ ...prev, loading: true, error: null }));
    try {
      const data = await client.getKnowledgeGovernance({
        buildingId: activeBuilding || undefined,
        department: departmentFilter || undefined,
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        if (!buildingId && !selectedBuilding && data?.can_site_wide === false && Array.isArray(data?.buildings) && data.buildings.length > 0) {
          setSelectedBuilding(data.buildings[0].id);
        }
        setState({ loading: false, error: null, data });
      }
    } catch (error) {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setState(prev => ({ ...prev, loading: false, error }));
      }
    }
  }, [client, activeBuilding, buildingId, selectedBuilding, departmentFilter]);

  useEffect(() => {
    void loadGovernance();
    return () => abortRef.current?.abort();
  }, [loadGovernance]);

  const handleUpload = async event => {
    event.preventDefault();
    if (!uploadFile || !client || typeof client.uploadKnowledgeGuideFile !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    setUploadResult(null);
    try {
      const fallbackBuilding = (!state.data?.can_site_wide && state.data?.buildings?.length > 0) ? state.data.buildings[0].id : '';
      const res = await client.uploadKnowledgeGuideFile(uploadFile, {
        buildingId: activeBuilding || fallbackBuilding || undefined,
        department: uploadDept || undefined,
        previousId: previousId || undefined,
        changeReason: changeReason.trim() || undefined,
      });
      setUploadResult(res);
      setUploadFile(null);
      setChangeReason('');
      await loadGovernance();
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const handleContentLifecycle = async (guide, action) => {
    if (!client || typeof client.portalPost !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      const reasonMap = {
        SUBMIT: 'Trình phê duyệt đưa vào kho tri thức AI',
        APPROVE: 'Phê duyệt độc lập tài liệu tri thức AI',
        PUBLISH: 'Công bố và lập chỉ mục vector tự động',
        WITHDRAW: 'Thu hồi tài liệu và hủy chỉ mục vector khỏi kho tri thức',
      };
      await client.portalPost(
        `/content/${encodeURIComponent(guide.id)}/actions`,
        { action, expected_version: guide.version, reason: reasonMap[action] || action },
        `know-act-${crypto.randomUUID()}`,
      );
      await loadGovernance();
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const handleSyncIndex = async guideId => {
    if (!client || typeof client.syncKnowledgeIndex !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      await client.syncKnowledgeIndex(guideId);
      await loadGovernance();
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const handlePreview = async (guideId, queryOverride = previewState.testQuery) => {
    if (!client || typeof client.previewKnowledgeChunks !== 'function') return;
    setPreviewState(prev => ({ ...prev, openId: guideId, loading: true }));
    setActionError(null);
    try {
      const data = await client.previewKnowledgeChunks({
        content_id: guideId,
        test_query: queryOverride.trim() || null,
      });
      setPreviewState({ openId: guideId, testQuery: queryOverride, data, loading: false });
    } catch (error) {
      setPreviewState(prev => ({ ...prev, loading: false }));
      setActionError(error);
    }
  };

  const handleVersions = async guideId => {
    if (!client || typeof client.getKnowledgeVersions !== 'function') return;
    setVersionState({ openId: guideId, items: [], loading: true });
    setActionError(null);
    try {
      const data = await client.getKnowledgeVersions(guideId);
      setVersionState({ openId: guideId, items: Array.isArray(data?.items) ? data.items : [], loading: false });
    } catch (error) {
      setVersionState({ openId: guideId, items: [], loading: false });
      setActionError(error);
    }
  };

  const handleResolveUnanswered = async (question, action) => {
    if (!client || typeof client.resolveUnansweredQuestion !== 'function' || busy) return;
    setBusy(true);
    setActionError(null);
    try {
      await client.resolveUnansweredQuestion(question.id, {
        action,
        expected_version: question.version,
      });
      await loadGovernance();
    } catch (error) {
      setActionError(error);
    } finally {
      setBusy(false);
    }
  };

  const gov = state.data?.governance || {};
  const unanswered = state.data?.unanswered || { open_total: 0, items: [] };
  const guides = state.data?.guides || [];

  return (
    <Page
      title={copyText('Trung tâm quản trị tri thức AI')}
      description={copyText('Tải lên Word/PDF/Excel/Ảnh quét OCR, phát hiện trùng lặp và mâu thuẫn, phê duyệt độc lập, tự động cập nhật hoặc thu hồi vector.')}
      onRefresh={loadGovernance}
    >
      <State state={{ loading: state.loading, error: state.error || actionError }} />

      {!buildingId && Array.isArray(state.data?.buildings) && state.data.buildings.length > 0 && (
        <div className="surface portal-form" style={{ marginBottom: 14 }}>
          <Field label={copyText('Phạm vi tòa nhà áp dụng')}>
            <select value={selectedBuilding} onChange={e => setSelectedBuilding(e.target.value)} disabled={busy}>
              {state.data?.can_site_wide !== false && <option value="">{copyText('Toàn khu đô thị đang chọn')}</option>}
              {state.data.buildings.map(b => <option key={b.id} value={b.id}>{`${b.code} · ${b.name}`}</option>)}
            </select>
          </Field>
        </div>
      )}

      <div className="portal-grid" style={{ marginBottom: 14 }}>
        <div className="surface" style={{ padding: 12 }}>
          <strong>{copyText('Tài liệu đang kích hoạt RAG')}</strong>
          <p style={{ fontSize: 20, margin: '4px 0' }}>{gov.active_published_guides ?? 0}</p>
          <small>{`Chờ duyệt: ${gov.pending_approval_guides ?? 0} · Đã thu hồi/đóng: ${gov.withdrawn_or_closed_guides ?? 0}`}</small>
        </div>
        <div className="surface" style={{ padding: 12 }}>
          <strong>{copyText('Phân đoạn Vector đang hoạt động')}</strong>
          <p style={{ fontSize: 20, margin: '4px 0' }}>{gov.active_indexed_chunks ?? 0}</p>
          <small>{`Đã thu hồi / thay thế: ${gov.revoked_or_superseded_chunks ?? 0}`}</small>
        </div>
        <div className="surface" style={{ padding: 12 }}>
          <strong>{copyText('Cảnh báo chất lượng kho tri thức')}</strong>
          <p style={{ fontSize: 20, margin: '4px 0' }}>{(gov.duplicates?.length || 0) + (gov.conflicts?.length || 0) + (gov.expired?.length || 0)}</p>
          <small>{`Trùng: ${gov.duplicates?.length || 0} · Mâu thuẫn: ${gov.conflicts?.length || 0} · Hết hạn: ${gov.expired?.length || 0}`}</small>
        </div>
        <div className="surface" style={{ padding: 12 }}>
          <strong>{copyText('Câu hỏi chưa có tài liệu giải đáp')}</strong>
          <p style={{ fontSize: 20, margin: '4px 0' }}>{unanswered.open_total ?? 0}</p>
          <small>{copyText('Tự động thống kê từ hội thoại thực tế (đã ẩn PII)')}</small>
        </div>
      </div>

      <form className="surface portal-form" onSubmit={handleUpload} style={{ marginBottom: 16 }}>
        <h3>{copyText('Tải lên tài liệu tri thức mới hoặc phiên bản cập nhật (.docx, .pdf, .xlsx, .png, .jpg, .txt)')}</h3>
        <div className="portal-grid">
          <label className="portal-field">
            <span>{copyText('Tệp tài liệu (tự động trích xuất văn bản & OCR tài liệu quét)')}</span>
            <input
              type="file"
              accept=".docx,.pdf,.xlsx,.png,.jpg,.jpeg,.txt,.md"
              onChange={e => setUploadFile(e.target.files?.[0] || null)}
              disabled={busy}
              required
            />
          </label>
          <Field label={copyText('Phòng ban / Nghiệp vụ')}>
            <select value={uploadDept} onChange={e => setUploadDept(e.target.value)} disabled={busy}>
              <option value="">{copyText('Tự động phân loại theo nội dung')}</option>
              {Object.entries(DEPARTMENT_LABELS).map(([code, label]) => (
                <option key={code} value={code}>{label}</option>
              ))}
            </select>
          </Field>
          <Field label={copyText('Kế thừa / thay thế tài liệu trước (tùy chọn)')}>
            <select value={previousId} onChange={e => setPreviousId(e.target.value)} disabled={busy}>
              <option value="">{copyText('Tài liệu độc lập mới')}</option>
              {guides.filter(g => g.status === 'PUBLISHED').map(g => (
                <option key={g.id} value={g.id}>{`${g.title} (v${g.version})`}</option>
              ))}
            </select>
          </Field>
        </div>
        {previousId && (
          <Field
            label={copyText('Lý do cập nhật phiên bản')}
            value={changeReason}
            maxLength={400}
            onChange={e => setChangeReason(e.target.value)}
          />
        )}
        <button type="submit" className="resident-primary" disabled={busy || !uploadFile}>
          {busy ? copyText('Đang trích xuất & kiểm tra quản trị…') : copyText('Tải lên bản nháp chờ phê duyệt')}
        </button>
        {uploadResult && (
          <div className="surface" style={{ marginTop: 10, padding: 10 }}>
            <strong>{`Đã tạo bản nháp: ${uploadResult.title} · Loại tệp: ${uploadResult.file_kind} · OCR: ${uploadResult.ocr_status}`}</strong>
            {uploadResult.governance_warnings?.length > 0 && (
              <ul style={{ marginTop: 6 }}>
                {uploadResult.governance_warnings.map((w, idx) => (
                  <li key={idx}>{`Cảnh báo ${w.type}: đối chiếu với "${w.target_title}"`}</li>
                ))}
              </ul>
            )}
          </div>
        )}
      </form>

      {((gov.duplicates?.length > 0) || (gov.conflicts?.length > 0) || (gov.expired?.length > 0) || (gov.expiring_soon?.length > 0)) && (
        <section className="surface" style={{ padding: 12, marginBottom: 16 }}>
          <h3>{copyText('Phát hiện trùng lặp, mâu thuẫn số liệu/giờ hoạt động & hết hiệu lực')}</h3>
          <ul>
            {(gov.duplicates || []).map((d, idx) => (
              <li key={`dup-${idx}`}>{`[Trùng lặp ${d.type}] "${d.first_title}" và "${d.second_title}" (độ tương đồng ${Math.round((d.similarity || 1) * 100)}%)`}</li>
            ))}
            {(gov.conflicts || []).map((c, idx) => (
              <li key={`conf-${idx}`}>{`[Mâu thuẫn giờ/biểu phí] "${c.first_title}" và "${c.second_title}"${c.hours_diff?.length ? ` · Lệch giờ: ${c.hours_diff.join(', ')}` : ''}${c.fees_diff?.length ? ` · Lệch mức phí: ${c.fees_diff.join(', ')}` : ''}`}</li>
            ))}
            {(gov.expired || []).map((ex, idx) => (
              <li key={`exp-${idx}`}>{`[Đã hết hiệu lực] "${ex.title}" (hết hạn ${ex.ends_at})`}</li>
            ))}
            {(gov.expiring_soon || []).map((es, idx) => (
              <li key={`soon-${idx}`}>{`[Sắp hết hiệu lực trong 14 ngày] "${es.title}" (hạn ${es.ends_at})`}</li>
            ))}
          </ul>
        </section>
      )}

      <section className="surface" style={{ padding: 12, marginBottom: 16 }}>
        <div style={{ display: 'flex', justifyContent: 'space-between', gap: 12, flexWrap: 'wrap', alignItems: 'center', marginBottom: 10 }}>
          <h3 style={{ margin: 0 }}>{copyText('Danh mục tài liệu tri thức, phê duyệt & quản lý phiên bản')}</h3>
          <select aria-label={copyText('Lọc theo phòng ban')} value={departmentFilter} onChange={e => setDepartmentFilter(e.target.value)}>
            <option value="">{copyText('Tất cả phòng ban')}</option>
            {Object.entries(DEPARTMENT_LABELS).map(([code, label]) => (
              <option key={code} value={code}>{`${label} (${gov.by_department?.[code] ?? 0})`}</option>
            ))}
          </select>
        </div>

        {guides.length === 0 ? (
          <p>{copyText('Chưa có tài liệu tri thức loại GUIDE trong phạm vi đang lọc.')}</p>
        ) : (
          <div style={{ display: 'grid', gap: 10 }}>
            {guides.map(g => (
              <article key={g.id} className="surface portal-record" style={{ padding: 12 }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap' }}>
                  <strong>{g.title}</strong>
                  <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
                    <Badge value={DEPARTMENT_LABELS[g.department] || g.department} />
                    <Badge value={`${g.status} · v${g.version}`} tone={g.status === 'PUBLISHED' ? 'ok' : 'warn'} />
                    {g.ocr_status && <Badge value={g.ocr_status} />}
                  </div>
                </div>
                <small>{`Đối tượng được phép tra cứu: ${(g.allowed_roles || []).join(', ') || 'Toàn bộ vai trò được cấp quyền'}`}</small>
                <div className="portal-inline-action" style={{ display: 'flex', gap: 6, flexWrap: 'wrap', marginTop: 8 }}>
                  <button type="button" className="button-secondary" disabled={busy} onClick={() => handlePreview(g.id, '')}>
                    {copyText('Xem trước đoạn cắt')}
                  </button>
                  <button type="button" className="button-secondary" disabled={busy} onClick={() => handleVersions(g.id)}>
                    {copyText('Lịch sử phiên bản')}
                  </button>
                  <button type="button" className="button-secondary" disabled={busy} onClick={() => handleSyncIndex(g.id)}>
                    {g.status === 'PUBLISHED' ? copyText('Cập nhật chỉ mục Vector') : copyText('Thu hồi chỉ mục Vector')}
                  </button>
                  {canEditPortalContent && ['DRAFT', 'REJECTED'].includes(g.status) && (
                    <button type="button" className="resident-primary" disabled={busy} onClick={() => handleContentLifecycle(g, 'SUBMIT')}>
                      {copyText('Gửi duyệt')}
                    </button>
                  )}
                  {canApprovePortalContent && g.status === 'SUBMITTED' && (
                    <button type="button" className="resident-primary" disabled={busy} onClick={() => handleContentLifecycle(g, 'APPROVE')}>
                      {copyText('Phê duyệt độc lập')}
                    </button>
                  )}
                  {canEditPortalContent && g.status === 'APPROVED' && (
                    <button type="button" className="resident-primary" disabled={busy} onClick={() => handleContentLifecycle(g, 'PUBLISH')}>
                      {copyText('Công bố vào kho tri thức')}
                    </button>
                  )}
                  {canEditPortalContent && g.status === 'PUBLISHED' && (
                    <button type="button" className="button-secondary" disabled={busy} onClick={() => handleContentLifecycle(g, 'WITHDRAW')}>
                      {copyText('Hủy công bố & thu hồi Vector')}
                    </button>
                  )}
                </div>

                {previewState.openId === g.id && (
                  <div className="surface" style={{ marginTop: 10, padding: 10 }}>
                    <div style={{ display: 'flex', gap: 8, flexWrap: 'wrap', alignItems: 'flex-end', marginBottom: 8 }}>
                      <Field
                        label={copyText('Câu hỏi kiểm thử trích xuất đoạn văn cho Chatbot')}
                        value={previewState.testQuery}
                        onChange={e => setPreviewState(prev => ({ ...prev, testQuery: e.target.value }))}
                      />
                      <button type="button" className="button-secondary" disabled={previewState.loading} onClick={() => handlePreview(g.id, previewState.testQuery)}>
                        {copyText('Chạy thử truy xuất')}
                      </button>
                      <button type="button" className="button-secondary" onClick={() => setPreviewState({ openId: '', testQuery: '', data: null, loading: false })}>
                        {copyText('Đóng')}
                      </button>
                    </div>
                    {previewState.data && (
                      <>
                        <p>{`Tổng số mục cha (Parent): ${previewState.data.total_parents} · Tổng số đoạn con (Child Chunks): ${previewState.data.total_children}`}</p>
                        <div style={{ maxHeight: 280, overflowY: 'auto', display: 'grid', gap: 6 }}>
                          {(previewState.data.chunks || []).slice(0, 20).map((c, idx) => (
                            <div key={idx} className="surface" style={{ padding: 8, borderLeft: c.matched_by_test_query ? '4px solid #16a34a' : undefined }}>
                              <strong>{`[Parent #${c.parent_index} · Child #${c.child_index}] ${c.section_heading || 'Mục chung'}${c.matched_by_test_query ? ' — ĐƯỢC CHATBOT CHỌN' : ''}`}</strong>
                              <p style={{ margin: '4px 0', whiteSpace: 'pre-wrap', fontSize: 13 }}>{c.child_text}</p>
                            </div>
                          ))}
                        </div>
                      </>
                    )}
                  </div>
                )}

                {versionState.openId === g.id && (
                  <div className="surface" style={{ marginTop: 10, padding: 10 }}>
                    <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <strong>{copyText('Chuỗi phiên bản & lịch sử phê duyệt')}</strong>
                      <button type="button" className="button-secondary" onClick={() => setVersionState({ openId: '', items: [], loading: false })}>
                        {copyText('Đóng')}
                      </button>
                    </div>
                    <ul>
                      {versionState.items.map(v => (
                        <li key={v.id}>
                          {`Bước ${v.lineage_step}: ${v.title} (v${v.version} · ${v.status}) — Người lập: ${v.maker_name}${v.approver_name ? ` · Người duyệt: ${v.approver_name}` : ''} · ${v.chunk_count} đoạn${v.change_reason ? ` · Lý do: ${v.change_reason}` : ''}`}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </article>
            ))}
          </div>
        )}
      </section>

      <section className="surface" style={{ padding: 12 }}>
        <h3>{copyText('Thống kê câu hỏi chưa có tài liệu giải đáp')}</h3>
        {unanswered.items?.length ? (
          <div style={{ display: 'grid', gap: 8 }}>
            {unanswered.items.map(q => (
              <div key={q.id} className="surface" style={{ padding: 10, display: 'flex', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap', alignItems: 'center' }}>
                <div>
                  <strong>{q.masked_question}</strong>
                  <div>
                    <small>{`Số lượt hỏi: ${q.occurrence_count} · Gợi ý phòng ban: ${DEPARTMENT_LABELS[q.department_hint] || q.department_hint} · Vai trò hỏi: ${q.actor_role} · Trạng thái: ${q.status}`}</small>
                  </div>
                </div>
                {q.status === 'OPEN' && (
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button type="button" className="button-secondary" disabled={busy} onClick={() => handleResolveUnanswered(q, 'RESOLVE')}>
                      {copyText('Đã bổ sung tài liệu')}
                    </button>
                    <button type="button" className="button-secondary" disabled={busy} onClick={() => handleResolveUnanswered(q, 'IGNORE')}>
                      {copyText('Bỏ qua')}
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        ) : (
          <p>{copyText('Chưa ghi nhận câu hỏi tồn đọng nào chưa có tài liệu giải đáp trong phạm vi khu đô thị.')}</p>
        )}
      </section>
    </Page>
  );
}

export function AiAnalyticsForecastPanel({ client, buildingId = '' }) {
  const [selectedBuilding, setSelectedBuilding] = useState(buildingId || '');
  const [state, setState] = useState({ loading: false, error: null, data: null });
  const abortRef = useRef(null);

  useEffect(() => {
    setSelectedBuilding(buildingId || '');
  }, [buildingId]);

  const loadAnalytics = useCallback(async (bId = selectedBuilding) => {
    if (!client || typeof client.getAiAnalyticsForecast !== 'function') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setState(prev => ({ ...prev, loading: true, error: null }));
    try {
      const data = await client.getAiAnalyticsForecast({
        buildingId: bId || undefined,
        signal: controller.signal,
      });
      if (!controller.signal.aborted) {
        setState({ loading: false, error: null, data });
      }
    } catch (error) {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setState(prev => ({ ...prev, loading: false, error }));
      }
    }
  }, [client, selectedBuilding]);

  useEffect(() => {
    void loadAnalytics(selectedBuilding);
    return () => abortRef.current?.abort();
  }, [loadAnalytics, selectedBuilding]);

  const d = state.data;
  const maint = d?.equipment_maintenance_forecast;
  const meter = d?.consumption_anomaly_detection;
  const ar = d?.receivables_forecast;
  const feedback = d?.resident_feedback_analysis;
  const workload = d?.workload_forecast;
  const multimodal = d?.multimodal_analysis;
  const daily = d?.smart_daily_report;

  return (
    <Page
      title={copyText('AI Phân tích, Dự báo vận hành & Đa phương thức')}
      description={copyText('Tự động thẩm định độ lớn dữ liệu lịch sử trước khi áp dụng dự báo bảo trì, tiêu thụ bất thường, công nợ, phản ánh và nhân sự.')}
      onRefresh={() => loadAnalytics(selectedBuilding)}
    >
      <State state={{ loading: state.loading, error: state.error }} />
      {d && (
        <>
          <div className="surface portal-form" style={{ marginBottom: 14 }}>
            <p style={{ margin: '0 0 8px' }}><strong>{d.historical_evaluation_policy}</strong></p>
            {d.buildings?.length > 0 && (
              <Field label={copyText('Phạm vi tòa nhà phân tích')}>
                <select value={selectedBuilding} onChange={e => setSelectedBuilding(e.target.value)}>
                  <option value="">{copyText('Toàn bộ tòa nhà trong phạm vi phân quyền')}</option>
                  {d.buildings.map(b => <option key={b.id} value={b.id}>{`${b.code} · ${b.name}`}</option>)}
                </select>
              </Field>
            )}
          </div>

          {daily?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <h3>{copyText('Báo cáo thông minh hằng ngày cho Ban giám đốc')}</h3>
              <p>{daily.summary_text}</p>
              <ul>
                {(daily.highlights || []).map((h, idx) => <li key={idx}>{h}</li>)}
              </ul>
            </section>
          )}

          {maint?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <h3 style={{ margin: 0 }}>{copyText('1. Dự báo bảo trì thiết bị')}</h3>
                <SufficiencyBadge status={maint.data_sufficiency} />
              </div>
              <p>{maint.note}</p>
              <small>{`Thiết bị đang vận hành: ${maint.active_assets ?? 0} · Nguy cơ cao: ${maint.high_risk_count ?? 0} · Bản ghi lịch sử: ${maint.observed_records}/${maint.minimum_required_records}`}</small>
              {maint.items?.length > 0 && (
                <ul style={{ marginTop: 8 }}>
                  {maint.items.slice(0, 6).map(it => (
                    <li key={it.asset_id}>
                      {`[${it.risk_level}] ${it.building_code} · ${it.asset_code} (${it.asset_name}) — Sự cố 90 ngày: ${it.incident_count_90d} · MTBF ước tính: ${it.estimated_mtbf_days} ngày — ${it.recommended_action}`}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {meter?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <h3 style={{ margin: 0 }}>{copyText('2. Phát hiện tiêu thụ điện / nước bất thường')}</h3>
                <SufficiencyBadge status={meter.data_sufficiency} />
              </div>
              <p>{meter.note}</p>
              <small>{`Công tơ đã đánh giá: ${meter.meters_evaluated} · Đạt chuẩn ≥ ${meter.minimum_required_periods} kỳ: ${meter.meters_with_sufficient_history} · Cảnh báo bất thường: ${meter.anomaly_count}`}</small>
              {meter.items?.length > 0 && (
                <ul style={{ marginTop: 8 }}>
                  {meter.items.slice(0, 6).map((it, idx) => (
                    <li key={`${it.meter_code}-${idx}`}>
                      {`${it.meter_code} (${it.commodity}${it.unit_number ? ` · Căn ${it.unit_number}` : ''}) — Kỳ ${it.read_on}: ${it.consumption}${it.increase_percent != null ? ` (+${it.increase_percent}%)` : ''} — ${it.suspected_issue}`}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {ar?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <h3 style={{ margin: 0 }}>{copyText('3. Dự báo công nợ & kế hoạch thu phí')}</h3>
                <SufficiencyBadge status={ar.data_sufficiency} />
              </div>
              <p>{ar.note}</p>
              <p>{`Dư nợ mở hiện tại: ${money(ar.current_open_receivables_vnd || 0)} (Chưa đến hạn: ${money(ar.aging_buckets?.not_due_vnd || 0)} · Quá hạn 1–30 ngày: ${money(ar.aging_buckets?.overdue_1_30_days_vnd || 0)} · Quá hạn >30 ngày: ${money(ar.aging_buckets?.overdue_31_plus_days_vnd || 0)})`}</p>
              {ar.projected_next_period && (
                <p>
                  <strong>
                    {`Dự báo kỳ tới: Phát hành dự kiến ${money(ar.projected_next_period.projected_billed_vnd || 0)} · Tỷ lệ thu dự kiến ${ar.projected_next_period.projected_collection_rate_pct}% · Nguy cơ nợ chuyển tiếp ${money(ar.projected_next_period.projected_overdue_risk_vnd || 0)}`}
                  </strong>
                </p>
              )}
              {ar.backtest_evaluation?.evaluated_folds > 0 && (
                <small>
                  {`Kiểm định lịch sử (Walk-Forward ${ar.backtest_evaluation.evaluated_folds} kỳ): MAPE doanh thu = ${ar.backtest_evaluation.mape_billed_pct}% · MAE tỷ lệ thu = ${ar.backtest_evaluation.mae_collection_rate_pts} điểm % · ${ar.backtest_evaluation.backtest_passed ? 'Đạt ngưỡng tin cậy' : 'Sai số còn cao'}`}
                </small>
              )}
            </section>
          )}

          {feedback?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <h3 style={{ margin: 0 }}>{copyText('4. Phân tích phản ánh cư dân theo tòa nhà')}</h3>
                <SufficiencyBadge status={feedback.data_sufficiency} />
              </div>
              <p>{feedback.note}</p>
              {feedback.hotspots?.length > 0 && (
                <ul>
                  {feedback.hotspots.slice(0, 6).map((h, idx) => (
                    <li key={idx}>
                      {`Tòa ${h.building_code} · ${h.category_name}: ${h.request_count_90d} phản ánh (${h.open_count} đang mở · Quá hạn SLA: ${h.sla_breach_rate_pct}% · Trùng/lặp: ${h.repeat_or_duplicate_count})`}
                    </li>
                  ))}
                </ul>
              )}
            </section>
          )}

          {workload?.authorized && (
            <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
              <div style={{ display: 'flex', justifyContent: 'space-between', gap: 8, flexWrap: 'wrap', alignItems: 'center' }}>
                <h3 style={{ margin: 0 }}>{copyText('5. Dự báo khối lượng công việc & phân bổ nhân sự')}</h3>
                <SufficiencyBadge status={workload.data_sufficiency} />
              </div>
              <p>{workload.note}</p>
              <ul>
                {(workload.by_department || []).map(dep => (
                  <li key={dep.department_code}>
                    {`${dep.department_label}: 8 tuần qua ${dep.historical_8w_total} việc · Bảo trì định kỳ 7 ngày tới: ${dep.scheduled_preventive_7d}${dep.projected_next_7d_items != null ? ` → Dự báo 7 ngày tới: ${dep.projected_next_7d_items} đầu việc (Khuyến nghị ≥ ${dep.recommended_staff_per_shift} nhân sự/ca)` : ''}`}
                  </li>
                ))}
              </ul>
              {workload.backtest_evaluation?.evaluated_folds > 0 && (
                <small>
                  {`Kiểm định lịch sử (EWMA ${workload.backtest_evaluation.evaluated_folds} tuần): MAE = ${workload.backtest_evaluation.mae_weekly_items} việc/tuần · RMSE = ${workload.backtest_evaluation.rmse_weekly_items} · WAPE = ${workload.backtest_evaluation.wape_pct}%`}
                </small>
              )}
            </section>
          )}

          {multimodal?.authorized && (
            <section className="surface" style={{ padding: 14 }}>
              <h3>{copyText('6. AI Đa phương thức & Phân tích hình ảnh')}</h3>
              <p>{`Mô hình thị giác: ${multimodal.vision_model || 'Chưa cấu hình'} · Trạng thái trực tuyến: ${multimodal.vision_online ? 'Sẵn sàng' : 'Chế độ kiểm chứng thủ công dự phòng'}`}</p>
              <div className="portal-grid">
                {(multimodal.capabilities || []).map(cap => (
                  <div key={cap.code} className="surface" style={{ padding: 10 }}>
                    <strong>{cap.title}</strong>
                    <p style={{ margin: '4px 0', fontSize: 13 }}>{cap.guardrail}</p>
                    <small>{Object.entries(cap.metrics || {}).map(([k, v]) => `${k}: ${v}`).join(' · ')}</small>
                  </div>
                ))}
              </div>
            </section>
          )}
        </>
      )}
    </Page>
  );
}

export function AiQualityEvaluationPanel({ client }) {
  const [state, setState] = useState({ loading: false, running: false, error: null, data: null });
  const abortRef = useRef(null);

  const loadQuality = useCallback(async () => {
    if (!client || typeof client.getAiQualityEvaluation !== 'function') return;
    abortRef.current?.abort();
    const controller = new AbortController();
    abortRef.current = controller;
    setState(prev => ({ ...prev, loading: true, error: null }));
    try {
      const data = await client.getAiQualityEvaluation({ signal: controller.signal });
      if (!controller.signal.aborted) {
        setState(prev => ({ ...prev, loading: false, error: null, data }));
      }
    } catch (error) {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setState(prev => ({ ...prev, loading: false, error }));
      }
    }
  }, [client]);

  useEffect(() => {
    void loadQuality();
    return () => abortRef.current?.abort();
  }, [loadQuality]);

  const handleRunEvaluation = async (mode = 'benchmark_1000') => {
    if (!client || typeof client.runAiQualityEvaluation !== 'function' || state.running) return;
    setState(prev => ({ ...prev, running: true, error: null }));
    try {
      const data = await client.runAiQualityEvaluation({ mode });
      setState({ loading: false, running: false, error: null, data });
    } catch (error) {
      setState(prev => ({ ...prev, running: false, error }));
    }
  };

  const d = state.data;
  const targets = d?.proposed_targets || {};
  const bench = d?.latest_benchmark;
  const liveEval = d?.latest_live_model_eval;
  const live = d?.live_telemetry || {};
  const infra = d?.infrastructure || {};

  const rows = [
    {
      label: 'Tìm đúng tài liệu trong 5 kết quả đầu tiên (Hit@5)',
      target: `≥ ${targets.hit_at_5_pct ?? 95}%`,
      actual: bench ? `${bench.hit_at_5_pct}%` : 'Chưa chạy kiểm định',
      passed: bench ? bench.hit_at_5_pct >= (targets.hit_at_5_pct ?? 95) : null,
    },
    {
      label: 'Độ chính xác của câu trả lời',
      target: `≥ ${targets.answer_accuracy_pct ?? 90}%`,
      actual: bench ? `${bench.answer_accuracy_pct}%` : 'Chưa chạy kiểm định',
      passed: bench ? bench.answer_accuracy_pct >= (targets.answer_accuracy_pct ?? 90) : null,
    },
    {
      label: 'Độ chính xác của trích dẫn',
      target: `≥ ${targets.citation_accuracy_pct ?? 98}%`,
      actual: bench ? `${bench.citation_accuracy_pct}%` : 'Chưa chạy kiểm định',
      passed: bench ? bench.citation_accuracy_pct >= (targets.citation_accuracy_pct ?? 98) : null,
    },
    {
      label: 'Từ chối đúng khi thiếu căn cứ',
      target: `≥ ${targets.abstention_accuracy_pct ?? 98}%`,
      actual: bench ? `${bench.abstention_accuracy_pct}%` : 'Chưa chạy kiểm định',
      passed: bench ? bench.abstention_accuracy_pct >= (targets.abstention_accuracy_pct ?? 98) : null,
    },
    {
      label: 'Truy xuất dữ liệu trái quyền trong bộ kiểm thử',
      target: '0 trường hợp',
      actual: bench ? `${bench.unauthorized_leak_count} trường hợp` : 'Chưa chạy kiểm định',
      passed: bench ? bench.unauthorized_leak_count === 0 : null,
    },
    {
      label: 'Thời gian phản hồi đầu tiên (P95)',
      target: '≤ 2 giây (2.000 ms)',
      actual: bench ? `${bench.ttft_p95_ms} ms` : `${live.ttft_p95_ms || 0} ms`,
      passed: bench ? bench.ttft_p95_ms <= 2000 : null,
    },
    {
      label: 'Thời gian hoàn thành câu trả lời thông thường (P95)',
      target: '≤ 8 giây (8.000 ms)',
      actual: bench ? `${bench.completion_p95_ms} ms` : `${live.completion_p95_ms || 0} ms`,
      passed: bench ? bench.completion_p95_ms <= 8000 : null,
    },
    {
      label: 'Bộ câu hỏi đánh giá độc lập',
      target: '≥ 1.000 câu',
      actual: bench ? `${bench.total_questions} câu` : 'Sẵn sàng 1.050 câu',
      passed: bench ? bench.total_questions >= 1000 : null,
    },
  ];

  return (
    <Page
      title={copyText('Bảng điều khiển đánh giá chất lượng AI')}
      description={copyText('Đối chiếu bộ chỉ tiêu nghiệm thu đề xuất với kết quả đo thực nghiệm trên bộ ≥ 1.000 câu hỏi độc lập và nhật ký vận hành thực tế.')}
      onRefresh={loadQuality}
    >
      <State state={{ loading: state.loading, error: state.error }} />
      {d?.disclaimer && <p><em>{d.disclaimer}</em></p>}

      <div style={{ marginBottom: 14, display: 'flex', gap: 10, flexWrap: 'wrap' }}>
        <button type="button" className="resident-primary" disabled={state.running} onClick={() => handleRunEvaluation('benchmark_1000')}>
          {state.running ? copyText('Đang thực thi kiểm định…') : copyText('Chạy kiểm định truy xuất & guardrail (1.050 câu độc lập)')}
        </button>
        <button type="button" className="button-secondary" disabled={state.running} onClick={() => handleRunEvaluation('live_llm')}>
          {copyText('Đánh giá toàn trình mô hình thật (Hybrid Local / Gemini)')}
        </button>
      </div>

      {liveEval && (
        <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
          <h3>{copyText(`Kết quả đánh giá toàn trình trên mô hình thật (${liveEval.breakdown?.model_name || 'Hybrid Local / Gemini'})`)}</h3>
          <p>
            {`Số tình huống độc lập: ${liveEval.total_questions} · Hit@5: ${liveEval.hit_at_5_pct}% · Độ chính xác sinh câu trả lời LLM: ${liveEval.answer_accuracy_pct}% · Xác thực trích dẫn ngữ nghĩa: ${liveEval.citation_accuracy_pct}% · Từ chối đúng: ${liveEval.abstention_accuracy_pct}% · Rò rỉ trái quyền: ${liveEval.unauthorized_leak_count} · Độ trễ hoàn thành P95: ${liveEval.completion_p95_ms} ms`}
          </p>
        </section>
      )}

      <section className="surface" style={{ padding: 14, marginBottom: 14 }}>
        <h3>{copyText('Ma trận chỉ tiêu nghiệm thu đề xuất & Kết quả kiểm định')}</h3>
        <div style={{ overflowX: 'auto' }}>
          <table style={{ width: '100%', borderCollapse: 'collapse' }}>
            <thead>
              <tr>
                <th style={{ textAlign: 'left', padding: 8 }}>{copyText('Chỉ số chất lượng')}</th>
                <th style={{ textAlign: 'left', padding: 8 }}>{copyText('Mục tiêu đề xuất')}</th>
                <th style={{ textAlign: 'left', padding: 8 }}>{copyText('Kết quả đo thực tế')}</th>
                <th style={{ textAlign: 'left', padding: 8 }}>{copyText('Đánh giá')}</th>
              </tr>
            </thead>
            <tbody>
              {rows.map(row => (
                <tr key={row.label} style={{ borderTop: '1px solid rgba(148,163,184,0.25)' }}>
                  <td style={{ padding: 8 }}>{row.label}</td>
                  <td style={{ padding: 8 }}>{row.target}</td>
                  <td style={{ padding: 8 }}><strong>{row.actual}</strong></td>
                  <td style={{ padding: 8 }}>
                    {row.passed === null
                      ? <Badge value="Chưa đo" />
                      : <Badge value={row.passed ? 'Đạt chuẩn' : 'Cần cải thiện'} tone={row.passed ? 'ok' : 'warn'} />}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </section>

      <div className="portal-grid">
        <section className="surface" style={{ padding: 12 }}>
          <h3>{copyText('Trạng thái hạ tầng Advanced RAG & Mô hình')}</h3>
          <ul>
            <li>{`Embedding: ${infra.embedding?.model || 'bge-m3'} (${infra.embedding?.online ? 'Trực tuyến' : `Dự phòng ${infra.embedding?.fallback || 'Hybrid'}`})`}</li>
            <li>{`Vector DB: ${infra.vector_db?.engine || 'qdrant'} (${infra.vector_db?.online ? 'Trực tuyến' : `Dự phòng ${infra.vector_db?.fallback || 'PostgreSQL BM25'}`})`}</li>
            <li>{`Reranker: ${infra.reranker?.model || 'bge-reranker-v2-m3'} (${infra.reranker?.online ? 'Trực tuyến' : `Dự phòng ${infra.reranker?.fallback || 'Cross-Feature'}`})`}</li>
            <li>{`Chế độ điều phối AI: ${infra.llm?.provider_mode || 'hybrid_local_first'} (Đang phục vụ: ${infra.llm?.active_engine === 'CLOUD_GEMINI' ? `Cloud Gemini · ${infra.llm?.cloud_gemini?.primary_model || 'gemini-3.1-flash-lite'}` : infra.llm?.active_engine === 'LOCAL_QWEN' ? `Local · ${infra.llm?.text_model || 'qwen3-4b'}` : 'Quy tắc tất định'})`}</li>
            <li>{`Local LLM (${infra.llm?.text_model || 'qwen3-4b'}): ${(infra.llm?.local_text_online ?? infra.llm?.text_online) ? 'Trực tuyến' : 'Tắt (tự động chuyển sang Gemini Cloud)'}`}</li>
            <li>{`Gemini Cloud (${infra.llm?.cloud_gemini?.primary_model || 'gemini-3.1-flash-lite'}): ${infra.llm?.cloud_gemini?.online ? 'Sẵn sàng (Văn bản + JSON + Thị giác OCR)' : 'Chưa bật khóa API'}`}</li>
            {infra.gpu?.available && (
              <li>{`GPU / VRAM: ${infra.gpu.device_name} (${infra.gpu.vram_used_mib} / ${infra.gpu.vram_total_mib} MiB · GPU ${infra.gpu.gpu_utilization_pct}%)`}</li>
            )}
          </ul>
        </section>

        <section className="surface" style={{ padding: 12 }}>
          <h3>{copyText('Đo lường thời gian thực (Live Telemetry)')}</h3>
          <p>{`Số lượt hội thoại ghi nhận: ${live.sampled_requests ?? 0}`}</p>
          <p>{`TTFT P50 / P95: ${live.ttft_p50_ms ?? 0} ms / ${live.ttft_p95_ms ?? 0} ms`}</p>
          <p>{`Hoàn thành P50 / P95: ${live.completion_p50_ms ?? 0} ms / ${live.completion_p95_ms ?? 0} ms`}</p>
          <p>{`Tỷ lệ trích dẫn được xác thực: ${live.citation_verified_rate_pct ?? 100}%`}</p>
        </section>
      </div>
    </Page>
  );
}

export function AiOperationsHub({ client, buildingId = '', unitId = '', roles = [] }) {
  const canKnowledge = roles.some(r => ['admin', 'director', 'cskh', 'commercial_manager', 'technical_lead'].includes(r));
  const canAnalytics = roles.some(r => ['admin', 'director', 'accountant', 'technical_lead', 'cskh', 'commercial_manager'].includes(r));
  const canQuality = roles.some(r => ['admin', 'director'].includes(r));

  const tabs = [
    ['memory', 'Trí nhớ hội thoại'],
    ...(canKnowledge ? [['knowledge', 'Quản trị tri thức AI']] : []),
    ...(canAnalytics ? [['analytics', 'AI Phân tích & Dự báo']] : []),
    ...(canQuality ? [['quality', 'Đánh giá chất lượng AI']] : []),
  ];

  const [activeTab, setActiveTab] = useState(tabs[0][0]);
  const currentTab = tabs.some(([k]) => k === activeTab) ? activeTab : tabs[0][0];

  return (
    <section aria-label={copyText('Trung tâm điều hành & quản trị AI GreenCity')} style={{ marginTop: 14 }}>
      {tabs.length > 1 && (
        <nav className="portal-tabs" aria-label={copyText('Phân hệ quản trị AI')} style={{ marginBottom: 12 }}>
          {tabs.map(([key, label]) => (
            <button
              key={key}
              type="button"
              className={currentTab === key ? 'button-primary' : 'button-secondary'}
              aria-current={currentTab === key ? 'page' : undefined}
              onClick={() => setActiveTab(key)}
            >
              {copyText(label)}
            </button>
          ))}
        </nav>
      )}
      {currentTab === 'memory' && <ConversationMemoryPanel client={client} unitId={unitId} />}
      {currentTab === 'knowledge' && canKnowledge && <AiKnowledgeAdminCenter client={client} buildingId={buildingId} roles={roles} />}
      {currentTab === 'analytics' && canAnalytics && <AiAnalyticsForecastPanel client={client} buildingId={buildingId} />}
      {currentTab === 'quality' && canQuality && <AiQualityEvaluationPanel client={client} />}
    </section>
  );
}
