import { messageLocale, codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Activity, CalendarClock, ClipboardList, Plus, RefreshCw, Wrench } from 'lucide-react';
import { WorkOrderCard } from './WorkOrderWorkspace';
import { MaintenanceRiskPanel } from './MaintenanceRiskPanel';
import { WorkOrderSkillSettings } from './WorkOrderSkillSettings';
import './MaintenanceDesktopView.css';

const OCCURRENCE_LABELS = { DUE: 'Đến hạn', WO_CREATED: 'Đã tạo việc', IN_PROGRESS: 'Đang xử lý', COMPLETED: 'Hoàn tất', DEFERRED: 'Đã hoãn', CANCELLED: 'Đã hủy' };
const nowForInput = () => {
  const date = new Date(Date.now() + 86_400_000);
  return new Date(date.getTime() - date.getTimezoneOffset() * 60_000).toISOString().slice(0, 16);
};
const localDateTimeToIso = value => new Date(value).toISOString();
const messageFor = error => error?.message || 'Máy chủ chưa thể xử lý yêu cầu.';

export function MaintenanceDesktopView({ account, client, initialRecordId = '' }) {
  const [initialBuildingPart, initialOccurrencePart] = initialRecordId.includes(':')
    ? initialRecordId.split(':')
    : ['', initialRecordId];
  const isTechnician = account.roles?.includes('technician');
  const isDirector = account.roles?.includes('director');
  const isLead = account.roles?.includes('technical_lead') || isDirector;
  const commandKeys = useRef(new Map());
  const [buildings, setBuildings] = useState([]);
  const [buildingId, setBuildingId] = useState(initialBuildingPart || '');
  const [focusedOccurrenceId, setFocusedOccurrenceId] = useState(initialOccurrencePart || '');
  const [focusError, setFocusError] = useState(null);
  const [assets, setAssets] = useState([]);
  const [assetId, setAssetId] = useState('');
  const [plans, setPlans] = useState([]);
  const [occurrences, setOccurrences] = useState([]);
  const [history, setHistory] = useState([]);
  const [assignedWorkOrders, setAssignedWorkOrders] = useState([]);
  const [selectedWorkOrder, setSelectedWorkOrder] = useState(null);
  const [assetCode, setAssetCode] = useState('');
  const [assetName, setAssetName] = useState('');
  const [assetDescription, setAssetDescription] = useState('');
  const [planCode, setPlanCode] = useState('');
  const [planTitle, setPlanTitle] = useState('');
  const [intervalDays, setIntervalDays] = useState('30');
  const [nextDueAt, setNextDueAt] = useState(nowForInput);
  const [planChecklist, setPlanChecklist] = useState('Kiểm tra thiết bị\nGhi nhận kết quả\nXác nhận vận hành');
  const [evidenceRequired, setEvidenceRequired] = useState(true);
  const [deferId, setDeferId] = useState('');
  const [deferUntil, setDeferUntil] = useState(nowForInput);
  const [deferReason, setDeferReason] = useState('');
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [notice, setNotice] = useState('');

  const loadTechnician = useCallback(async signal => {
    const items = await client.listAssignedMaintenanceWorkOrders({ signal });
    setAssignedWorkOrders(items);
    if (selectedWorkOrder?.id) {
      const updated = items.find(item => item.id === selectedWorkOrder.id);
      if (updated) setSelectedWorkOrder(updated);
    }
  }, [client, selectedWorkOrder?.id]);

  const loadLead = useCallback(async (requestedBuildingId = buildingId, signal) => {
    if (!requestedBuildingId) {
      setAssets([]); setOccurrences([]); setPlans([]); setHistory([]); setAssetId('');
      return;
    }
    const [nextAssets, nextOccurrences] = await Promise.all([
      client.listMaintenanceAssets(requestedBuildingId, { signal }),
      client.listMaintenanceOccurrences(requestedBuildingId, { signal }),
    ]);
    setAssets(nextAssets);
    setOccurrences(nextOccurrences.items);
    const selected = nextAssets.find(item => item.id === assetId) || nextAssets[0];
    setAssetId(selected?.id || '');
    if (selected) {
      const [nextPlans, nextHistory] = await Promise.all([
        client.listMaintenancePlans(selected.id, { signal }),
        client.getMaintenanceHistory(selected.id, { signal }),
      ]);
      setPlans(nextPlans);
      setHistory(nextHistory.items);
    } else {
      setPlans([]); setHistory([]);
    }
    if (selectedWorkOrder?.id) {
      setSelectedWorkOrder(await client.getWorkOrder(selectedWorkOrder.id, { signal }));
    }
  }, [assetId, buildingId, client, selectedWorkOrder?.id]);

  const refresh = useCallback(async signal => {
    setError(null);
    if (isTechnician && !isLead) return loadTechnician(signal);
    return loadLead(buildingId, signal);
  }, [buildingId, isLead, isTechnician, loadLead, loadTechnician]);

  useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const loadPage = async () => {
      setLoading(true);
      try {
        if (isTechnician && !isLead) await loadTechnician(controller.signal);
        else {
          const options = await client.listMaintenanceBuildings({ signal: controller.signal });
          if (!active) return;
          setBuildings(options);
          if (focusedOccurrenceId && client.getMaintenanceOccurrence) {
            try {
              const targetOcc = await client.getMaintenanceOccurrence(focusedOccurrenceId, { signal: controller.signal });
              if (!active) return;
              setFocusError(null);
              setBuildingId(targetOcc.building_id);
              setAssetId(targetOcc.asset_id);
            } catch (occErr) {
              if (occErr?.name !== 'AbortError' && active) {
                setFocusError(occErr);
                if (options.length) setBuildingId(current => current || options[0].id);
                else setLoading(false);
              }
            }
          } else if (options.length) {
            setBuildingId(current => (options.some(b => b.id === current) ? current : options[0].id));
          } else {
            setLoading(false);
          }
        }
      } catch (caught) {
        if (caught?.name !== 'AbortError' && active) setError(caught);
      } finally {
        if (active) setLoading(false);
      }
    };
    loadPage();
    return () => { active = false; controller.abort(); };
  }, [client, isLead, isTechnician, loadTechnician]);

  useEffect(() => {
    if (!isLead || !buildingId) return undefined;
    const controller = new AbortController();
    setLoading(true);
    loadLead(buildingId, controller.signal)
      .catch(caught => { if (caught?.name !== 'AbortError') setError(caught); })
      .finally(() => setLoading(false));
    return () => controller.abort();
  }, [buildingId, isLead, loadLead]);

  const actionKey = name => {
    if (!commandKeys.current.has(name)) commandKeys.current.set(name, globalThis.crypto.randomUUID());
    return commandKeys.current.get(name);
  };

  const perform = async (name, callback, successText) => {
    setBusy(name);
    setError(null);
    setNotice('');
    try {
      const result = await callback();
      await refresh();
      commandKeys.current.delete(name);
      setNotice(successText);
      return result;
    } catch (caught) {
      setError(caught);
      return null;
    } finally {
      setBusy('');
    }
  };

  const createAsset = async () => {
    if (!buildingId) return;
    const name = 'create-asset';
    const created = await perform(name, () => client.createMaintenanceAsset({
      building_id: buildingId, code: assetCode, name: assetName, description: assetDescription,
    }, { idempotencyKey: actionKey(name) }), 'Đã tạo Asset.');
    if (created) {
      setAssetCode(''); setAssetName(''); setAssetDescription(''); setAssetId(created.id);
    }
  };

  const createPlan = async () => {
    const checklist = planChecklist.split(/\r?\n/).map(label => label.trim()).filter(Boolean).map(label => ({ label, required: true }));
    if (!assetId || checklist.length === 0) {
      setError(new Error('Chọn Asset và thêm ít nhất một mục checklist.'));
      return;
    }
    const name = `create-plan:${assetId}:${planCode}`;
    const created = await perform(name, () => client.createMaintenancePlan({
      asset_id: assetId, code: planCode, title: planTitle, interval_days: Number(intervalDays),
      next_due_at: localDateTimeToIso(nextDueAt), checklist, evidence_required: evidenceRequired,
    }, { idempotencyKey: actionKey(name) }), 'Đã tạo kế hoạch bảo trì.');
    if (created) { setPlanCode(''); setPlanTitle(''); }
  };

  const runScheduler = () => {
    const asOf = new Date().toISOString();
    const name = `scheduler:${buildingId}:${asOf}`;
    return perform(name, () => client.runMaintenanceScheduler(asOf, { idempotencyKey: actionKey(name) }), 'Đã tạo lịch bảo trì tự động và cập nhật lại danh sách phiếu giao việc.');
  };

  const openWorkOrder = async workOrderId => {
    setBusy('load-work-order'); setError(null); setNotice('');
    try {
      setSelectedWorkOrder(await client.getWorkOrder(workOrderId));
    } catch (caught) { setError(caught); }
    finally { setBusy(''); }
  };

  const deferOccurrence = occurrence => perform(`defer:${occurrence.id}`, () => client.deferMaintenanceOccurrence(occurrence.id, {
    expected_version: occurrence.version,
    defer_until: localDateTimeToIso(deferUntil),
    reason: deferReason,
  }), 'Đã hoãn lịch bảo trì.');

  const selectAsset = async id => {
    setAssetId(id);
    if (!id) { setPlans([]); setHistory([]); return; }
    setError(null);
    try {
      const [nextPlans, nextHistory] = await Promise.all([client.listMaintenancePlans(id), client.getMaintenanceHistory(id)]);
      setPlans(nextPlans); setHistory(nextHistory.items);
    } catch (caught) { setError(caught); }
  };

  useEffect(() => {
    if (!focusedOccurrenceId || loading) return;
    const node = document.getElementById(`maintenance-occurrence-${focusedOccurrenceId}`);
    node?.focus({ preventScroll: true });
    node?.scrollIntoView({ block: 'center' });
  }, [focusedOccurrenceId, loading, occurrences.length]);

  const selectedAsset = useMemo(() => assets.find(asset => asset.id === assetId) || null, [assetId, assets]);

  if (isTechnician && !isLead) return <div className="desktop-page maintenance-page">
    <div className="page-heading"><div><p className="eyebrow">{copyText("Kỹ thuật · Công việc được giao")}</p><h1>{copyText("Bảo trì của tôi")}</h1><p>{copyText("Chỉ hiển thị Work Order bảo trì được máy chủ giao cho phiên hiện tại.")}</p></div></div>
    {loading && <p role="status">{copyText("Đang tải Work Order bảo trì…")}</p>}
    {error && <p className="maintenance-error" role="alert">{messageFor(error)}</p>}
    {!loading && assignedWorkOrders.length === 0 && <section className="surface maintenance-empty"><Wrench size={28} /><h2>{copyText("Chưa có Work Order bảo trì được giao")}</h2><p>{copyText("Khi trưởng kỹ thuật phân công công việc, hồ sơ sẽ xuất hiện tại đây.")}</p></section>}
    <div className="maintenance-work-list">{assignedWorkOrders.map(item => <section className="surface maintenance-work-card" key={item.id}>
      <div><span className={`maintenance-status maintenance-status-${item.status.toLowerCase()}`}>{codeLabel(item.status)}</span><h2>{item.code} · {item.title}</h2><p>{copyText(item.description)}</p></div>
      <button className="button-secondary" type="button" onClick={() => openWorkOrder(item.id)}>{copyText("Mở Work Order")}</button>
      {selectedWorkOrder?.id === item.id && <WorkOrderCard account={account} client={client} workOrder={selectedWorkOrder}
        busy={busy} setBusy={setBusy} setError={setError} setNotice={setNotice} reload={refresh} commandKeys={commandKeys} />}
    </section>)}</div>
    {notice && <p className="maintenance-notice" role="status">{copyText(notice)}</p>}
  </div>;

  return <div className="desktop-page maintenance-page">
    <div className="page-heading"><div><p className="eyebrow">{copyText("Tài sản · Kế hoạch · Lịch sử")}</p><h1>{copyText("Kỹ thuật & Bảo trì")}</h1><p>{copyText("Tạo kế hoạch bảo trì, sinh Work Order và theo dõi lịch sử nghiệm thu theo tòa nhà được cấp.")}</p></div><button className="button-primary" type="button" onClick={runScheduler} disabled={Boolean(busy) || !buildingId}><RefreshCw size={16} />{copyText("Tạo lịch bảo trì tự động")}</button></div>
    <section className="surface maintenance-toolbar">
      <label>
        <span id="maintenance-building-label">{copyText("Tòa nhà")}</span>
        <select aria-labelledby="maintenance-building-label" value={buildingId} onChange={event => {
          setBuildingId(event.target.value); setAssetId(''); setSelectedWorkOrder(null);
        }}>
          <option value="">{copyText("Chọn tòa nhà")}</option>
          {buildings.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
      </label>
      <span>{phrase("Site hiện tại · {0}", account.site)}</span>
    </section>
    {loading && <p role="status">{copyText("Đang tải Asset, kế hoạch và occurrence…")}</p>}
    {focusError && <div className="maintenance-error" role="alert"><span>{messageFor(focusError)}</span> <button type="button" className="button-secondary" onClick={() => setFocusError(null)}>{copyText("Đóng thông báo")}</button></div>}
    {focusedOccurrenceId && !focusError && occurrences.some(item => item.id === focusedOccurrenceId) && (
      <div className="surface" style={{ padding: '10px 16px', display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 12 }} role="status">
        <span>{copyText('Đang mở trực tiếp hạng mục bảo trì đến hạn từ Tổng quan.')}</span>
        <button type="button" className="button-secondary" onClick={() => setFocusedOccurrenceId('')}>{copyText('Xem tất cả hạng mục')}</button>
      </div>
    )}
    {error && <p className="maintenance-error" role="alert">{messageFor(error)}</p>}
    {!loading && buildings.length === 0 && <section className="surface maintenance-empty"><Wrench size={28} /><h2>{copyText("Chưa có tòa nhà kỹ thuật được cấp")}</h2><p>{copyText("Vui lòng liên hệ quản trị viên để được phân công tòa nhà phụ trách.")}</p></section>}
    {isLead && buildingId && <MaintenanceRiskPanel key={buildingId} account={account} client={client} buildingId={buildingId} />}
    {buildingId && <div className="maintenance-grid">
      <section className="surface maintenance-panel">
        <div className="maintenance-panel-heading"><div><h2>{copyText("Thiết bị và tài sản")}</h2><p>{phrase("{0} thiết bị trong phạm vi tòa nhà.", assets.length)}</p></div><span className="maintenance-count">{selectedAsset?.status || '—'}</span></div>
        <div className="maintenance-asset-list">{assets.map(asset => <button key={asset.id} className={`maintenance-asset ${asset.id === assetId ? 'is-selected' : ''}`} onClick={() => selectAsset(asset.id)}><span><strong>{asset.code}</strong><small>{asset.name}</small></span><span aria-hidden="true">›</span></button>)}{assets.length === 0 && <p className="maintenance-empty-copy">{copyText("Chưa có Asset. Tạo thiết bị để bắt đầu lập kế hoạch.")}</p>}</div>
        <div className="maintenance-form"><h3><Plus size={16} />{copyText("Tạo Asset")}</h3><label><span id="maintenance-asset-type-label">{copyText("Mã loại tài sản (tự cấp mã AST)")}</span><input value={assetCode} onChange={event => setAssetCode(event.target.value.toUpperCase())} maxLength={30} placeholder={copyText("Ví dụ: PUMP")} aria-labelledby="maintenance-asset-type-label" aria-describedby="maintenance-asset-type-hint" /><small id="maintenance-asset-type-hint">{copyText("Nhập mã loại thiết bị, ví dụ PUMP. Hệ thống tự cấp mã tài sản AST khi lưu.")}</small></label><label>{copyText("Tên thiết bị")}<input value={assetName} onChange={event => setAssetName(event.target.value)} maxLength={200} /></label><label>{copyText("Mô tả")}<textarea value={assetDescription} onChange={event => setAssetDescription(event.target.value)} rows={2} maxLength={4000} /></label><button className="button-secondary" type="button" disabled={Boolean(busy) || !buildingId || assetCode.trim().length < 2 || assetName.trim().length < 2} onClick={createAsset}>{copyText("Tạo Asset")}</button></div>
      </section>

      <section className="surface maintenance-panel">
        <div className="maintenance-panel-heading"><div><h2>{copyText("Maintenance Plan")}</h2><p>{selectedAsset ? phrase("{0} · {1} kế hoạch", selectedAsset.code, plans.length) : copyText("Chọn Asset để xem hoặc tạo kế hoạch.")}</p></div><CalendarClock size={20} /></div>
        {plans.map(plan => <div className="maintenance-plan-row" key={plan.id}><span><strong>{plan.code} · {plan.title}</strong><small>{phrase("Mỗi {0} ngày · đến hạn ", plan.interval_days)}{new Date(plan.next_due_at).toLocaleDateString(messageLocale())}</small></span><span className={plan.is_active ? 'maintenance-active' : 'maintenance-inactive'}>{plan.is_active ? copyText("Đang hoạt động") : copyText("Đã dừng")}</span></div>)}
        {selectedAsset && <div className="maintenance-form"><h3><Plus size={16} />{copyText("Tạo kế hoạch")}</h3><div className="maintenance-form-grid"><label>{copyText("Mã kế hoạch")}<input value={planCode} onChange={event => setPlanCode(event.target.value.toUpperCase())} maxLength={50} /></label><label>{copyText("Chu kỳ (ngày)")}<input type="number" min="1" max="3650" value={intervalDays} onChange={event => setIntervalDays(event.target.value)} /></label><label className="maintenance-form-wide">{copyText("Tên kế hoạch")}<input value={planTitle} onChange={event => setPlanTitle(event.target.value)} maxLength={200} /></label><label className="maintenance-form-wide">{copyText("Lần bảo trì kế tiếp")}<input type="datetime-local" value={nextDueAt} onChange={event => setNextDueAt(event.target.value)} /></label><label className="maintenance-form-wide">{copyText("Checklist, mỗi dòng một mục")}<textarea rows={3} value={planChecklist} onChange={event => setPlanChecklist(event.target.value)} /></label></div><label className="maintenance-check"><input type="checkbox" checked={evidenceRequired} onChange={event => setEvidenceRequired(event.target.checked)} />{copyText("Bắt buộc ảnh trước khi gửi nghiệm thu")}</label><button className="button-secondary" type="button" disabled={Boolean(busy) || !assetId || planCode.trim().length < 2 || planTitle.trim().length < 3 || !nextDueAt} onClick={createPlan}>{copyText("Tạo kế hoạch bảo trì")}</button></div>}
      </section>

      <section className="surface maintenance-panel maintenance-occurrences">
        <div className="maintenance-panel-heading"><div><h2>{copyText("Occurrence & Work Order")}</h2><p>{phrase("{0} lịch sử phát sinh trong tòa nhà.", occurrences.length)}</p></div><Activity size={20} /></div>
        {occurrences.length === 0 ? <p className="maintenance-empty-copy">{copyText("Chưa có lịch bảo trì phát sinh. Hãy tạo kế hoạch đến hạn rồi bấm Tạo lịch bảo trì tự động.")}</p> : <div className="maintenance-occurrence-list">{occurrences.filter(item => !focusedOccurrenceId || item.id === focusedOccurrenceId).map(item => <div className={`maintenance-occurrence-row ${focusedOccurrenceId === item.id ? 'is-selected' : ''}`} id={`maintenance-occurrence-${item.id}`} tabIndex={-1} key={item.id}>
          <div><span className={`maintenance-status maintenance-status-${item.status.toLowerCase()}`}>{copyText(OCCURRENCE_LABELS[item.status]) || codeLabel(item.status)}</span><strong>{copyText("Đến hạn ")}{new Date(item.due_at).toLocaleString(messageLocale())}</strong><small>{copyText("Occurrence ")}{item.id.slice(0, 8)}{copyText(" · Asset ")}{item.asset_id.slice(0, 8)}</small>{item.defer_reason && <small>{phrase("Lý do hoãn: {0}", item.defer_reason)}</small>}</div>
          {item.work_order_id && <button className="button-secondary" type="button" onClick={() => openWorkOrder(item.work_order_id)}>{copyText("Mở Work Order")}</button>}
          {['DUE', 'WO_CREATED'].includes(item.status) && <button className="button-text" type="button" onClick={() => setDeferId(deferId === item.id ? '' : item.id)}>{copyText("Hoãn lịch")}</button>}
          {deferId === item.id && <div className="maintenance-defer-form"><label>{copyText("Thời điểm mới")}<input type="datetime-local" value={deferUntil} onChange={event => setDeferUntil(event.target.value)} /></label><label>{copyText("Lý do")}<input value={deferReason} onChange={event => setDeferReason(event.target.value)} /></label><button className="button-secondary" disabled={Boolean(busy) || deferReason.trim().length < 3} onClick={() => deferOccurrence(item)}>{copyText("Lưu hoãn")}</button></div>}
        </div>)}</div>}
        {selectedWorkOrder && <div className="maintenance-work-detail"><div className="maintenance-panel-heading"><div><h3>{selectedWorkOrder.code} · {selectedWorkOrder.title}</h3><p>{phrase("Occurrence liên kết {0}", selectedWorkOrder.maintenance_occurrence_id?.slice(0, 8))}</p></div><button className="button-text" type="button" onClick={() => setSelectedWorkOrder(null)}>{copyText("Đóng")}</button></div><WorkOrderCard key={selectedWorkOrder.id} account={account} client={client} workOrder={selectedWorkOrder}
          busy={busy} setBusy={setBusy} setError={setError} setNotice={setNotice} reload={refresh} commandKeys={commandKeys} /></div>}
      </section>

      {selectedAsset && <section className="surface maintenance-panel maintenance-history"><div className="maintenance-panel-heading"><div><h2>{copyText("Lịch sử Asset")}</h2><p>{selectedAsset.code} · {phrase("{0} lần nghiệm thu", history.length)}</p></div><ClipboardList size={20} /></div>{history.length === 0 ? <p className="maintenance-empty-copy">{copyText("Chưa có lịch sử nghiệm thu cho Asset này.")}</p> : history.map(item => <div className="maintenance-history-row" key={item.id}><span><strong>{new Date(item.completed_at).toLocaleString(messageLocale())}</strong><small>{item.result_summary}</small></span><code>{copyText("WO ")}{item.work_order_id.slice(0, 8)}</code></div>)}</section>}
    </div>}
    {isLead && buildingId && <WorkOrderSkillSettings client={client} buildingId={buildingId} />}
    {notice && <p className="maintenance-notice" role="status">{copyText(notice)}</p>}
  </div>;
}
