import React, { useEffect, useRef, useState } from 'react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { Field, State } from './PortalPanels';

const FACTS = {
  sla_overdue: ['Phản ánh quá hạn', 'Rà soát phản ánh quá hạn và xác nhận người phụ trách.'],
  maintenance_due: ['Bảo trì đến hạn', 'Đối chiếu lịch bảo trì đến hạn và xác nhận kế hoạch xử lý.'],
  open_incidents: ['Sự cố an ninh đang mở', 'Kiểm tra tình trạng xử lý các sự cố an ninh đang mở.'],
  ar_debt: ['Dư nợ theo sổ công nợ', 'Đối chiếu số dư công nợ và các khoản cần theo dõi.'],
  weekly_cleaning_task_rework: ['Công việc Vệ sinh theo ca cần làm lại', 'Rà soát các công việc Vệ sinh theo ca phải làm lại trong tuần.'],
  weekly_cleaning_request_rework: ['Phản ánh chuyển Vệ sinh bị yêu cầu xử lý lại', 'Rà soát các phản ánh cư dân được yêu cầu Vệ sinh xử lý lại trong tuần.'],
  sla_overdue_rate: ['Tỷ lệ phản ánh quá hạn', 'Đối chiếu tỷ lệ quá hạn trong số phản ánh đang mở.'],
  weekly_request_increase: ['Nhóm phản ánh tăng nhiều nhất', 'Kiểm tra nguyên nhân khiến nhóm phản ánh tăng trong tuần.'],
  weekly_debt_recovery: ['Tỷ lệ thu hồi công nợ', 'Đối chiếu khoản đã thu với tổng công nợ cần thu.'],
  weekly_high_incidents: ['Sự cố an ninh mức cao hoặc khẩn cấp', 'Rà soát sự cố an ninh mức cao hoặc khẩn cấp phát sinh trong tuần.'],
};
const isWeeklyCleaning = metric => metric === 'weekly_cleaning_task_rework' || metric === 'weekly_cleaning_request_rework';
const hasTwoSources = metric => isWeeklyCleaning(metric) || metric.startsWith('weekly_') || metric === 'sla_overdue_rate';

const formatTime = value => new Intl.DateTimeFormat(messageLocale(), {
  dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
}).format(new Date(value));
const formatValue = (value, metric) => {
  if (value === '—') return value;
  if (['sla_overdue_rate', 'weekly_debt_recovery'].includes(metric)) {
    return new Intl.NumberFormat(messageLocale(), { style: 'percent', maximumFractionDigits: 2 }).format(Number(value) / 10000);
  }
  const number = new Intl.NumberFormat(messageLocale()).format(BigInt(value));
  return metric === 'ar_debt' ? phrase('{0} đồng', number) : number;
};

