import React, { useEffect, useRef, useState } from 'react';
import { message as copyText } from '../preferences/messages.js';
import { BillingDesktopView } from './BillingDesktopView';
import { CounterPaymentPanel } from './CounterPaymentPanel';
import { FinanceProposalDetail, FinanceProposalDraft } from './FinanceProposalFlow';
import { FinanceRecordLookup } from './FinanceRecordLookup';
import { BillingReviewDetail } from './FinancialControlPanel';
import { PaymentsPanel } from './PortalExtraPanels';
import { Field, State, usePortalData } from './PortalPanels';
import { ResourcePoliciesPanel } from './ResourcePoliciesPanel';
import { UtilityBillAlertDetail, UtilityBillAlertsPanel } from './UtilityBillAlertsPanel';

const sections = [
  ['counter', 'Thu tiền tại quầy'],
  ['invoices', 'Hóa đơn và công nợ'],
  ['costs', 'Thiết lập chi phí'],
  ['sources', 'Nguồn phí và thanh toán'],
  ['utility-alerts', 'Cảnh báo tiền điện, nước'],
];

export function FinanceWorkspace({ account, client, onToast, onNavigate, initialSection = '', sourcesFilters, onSourcesFiltersChange, onBackToOverview, onDataMutated }) {
  const [entryTab, entryId, entryFeeId] = initialSection.split(':');
  const isSourcesReconciliationPreset = entryTab === 'sources' && entryId === 'reconciliation';
  const focusedIntentId = entryTab === 'sources' && entryId && !isSourcesReconciliationPreset ? entryId : '';
  const [section, setSection] = useState(() => {
    if (sections.some(([id]) => id === entryTab)) return entryTab;
    if (['reviews', 'commands', 'ar', 'unmatched', 'control', 'debt-reduction', 'debt-reduction-new'].includes(entryTab)) return 'invoices';
    return account.roles.includes('accountant') ? 'counter' : 'invoices';
  });
  const [counterHandoff, setCounterHandoff] = useState(null);
  const [receiptRequest, setReceiptRequest] = useState(null);
  const [buildingId, setBuildingId] = useState(entryTab === 'costs' ? entryId || '' : '');
  const [localSourcesFilters, setLocalSourcesFilters] = useState(() => ({
    unitId: '',
    status: isSourcesReconciliationPreset ? 'RECONCILIATION' : 'ALL',
    query: '',
  }));
  const activeSourcesFilters = onSourcesFiltersChange
    ? (sourcesFilters || { unitId: '', status: 'ALL', query: '' })
    : localSourcesFilters;
  const updateSourcesFilters = patch => {
    if (onSourcesFiltersChange) {
      onSourcesFiltersChange(previous => ({ ...(previous || { unitId: '', status: 'ALL', query: '' }), ...patch }));
    } else {
      setLocalSourcesFilters(previous => ({ ...previous, ...patch }));
    }
  };
  useEffect(() => {
    if (isSourcesReconciliationPreset && onSourcesFiltersChange) {
      onSourcesFiltersChange(previous => (previous?.status === 'RECONCILIATION'
        ? previous
        : { ...(previous || { unitId: '', status: 'ALL', query: '' }), status: 'RECONCILIATION' }));
    }
  }, [isSourcesReconciliationPreset, onSourcesFiltersChange]);
  const unitId = activeSourcesFilters.unitId || '';
  const [parkingRevision, setParkingRevision] = useState(0);
  const resourcePoliciesRef = useRef(null);
  const utilityAlert = entryTab === 'utility-alerts' && entryId;
  const exactReview = entryTab === 'reviews' && entryId;
  const debtReduction = entryTab === 'debt-reduction' && entryId;
  const debtReductionDraft = entryTab === 'debt-reduction-new' && entryId;
  const receiptRefund = entryTab === 'receipt-refund' && entryId;
  const receiptRefundDraft = entryTab === 'receipt-refund-new' && entryId;
  const exactEntry = exactReview || debtReduction || debtReductionDraft || receiptRefund || receiptRefundDraft || utilityAlert;
  const options = usePortalData(client, '/options', {}, (!exactEntry && section === 'invoices') || section === 'costs' || section === 'sources' ||
    (section === 'utility-alerts' && !utilityAlert));
  const receiptSource = usePortalData(client, `/finance/receipt-refunds/source/${entryId}`, {}, entryTab === 'counter' && Boolean(entryId));
  const canEditResourcePolicies = account.roles.some(role => ['admin', 'director', 'cskh'].includes(role));
  const buildings = options.data?.buildings || [];
  const building = buildings.find(item => item.id === buildingId);
  const units = options.data?.units || [];
  const selectedUnit = units.find(item => item.id === unitId);
  const openReview = id => onNavigate('finance', id ? `reviews:${id}` : 'reviews');
  const openDebtReduction = id => onNavigate('finance', `debt-reduction:${id}`);
  const openRefund = id => onNavigate('finance', `receipt-refund:${id}`);
  const startRefund = id => onNavigate('finance', `receipt-refund-new:${id}`);
  const returnToReceipt = source => onNavigate('finance', source ? `counter:${source.payment_id}` : 'counter');

  function openFromCounter(handoff) {
    setCounterHandoff(handoff);
    setSection('invoices');
  }

  return <div className="desktop-page billing-page">
    <div className="page-heading"><h1>{copyText('Tài chính & Công nợ')}</h1></div>
    <nav className="portal-tabs finance-tabs" aria-label={copyText('Phân hệ tài chính và công nợ')}>
      {sections.map(([id, label]) => <button key={id} type="button"
        className={section === id ? 'button-primary' : 'button-secondary'}
        aria-pressed={(receiptRefund || receiptRefundDraft ? 'counter' : section) === id}
        onClick={() => (exactEntry || focusedIntentId) ? onNavigate('finance', id) : setSection(id)}>{copyText(label)}</button>)}
    </nav>

    {exactReview && <BillingReviewDetail client={client} id={entryId} onShowAll={() => openReview()}
      onUpdated={() => onToast?.('Đã ghi nhận thao tác.')} />}
    {debtReductionDraft && <FinanceProposalDraft client={client} sourceId={entryId} onOpen={openDebtReduction}
      onBack={() => onNavigate('finance', `invoices:${entryId}`)} onSubmitted={() => onToast?.('Đã trình duyệt đề nghị giảm công nợ.')} />}
    {debtReduction && <FinanceProposalDetail client={client} id={entryId}
      onBack={() => onNavigate('finance', 'commands')} onUpdated={() => onToast?.('Đã ghi nhận thao tác.')} />}
    {receiptRefundDraft && <FinanceProposalDraft client={client} sourceId={entryId} onOpen={openRefund} forRefund
      onBack={returnToReceipt} onSubmitted={() => onToast?.('Đã trình duyệt đề nghị hoàn tiền.')} />}
    {receiptRefund && <FinanceProposalDetail client={client} id={entryId} forRefund
      onBack={returnToReceipt} onUpdated={() => onToast?.('Đã ghi nhận thao tác.')} />}
    {utilityAlert && <UtilityBillAlertDetail client={client} id={entryId}
      onBack={() => onNavigate('finance', 'utility-alerts')}
      onOpenInvoice={id => onNavigate('finance', `invoices:${id}`)} />}

    {!exactEntry && <div hidden={section !== 'invoices'}>
      <FinanceRecordLookup client={client} initialInvoiceId={entryTab === 'invoices' ? entryId : undefined}
        onStartDebtReduction={id => onNavigate('finance', `debt-reduction-new:${id}`)}
        onOpenReceipt={code => { setReceiptRequest({ code }); setSection('counter'); }} />
    </div>}

    {(section === 'costs' || (section === 'utility-alerts' && !utilityAlert)) && <>
      <State state={options} />
      <Field label="Tòa nhà">
        <select value={building?.id || ''} disabled={!options.data} onChange={event => {
          setBuildingId(event.target.value);
        }}>
          <option value="">{copyText('Chọn tòa nhà được cấp quyền')}</option>
          {buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </Field>
      {options.data && !building && <p>{copyText(section === 'costs'
        ? 'Chọn tòa nhà để xem và thiết lập chi phí.' : 'Chọn tòa nhà để xem và thiết lập cảnh báo.')}</p>}
    </>}
    {section === 'utility-alerts' && !utilityAlert && building && <UtilityBillAlertsPanel key={building.id}
      client={client} buildingId={building.id} onOpenAlert={id => onNavigate('finance', `utility-alerts:${id}`)} />}

    {!exactEntry && <div hidden={section !== 'counter'}>
      <State state={receiptSource} />
      <CounterPaymentPanel client={client} active={section === 'counter'} receiptRequest={receiptRequest || receiptSource.data}
        onAllocate={(payment, invoices) => openFromCounter({ payment, invoices })}
        onOpenProposal={id => openFromCounter({ proposalId: id })} onStartRefund={startRefund} onOpenRefund={openRefund} />
    </div>}

    {!exactEntry && (section === 'invoices' || section === 'costs') && <BillingDesktopView account={account} client={client} onToast={onToast} onOpenReview={openReview}
      onOpenDebtReduction={openDebtReduction} onOpenRefund={openRefund} onStartRefund={startRefund} buildings={buildings}
      counterHandoff={counterHandoff} onCounterHandoff={() => setCounterHandoff(null)} onBackToCounter={() => setSection('counter')}
      initialFocusSection={section === 'invoices' || section === 'costs' ? entryTab : ''}
      initialRecordId={section === 'costs' ? (building?.id === entryId ? entryFeeId : undefined)
        : ['reviews', 'commands', 'unmatched'].includes(entryTab) ? entryId : undefined}
      showSettings={section === 'costs'} buildingId={building?.id} parkingRevision={parkingRevision} onOpenParking={() => {
        resourcePoliciesRef.current?.focus({ preventScroll: true });
        resourcePoliciesRef.current?.scrollIntoView({ block: 'start' });
      }} />}
    {section === 'costs' && building && <div ref={resourcePoliciesRef} tabIndex={-1}>
      <ResourcePoliciesPanel key={building.id} client={client} buildingId={building.id}
        readOnly={!canEditResourcePolicies} withinFinance onChange={() => setParkingRevision(value => value + 1)} />
    </div>}

    {section === 'sources' && <>
      <State state={options} />
      {!focusedIntentId && <Field label="Căn hộ">
        <select value={selectedUnit?.id || ''} disabled={!options.data} onChange={event => updateSourcesFilters({ unitId: event.target.value })}>
          <option value="">{copyText('Tất cả căn trong phạm vi')}</option>
          {units.map(unit => {
            const unitBuilding = buildings.find(item => item.id === unit.building_id);
            return <option key={unit.id} value={unit.id}>{unit.unit_number}{unitBuilding && ` · ${unitBuilding.name}`}</option>;
          })}
        </select>
      </Field>}
      {options.data && <PaymentsPanel
        key={focusedIntentId ? `intent:${focusedIntentId}` : (selectedUnit?.id || 'all')}
        client={client}
        unitId={focusedIntentId ? undefined : selectedUnit?.id}
        units={units}
        buildings={buildings}
        manager
        focusedIntentId={focusedIntentId}
        intentFilter={{ status: activeSourcesFilters.status || 'ALL', query: activeSourcesFilters.query || '' }}
        onIntentFilterChange={next => updateSourcesFilters({ status: next.status, query: next.query })}
        onSelectIntent={id => onNavigate('finance', id ? `sources:${id}` : 'sources')}
        onBackToOverview={onBackToOverview}
        onIntentUpdated={() => {
          onDataMutated?.();
          onToast?.('Đã cập nhật giao dịch thanh toán.');
        }}
      />}
    </>}
  </div>;
}
