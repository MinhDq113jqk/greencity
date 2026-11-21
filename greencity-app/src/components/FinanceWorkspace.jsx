import React, { useRef, useState } from 'react';
import { message as copyText } from '../preferences/messages.js';
import { BillingDesktopView } from './BillingDesktopView';
import { PaymentsPanel } from './PortalExtraPanels';
import { Field, State, usePortalData } from './PortalPanels';
import { ResourcePoliciesPanel } from './ResourcePoliciesPanel';

const sections = [
  ['invoices', 'Hóa đơn và công nợ'],
  ['costs', 'Thiết lập chi phí'],
  ['sources', 'Nguồn phí và thanh toán'],
];

export function FinanceWorkspace({ account, client, onToast }) {
  const [section, setSection] = useState('invoices');
  const [buildingId, setBuildingId] = useState('');
  const [unitId, setUnitId] = useState('');
  const resourcePoliciesRef = useRef(null);
  const options = usePortalData(client, '/options', {}, section !== 'invoices');
  const canEditResourcePolicies = account.roles.some(role => ['admin', 'director', 'cskh'].includes(role));
  const buildings = options.data?.buildings || [];
  const building = buildings.find(item => item.id === buildingId);
  const units = options.data?.units || [];
  const selectedUnit = units.find(item => item.id === unitId);

  return <div className="desktop-page billing-page">
    <div className="page-heading"><h1>{copyText('Tài chính & Công nợ')}</h1></div>
    <nav className="portal-tabs finance-tabs" aria-label={copyText('Phân hệ tài chính và công nợ')}>
      {sections.map(([id, label]) => <button key={id} type="button"
        className={section === id ? 'button-primary' : 'button-secondary'}
        aria-pressed={section === id} onClick={() => setSection(id)}>{copyText(label)}</button>)}
    </nav>

    {section === 'costs' && <>
      <State state={options} />
      <Field label="Tòa nhà">
        <select value={building?.id || ''} disabled={!options.data} onChange={event => {
          setBuildingId(event.target.value);
          setUnitId('');
        }}>
          <option value="">{copyText('Chọn tòa nhà được cấp quyền')}</option>
          {buildings.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </Field>
      {options.data && !building && <p>{copyText('Chọn tòa nhà để xem và thiết lập chi phí.')}</p>}
      {building && <div>
        <button type="button" className="button-secondary" onClick={() => {
          resourcePoliciesRef.current?.focus({ preventScroll: true });
          resourcePoliciesRef.current?.scrollIntoView({ block: 'start' });
        }}>{copyText('Đến phần phí gửi xe, tiện ích và dịch vụ')}</button>
      </div>}
    </>}

    {section !== 'sources' && <BillingDesktopView account={account} client={client} onToast={onToast}
      showSettings={section === 'costs'} buildingId={building?.id} />}
    {section === 'costs' && building && <div ref={resourcePoliciesRef} tabIndex={-1}>
      <ResourcePoliciesPanel key={building.id} client={client} buildingId={building.id}
        readOnly={!canEditResourcePolicies} withinFinance />
    </div>}

    {section === 'sources' && <>
      <State state={options} />
      <Field label="Căn hộ">
        <select value={selectedUnit?.id || ''} disabled={!options.data} onChange={event => setUnitId(event.target.value)}>
          <option value="">{copyText('Tất cả căn trong phạm vi')}</option>
          {units.map(unit => {
            const unitBuilding = buildings.find(item => item.id === unit.building_id);
            return <option key={unit.id} value={unit.id}>{unit.unit_number}{unitBuilding && ` · ${unitBuilding.name}`}</option>;
          })}
        </select>
      </Field>
      {options.data && <PaymentsPanel key={selectedUnit?.id || 'all'} client={client} unitId={selectedUnit?.id} manager />}
    </>}
  </div>;
}