export function ExecutiveBriefPanel({ client, onOpenSource, optionsRevision, externalBuildingId = '' }) {
  const [optionsState, setOptionsState] = useState({ loading: true });
  const [optionsRetry, setOptionsRetry] = useState(0);
  const [buildingSelection, setBuilding] = useState('');
  const [weekSelection, setWeek] = useState('');
  const [report, setReport] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const pending = useRef(null);

  useEffect(() => {
    if (externalBuildingId) {
      pending.current?.abort();
      pending.current = null;
      setBusy(false);
      setReport(null);
      setError(null);
      setBuilding(externalBuildingId);
    }
  }, [externalBuildingId]);

  useEffect(() => {
    const controller = new AbortController();
    setOptionsState(previous => ({ options: previous.client === client ? previous.options : undefined, client, loading: true }));
    client.getExecutiveBriefOptions({ signal: controller.signal }).then(options => {
      if (!controller.signal.aborted) setOptionsState({ client, options });
    }).catch(error => {
      if (!controller.signal.aborted) setOptionsState({ client, error });
    });
    return () => controller.abort();
  }, [client, optionsRetry, optionsRevision]);

  useEffect(() => {
    setReport(null);
    setError(null);
    setBusy(false);
    return () => {
      pending.current?.abort();
      pending.current = null;
    };
  }, [client]);

  const options = optionsState.client === client ? optionsState.options : undefined;
  if (options?.enabled === false) return null;
  if (!options) return <section className="surface portal-form" aria-labelledby="executive-brief-heading">
    <h2 id="executive-brief-heading">{copyText('Bản tin điều hành tuần')}</h2>
    <State state={{
      loading: optionsState.loading,
      error: optionsState.error,
      refresh: () => setOptionsRetry(value => value + 1),
    }} />
  </section>;
  const buildingId = options.buildings.some(item => item.id === buildingSelection)
    ? buildingSelection : options.buildings[0]?.id || '';
  const weekStart = weekSelection || options.current_week_start;
  const clear = () => {
    pending.current?.abort();
    pending.current = null;
    setBusy(false);
    setReport(null);
    setError(null);
  };
  const generate = async event => {
    event.preventDefault();
    if (pending.current || !buildingId) return;
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError(null);
    setReport(null);
    try {
      const result = await client.generateExecutiveBrief({ buildingId, weekStart, signal: controller.signal });
      if (!controller.signal.aborted) setReport(result);
    } catch (failure) {
      if (!controller.signal.aborted) setError(failure);
    } finally {
      if (pending.current === controller) {
        pending.current = null;
        setBusy(false);
      }
    }
  };

  return <section className="surface portal-form" aria-labelledby="executive-brief-heading">
    <h2 id="executive-brief-heading">{copyText('Bản tin điều hành tuần')}</h2>
    <p className="helper-text">
      {externalBuildingId
        ? copyText('Đang đồng bộ phạm vi tòa nhà với Bảng điều hành phía trên · Giờ Việt Nam (GMT+7).')
        : copyText('Bản tin tuần đối chiếu theo từng tòa nhà (Giờ Việt Nam · GMT+7); 5 thẻ phía trên hiện tính toàn khu đô thị.')}
    </p>
    <form onSubmit={generate}>
      <div className="portal-grid">
        <Field label={copyText('Tòa nhà của bản tin')}>
          <select value={buildingId} onChange={event => { setBuilding(event.target.value); clear(); }} required>
            {!options.buildings.length && <option value="">{copyText('Chưa có tòa nhà được cấp quyền')}</option>}
            {options.buildings.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
          </select>
        </Field>
        <Field label={copyText('Thứ Hai bắt đầu tuần')} type="date" required value={weekStart}
          max={options.current_week_start} min="0001-01-08" step="7"
          onChange={event => { setWeek(event.target.value); clear(); }} />
      </div>
      <button type="submit" className="button-primary" disabled={!buildingId || busy}>
        {copyText('Tạo bản tin tuần')}
      </button>
    </form>
    <State state={{ loading: busy, error }} />
    {report && report.building.id === buildingId && <div className="portal-detail" aria-live="polite">
      <h3>{report.building.name} · {report.week_start} – {report.week_end}</h3>
      <p>{phrase('Số liệu đến {0} · Mốc so sánh {1}', formatTime(report.as_of), formatTime(report.previous_as_of))}</p>
      {report.facts.some(fact => isWeeklyCleaning(fact.metric)) &&
        <p>{copyText('Hai chỉ số Vệ sinh đếm từ đầu mỗi tuần đến mốc tương ứng.')}</p>}
      <div className="table-wrapper"><table className="data-table">
        <thead><tr><th scope="col">{copyText('Chỉ số')}</th><th scope="col">{copyText('Tại mốc tuần đã chọn')}</th>
          <th scope="col">{copyText('Cùng mốc tuần trước')}</th><th scope="col">{copyText('Bản ghi nguồn')}</th></tr></thead>
        <tbody>{report.facts.map(fact => {
          const baseTitle = copyText(FACTS[fact.metric][0]);
          const title = fact.category_name ? phrase('{0} · {1}', baseTitle, fact.category_name) : baseTitle;
          const weekly = hasTwoSources(fact.metric);
          const showSources = fact.metric !== 'weekly_request_increase' || Boolean(fact.category_id);
          const openSource = (asOf, label) => onOpenSource(fact.metric, {
            asOf, buildingId: report.building.id, buildingName: report.building.name, categoryId: fact.category_id,
            title: label ? phrase('{0} · {1}', title, label) : title,
          });
          return <tr key={fact.metric}>
            <th scope="row">{title}{!showSources && <p>{copyText('Không có nhóm tăng trong kỳ so sánh.')}</p>}</th>
            <td>{formatValue(fact.current, fact.metric)}</td>
            <td>{formatValue(fact.previous, fact.metric)}</td>
            <td>{showSources && <>
              <button type="button" className="button-text"
                onClick={() => openSource(report.as_of, weekly ? copyText('Tuần đã chọn') : '')}
                aria-label={weekly ? phrase('Xem nguồn tuần đã chọn của {0}', title) : phrase('Xem nguồn: {0}', title)}>
                {copyText(weekly ? 'Tuần đã chọn' : 'Xem nguồn')}
              </button>
              {weekly && <button type="button" className="button-text"
                onClick={() => openSource(report.previous_as_of, copyText('Tuần trước'))}
                aria-label={phrase('Xem nguồn tuần trước của {0}', title)}>{copyText('Tuần trước')}</button>}
            </>}</td>
          </tr>;
        })}</tbody>
      </table></div>
      {report.mode === 'NO_OPEN_ITEMS' ? <p>{copyText('Chưa có chỉ số cần ưu tiên theo quy tắc vận hành.')}</p> : <>
        <h4>{copyText('Việc cần ưu tiên')}</h4>
        {report.mode === 'RULES' && <p>{copyText('Thứ tự ưu tiên được tạo theo quy tắc vận hành.')}</p>}
        <ol>{report.priorities.map(metric => <li key={metric}>{copyText(FACTS[metric][1])}</li>)}</ol>
      </>}
    </div>}
  </section>;
}
