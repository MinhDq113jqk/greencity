import React, { useState } from 'react';
import { message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { Field, Page, Records, State, money, usePortalCommand, usePortalData } from './PortalPanels';

const path = '/finance/utility-bill-alerts';
const utilities = [['electricity', 'Điện'], ['water', 'Nước']];
const roleLabels = { director: 'Giám đốc', accountant: 'Kế toán', admin: 'Quản trị viên' };
const driverLabels = {
  CONSUMPTION: 'Sản lượng cao hơn kỳ tham chiếu.',
  RATE: 'Đơn giá cao hơn kỳ tham chiếu.',
  BOTH: 'Sản lượng và đơn giá đều cao hơn kỳ tham chiếu.',
  UNDETERMINED: 'Cần đối chiếu sản lượng, đơn giá và các khoản miễn giảm.',
};

function SettingsForm({ setting, command, buildingId }) {
  const [policy, setPolicy] = useState(setting.policy);
  const setThreshold = (kind, key, value) =>
    setPolicy(current => ({ ...current, [kind]: { ...current[kind], [key]: value } }));
  const toggleRole = role => setPolicy(current => ({
    ...current,
    recipient_roles: current.recipient_roles.includes(role)
      ? current.recipient_roles.filter(value => value !== role)
      : [...current.recipient_roles, role],
  }));

  function save(event) {
    event.preventDefault();
    const thresholds = Object.fromEntries(utilities.map(([kind]) => [kind, {
      increase_percent: Number(policy[kind].increase_percent),
      increase_vnd: Number(policy[kind].increase_vnd),
    }]));
    void command.run(`${path}/settings/${buildingId}`, {
      ...policy, ...thresholds, expected_version: setting.version,
    });
  }

  return <form className="surface portal-form" onSubmit={save}>
    <h3>{copyText('Thiết lập cảnh báo')}</h3>
    <fieldset className="portal-form" disabled={!setting.can_edit || command.busy}>
      <label>
        <input type="checkbox" checked={policy.enabled}
          onChange={event => setPolicy(current => ({ ...current, enabled: event.target.checked }))} />
        {copyText('Tự động cảnh báo khi chốt kỳ')}
      </label>
      <div className="portal-grid">
        {utilities.map(([kind, label]) => <fieldset key={kind} className="portal-form">
          <legend>{copyText(label)}</legend>
          <Field label={phrase('{0} tăng tối thiểu (%)', copyText(label))} type="number" required
            min={1} max={10000} step={1} value={policy[kind].increase_percent}
            onChange={event => setThreshold(kind, 'increase_percent', event.target.value)} />
          <Field label={phrase('{0} tăng tối thiểu (đồng)', copyText(label))} type="number" required
            min={1} max={999999999999} step={1} value={policy[kind].increase_vnd}
            onChange={event => setThreshold(kind, 'increase_vnd', event.target.value)} />
        </fieldset>)}
      </div>
      <fieldset className="portal-form">
        <legend>{copyText('Vai trò nhận thông báo')}</legend>
        {Object.entries(roleLabels).map(([role, label]) => <label key={role}>
          <input type="checkbox" checked={policy.recipient_roles.includes(role)} onChange={() => toggleRole(role)} />
          {copyText(label)}
        </label>)}
      </fieldset>
      {setting.can_edit && <button type="submit" className="resident-primary" disabled={!policy.recipient_roles.length}>
        {copyText('Lưu thiết lập cảnh báo')}
      </button>}
    </fieldset>
  </form>;
}

function AlertSummary({ alert }) {
  return <>
    <h3>{phrase('Căn hộ {0} · Kỳ {1} · {2}', alert.unit_number, alert.period_key,
      copyText(alert.commodity === 'WATER' ? 'Nước' : 'Điện'))}</h3>
    <dl className="portal-grid">
      <div><dt>{copyText('Số tiền kỳ này')}</dt><dd>{money(alert.amount_vnd)}</dd></div>
      <div><dt>{copyText('Mức tham chiếu')}</dt><dd>{money(alert.reference_vnd)}</dd></div>
      <div><dt>{copyText('Số tiền tăng')}</dt><dd>{money(alert.increase_vnd)}
        {alert.increase_percent != null && ` · ${new Intl.NumberFormat(messageLocale()).format(alert.increase_percent)}%`}</dd></div>
    </dl>
  </>;
}

export function UtilityBillAlertsPanel({ client, buildingId, onOpenAlert }) {
  const settings = usePortalData(client, `${path}/settings/${buildingId}`);
  const alerts = usePortalData(client, path, { building_id: buildingId });
  const command = usePortalCommand(client, settings.refresh);
  return <Page title="Cảnh báo tiền điện, nước" heading="h2"
    description="So sánh các khoản đã phát hành của cùng căn hộ khi chốt kỳ. Cảnh báo khi mức tăng đạt cả hai ngưỡng.">
    <State state={settings} /><State state={command} />
    {settings.data && <SettingsForm key={settings.data.version} setting={settings.data} command={command} buildingId={buildingId} />}
    <h3>{copyText('Cảnh báo gần đây')}</h3>
    <State state={alerts} />
    {alerts.data && <Records items={alerts.data.items} empty="Tòa nhà này chưa có cảnh báo tiền điện, nước.">{alert => <>
      <AlertSummary alert={alert} />
      <button type="button" className="button-secondary" onClick={() => onOpenAlert(alert.id)}>
        {copyText('Đối chiếu hóa đơn')}
      </button>
    </>}</Records>}
  </Page>;
}

export function UtilityBillAlertDetail({ client, id, onBack, onOpenInvoice }) {
  const state = usePortalData(client, `${path}/${id}`);
  const alert = state.data;
  const unit = alert?.commodity === 'WATER' ? 'm³' : 'kWh';
  const format = new Intl.NumberFormat(messageLocale(), { maximumFractionDigits: 4 });
  return <Page title="Đối chiếu cảnh báo tiền điện, nước" heading="h2"
    description="Mức tham chiếu dùng trung vị từ các kỳ tương đương của căn hộ.">
    <button type="button" className="button-secondary" onClick={onBack}>{copyText('Quay lại cảnh báo')}</button>
    <State state={state} />
    {alert && <article className="surface portal-record">
      <AlertSummary alert={alert} />
      <p>{phrase('Đã so sánh {0} kỳ.', alert.compared_periods)} {copyText(driverLabels[alert.driver])}</p>
      {alert.quantity != null && <p>{phrase('Sản lượng kỳ này {0} {2} · Tham chiếu {1} {2}',
        format.format(alert.quantity), format.format(alert.reference_quantity), unit)}</p>}
      {alert.unit_rate_vnd != null && <p>{phrase('Đơn giá kỳ này {0}/{2} · Tham chiếu {1}/{2}',
        money(alert.unit_rate_vnd), money(alert.reference_unit_rate_vnd), unit)}</p>}
      <h3>{copyText('Hóa đơn kỳ này')}</h3>
      <ul>
        {alert.invoices.map(invoice => <li key={invoice.id}>
          <button type="button" className="button-text" onClick={() => onOpenInvoice(invoice.id)}>{invoice.number}</button>
        </li>)}
      </ul>
    </article>}
  </Page>;
}
