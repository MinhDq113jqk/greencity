import React from 'react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { Badge, money, State, usePortalData } from './PortalPanels';

const vietnamDay = new Intl.DateTimeFormat('sv-SE', { timeZone: 'Asia/Ho_Chi_Minh', year: 'numeric', month: '2-digit', day: '2-digit' });

function formatDate(date) {
  return date.split('-').reverse().join('/');
}

function FeeRate({ version, periods }) {
  const period = periods.find(item => item.period_start <= version.effective_from && version.effective_from <= item.period_end);
  const unit = { kWh: 'kWh', m3: 'm³' }[version.tariff?.uom] || version.tariff?.uom;
  return <>{money(version.unit_rate_vnd)} / {unit}
    <small>{phrase('Từ ngày {0}', formatDate(version.effective_from))}{period && phrase(' · Kỳ {0}', period.period_key)}</small>
  </>;
}

function MeterRates({ commodity, policies, periods, today, onDraft }) {
  const rows = policies.flatMap(policy => {
    const versions = [...policy.versions]
      .sort((a, b) => a.effective_from.localeCompare(b.effective_from));
    const published = versions.filter(version => version.published_at);
    const current = published.findLast(version => version.effective_from <= today);
    const active = current && (!current.effective_to || current.effective_to >= today) ? current : null;
    const matches = version => version?.basis === 'SERVICE_UNIT' && version.tariff?.commodity === commodity;
    const upcoming = published.filter(version => version.effective_from > today && matches(version));
    const relevant = versions.filter(matches);
    if (!relevant.length) return [];
    return [{ policy, current: matches(active) ? active : null, upcoming,
      draft: relevant.findLast(version => !version.published_at), latest: relevant.at(-1) }];
  });
  return <section className="fee-rate-card">
    <h3>{copyText(commodity === 'ELECTRICITY' ? 'Giá điện' : 'Giá nước')}</h3>
    {rows.length === 0 ? <>
      <p>{copyText('Chưa thiết lập biểu phí cho tòa nhà này.')}</p>
      <button type="button" className="button-secondary" onClick={() => onDraft({ commodity })}>
        {copyText(commodity === 'ELECTRICITY' ? 'Tạo biểu phí điện' : 'Tạo biểu phí nước')}
      </button>
    </> : rows.map(({ policy, current, upcoming, draft, latest }) => <article key={policy.id} className="fee-rate-entry">
      <strong>{policy.name} · {policy.code}</strong>
      {policy.is_active === false && <p>{copyText('Chính sách ngừng áp dụng')}</p>}
      <dl>
        <div><dt>{copyText('Đang áp dụng')}</dt><dd>{current && policy.is_active !== false
          ? <FeeRate version={current} periods={periods} /> : copyText('Chưa có mức đang áp dụng')}</dd></div>
        <div><dt>{copyText('Sắp áp dụng')}</dt><dd>{upcoming.length && policy.is_active !== false
          ? upcoming.map(version => <div key={version.id}><FeeRate version={version} periods={periods} /></div>)
          : copyText('Chưa có mức đã công bố cho kỳ sau')}</dd></div>
        {draft && <div><dt>{copyText('Bản nháp')}</dt><dd><FeeRate version={draft} periods={periods} /></dd></div>}
      </dl>
      <button type="button" className="button-secondary" onClick={() => onDraft({ policyId: policy.id, draft, latest })}>
        {copyText(draft ? 'Mở bản nháp biểu phí' : 'Soạn phiên bản mới')}
      </button>
    </article>)}
  </section>;
}

export function FeeSettingsOverview({ client, buildingId, policies, periods, onDraft, onParking }) {
  const parking = usePortalData(client, '/resources', { kind: 'PARKING', building_id: buildingId });
  const today = vietnamDay.format(new Date());
  const currentParking = parking.data?.items?.filter(row => row.building_id === buildingId) || [];
  return <section className="surface fee-rate-overview" aria-labelledby="fee-rate-overview-title">
    <h2 id="fee-rate-overview-title">{copyText('Mức phí theo tòa nhà')}</h2>
    <div className="fee-rate-grid">
      {['ELECTRICITY', 'WATER'].map(commodity => <MeterRates key={commodity} commodity={commodity}
        policies={policies} periods={periods} today={today} onDraft={onDraft} />)}
      <section className="fee-rate-card">
        <h3>{copyText('Phí gửi xe')}</h3>
        <State state={parking} />
        {parking.data && currentParking.length === 0 && <p>{copyText('Chưa cấu hình bãi xe trong tòa này.')}</p>}
        {currentParking.map(row => <article className="fee-rate-entry" key={row.id}>
          <strong>{row.name}</strong>
          <dl><div><dt>{copyText('Mức phí đang cấu hình')}</dt>
            <dd>{money(row.fee_vnd)} / {copyText('xe mỗi tháng')} · <Badge status={row.status} /></dd></div></dl>
        </article>)}
        <p>{copyText('Mức này dùng khi đăng ký mới. Mức đã chốt cho xe đang gửi được quản lý theo hồ sơ xe.')}</p>
        <button type="button" className="button-secondary" onClick={onParking}>{copyText('Mở cấu hình gửi xe')}</button>
      </section>
    </div>
  </section>;
}
