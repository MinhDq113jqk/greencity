import React, { useState } from 'react';
import { BarChart3 } from 'lucide-react';
import { message as copyText, phrase } from '../../preferences/messages.js';

const colors = ['var(--accent-emerald)', 'var(--accent-sky)', 'var(--accent-amber)', 'var(--accent-violet)'];
const shortDate = date => date.slice(5).split('-').reverse().join('/');
const sum = (days, key) => days.reduce((total, day) => total + (day.counts[key] ?? 0), 0);

export function OverviewProductivity({ outcomes, days, previous, period, onPeriodChange, loading }) {
  const [selectedGroup, setSelectedGroup] = useState(null);
  const categories = Object.entries(outcomes);
  const chartCategories = selectedGroup ? categories.filter(([key]) => key === selectedGroup) : categories;
  const summaries = categories.map(([key, label], index) => ({
    key, label, color: colors[index], total: sum(days, key), previous: previous?.[key],
  }));
  const total = summaries.reduce((value, item) => value + item.total, 0);
  const previousTotal = previous && summaries.reduce((value, item) => value + (item.previous ?? 0), 0);
  const groupDays = days.length === 30 ? 5 : days.length === 14 ? 2 : 1;
  const buckets = [];
  for (let index = 0; index < days.length; index += groupDays) {
    const segment = days.slice(index, index + groupDays);
    const counts = chartCategories.map(([key]) => sum(segment, key));
    const date = shortDate(segment[0].date);
    const label = groupDays === 1 ? date : `${date}–${shortDate(segment.at(-1).date)}`;
    buckets.push({ label, counts, total: counts.reduce((value, count) => value + count, 0) });
  }
  const scale = Math.max(1, ...buckets.map(bucket => bucket.total));
  const range = phrase('Kỳ thống kê · {0}–{1} · Giờ Việt Nam (GMT+7)', shortDate(days[0].date), shortDate(days.at(-1).date));
  const change = previousTotal == null ? null : total - previousTotal;
  return <section className="surface overview-productivity" aria-labelledby="overview-productivity-heading" aria-busy={loading}>
    <div className="overview-section-heading overview-productivity-heading">
      <div>
        <h2 id="overview-productivity-heading" tabIndex={-1}><BarChart3 size={20} aria-hidden="true" />{copyText('Năng suất cá nhân')}</h2>
        <p>{range}</p>
      </div>
      <label className="overview-field">{copyText('Khoảng thời gian')}
        <select value={period} onChange={event => onPeriodChange(Number(event.target.value))}>
          {[7, 14, 30].map(value => <option value={value} key={value}>{phrase('{0} ngày gần nhất', value)}</option>)}
        </select>
      </label>
    </div>
    {loading && <p role="status" className="overview-muted">{copyText('Đang cập nhật biểu đồ…')}</p>}
    <div className="overview-productivity-overall">
      <p className="overview-productivity-total"><strong>{total}</strong> {copyText('kết quả được ghi nhận')}</p>
      {change !== null && <span className="overview-productivity-comparison">
        {change === 0 ? copyText('Bằng kỳ trước')
          : phrase('{0} kết quả so với cùng khoảng thời gian trước', change > 0 ? `+${change}` : change)}
      </span>}
    </div>
    <p className="overview-muted overview-chart-note">
      {copyText('Thống kê theo từng loại thao tác cá nhân bên dưới để tự theo dõi khối lượng; không thay thế chỉ số đúng hạn hay chất lượng xử lý.')}
    </p>
    <ul className="overview-outcomes" aria-label={copyText('Lọc biểu đồ theo nhóm kết quả')}>
      {summaries.map(item => <li key={item.key}>
        <button type="button" aria-pressed={selectedGroup === item.key} onClick={() => setSelectedGroup(selectedGroup === item.key ? null : item.key)}>
          <span className="overview-outcome-label"><span className="overview-legend-marker" style={{ backgroundColor: item.color }} aria-hidden="true" />{copyText(item.label)}</span>
          <strong>{item.total}</strong>
          {item.previous != null && <span className="overview-muted">{phrase('Kỳ trước {0}', item.previous)}</span>}
        </button>
      </li>)}
    </ul>
    {total === 0 && <p className="overview-muted">{copyText('Tài khoản của bạn chưa có kết quả trong khoảng thời gian này.')}</p>}
    <div className="overview-chart" style={{ '--overview-columns': buckets.length }} aria-hidden="true">
      {buckets.map(bucket => <div className="overview-chart-day" key={bucket.label}>
        <div className="overview-chart-track">
          <div className="overview-chart-stack" style={{ height: `${100 * bucket.total / scale}%` }}>
            <span className="overview-bar-value">{bucket.total}</span>
            {chartCategories.map(([key], index) => bucket.counts[index] > 0 && <span className="overview-chart-segment"
              key={key} style={{ flexGrow: bucket.counts[index], backgroundColor: summaries.find(item => item.key === key).color }} />)}
          </div>
        </div>
        <span>{bucket.label}</span>
      </div>)}
    </div>
    <details className="overview-chart-details">
      <summary>{copyText('Xem số liệu theo ngày')}</summary>
      <table>
        <thead><tr><th scope="col">{copyText('Ngày')}</th><th scope="col">{copyText('Kết quả')}</th></tr></thead>
        <tbody>{days.map(day => <tr key={day.date}><th scope="row">{shortDate(day.date)}</th><td>
          <ul>{chartCategories.map(([key, label]) => <li key={key}>{copyText(label)}: {day.counts[key] ?? 0}</li>)}</ul>
        </td></tr>)}</tbody>
      </table>
    </details>
    <p className="overview-muted overview-chart-note">{copyText('Mỗi hồ sơ được tính một lần trong từng nhóm, vào ngày xử lý gần nhất. Kỳ trước được tính đến cùng giờ của ngày cuối kỳ.')}</p>
  </section>;
}
