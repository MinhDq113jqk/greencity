import React, { useEffect, useRef, useState } from 'react';
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { codeLabel, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { State, usePortalCommand, usePortalData } from './PortalPanels';
import './staff-calendar.css';

const zone = 'Asia/Ho_Chi_Minh';
const minute = 60_000;
const dayMs = 1440 * minute;
const source = '/operations/my-schedule';
const types = {
  PERSONAL: 'Việc tự xếp', ROSTER: 'Ca làm việc', CLEANING: 'Ca vệ sinh', SECURITY: 'Ca trực an ninh',
  TRAINING: 'Đào tạo', WORK_ORDER: 'Phiếu giao việc', SERVICE_REQUEST: 'Yêu cầu dịch vụ',
  REPAIR_APPOINTMENT: 'Hẹn sửa chữa căn hộ',
};

function localInput(value) {
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: zone, year: 'numeric', month: '2-digit', day: '2-digit',
    hour: '2-digit', minute: '2-digit', hourCycle: 'h23',
  }).formatToParts(new Date(value));
  const fields = Object.fromEntries(parts.map(({ type, value: part }) => [type, part]));
  return `${fields.year}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}`;
}

const atMidnight = day => Date.parse(`${day}T00:00:00+07:00`);
const shiftDay = (day, amount) => localInput(atMidnight(day) + dayMs * amount).slice(0, 10);
const mondayOf = day => shiftDay(day, -((new Date(`${day}T00:00:00Z`).getUTCDay() + 6) % 7));
const dateText = (value, options) => new Intl.DateTimeFormat(messageLocale(), { timeZone: zone, ...options }).format(new Date(value));
const clock = value => localInput(value).slice(11);
const clockMinute = value => `${String(Math.floor(value / 60)).padStart(2, '0')}:${String(value % 60).padStart(2, '0')}`;
const statusText = status => status === 'WAITING_ACK' ? copyText('Chờ tiếp nhận') : codeLabel(status);
const isShift = item => ['ROSTER', 'SECURITY', 'CLEANING'].includes(item.kind);

function durationText(amount) {
  const minutes = Math.round(amount);
  const hours = Math.floor(minutes / 60);
  const remainder = minutes % 60;
  if (!hours) return phrase('{0} phút', minutes);
  return remainder ? phrase('{0} giờ {1} phút', hours, remainder) : phrase('{0} giờ', hours);
}

function layoutDay(items, day) {
  const midnight = atMidnight(day);
  const nextDay = midnight + dayMs;
  const blocks = [];
  for (const item of items) {
    const start = Date.parse(item.starts_at);
    const end = item.ends_at ? Date.parse(item.ends_at) : start;
    if (start >= nextDay || (item.ends_at ? end <= midnight : end < midnight)) continue;
    const from = (Math.max(start, midnight) - midnight) / minute;
    const to = (Math.min(end, nextDay) - midnight) / minute;
    blocks.push({ item, from, to, layoutEnd: Math.max(to, from + 45), overlap: false });
  }
  blocks.sort((a, b) => a.from - b.from || b.to - a.to);
  let group = [];
  let lanes = [];
  function finishGroup() {
    for (const block of group) block.laneCount = lanes.length;
    group = [];
    lanes = [];
  }
  for (const block of blocks.filter(({ item }) => !isShift(item))) {
    if (lanes.every(end => end <= block.from)) finishGroup();
    let lane = lanes.findIndex(end => end <= block.from);
    if (lane === -1) lane = lanes.length;
    block.lane = lane;
    for (const other of group) {
      if (other.to > block.from) block.overlap = other.overlap = true;
    }
    lanes[lane] = block.layoutEnd;
    group.push(block);
  }
  finishGroup();
  return blocks;
}

function blockTime({ item, from, to }) {
  const start = clockMinute(Math.floor(from));
  return item.ends_at ? `${start}–${clockMinute(Math.floor(to))}` : start;
}

function CalendarBoard({ week, day, today, items, onDayChange, onOpen }) {
  const dates = Array.from({ length: 7 }, (_, index) => shiftDay(week, index));
  const columns = dates.map(date => {
    const blocks = layoutDay(items, date);
    return { day: date, shifts: blocks.filter(({ item }) => isShift(item)),
      work: blocks.filter(({ item }) => !isShift(item)) };
  });
  const blocks = columns.flatMap(column => [...column.shifts, ...column.work]);
  const start = Math.min(360, ...blocks.map(block => Math.floor(block.from / 60) * 60));
  const end = Math.min(1440, Math.max(1320, ...blocks.map(block => Math.ceil(block.layoutEnd / 60) * 60)));
  const hours = (end - start) / 60;
  const height = { '--schedule-hours': hours };

  return <div className="staff-calendar-board">
    <div className="staff-calendar-days" role="group" aria-label={copyText('Chọn ngày trong tuần')}>
      <span className="staff-calendar-zone">{copyText('Giờ Việt Nam')}</span>
      {dates.map(date => <button key={date} type="button" aria-pressed={date === day}
        aria-current={date === today ? 'date' : undefined}
        aria-label={dateText(atMidnight(date), { dateStyle: 'full' })}
        onClick={() => onDayChange(date)}>
        <span>{dateText(atMidnight(date), { weekday: 'short' })}</span>
        <strong>{date.slice(8)}</strong>
      </button>)}
    </div>
    {blocks.some(({ item }) => isShift(item)) && <div className="staff-calendar-shifts" role="group"
      aria-label={copyText('Ca làm việc')}>
      <span className="staff-calendar-shift-label">{copyText('Ca làm việc')}</span>
      {columns.map(column => <div key={column.day} className={`staff-calendar-shift-day${column.day === day ? ' is-selected' : ''}`}>
        {column.shifts.map(block => <button type="button" key={block.item.id}
          onClick={event => onOpen(block.item, column.day, event.currentTarget)}>
          <strong>{block.item.title}</strong><span>{blockTime(block)}</span>
        </button>)}
      </div>)}
    </div>}
    <div className="staff-calendar-scroll" tabIndex={0} role="region" aria-label={copyText('Lưới lịch tuần theo giờ')}>
      <div className="staff-calendar-grid" style={height}>
        <div className="staff-calendar-axis" aria-hidden="true">
          {Array.from({ length: hours }, (_, index) => <span key={index}>{clockMinute(start + index * 60)}</span>)}
        </div>
        {columns.map(column => <div key={column.day}
          className={`staff-calendar-column${column.day === day ? ' is-selected' : ''}`}
          role="group" aria-label={dateText(atMidnight(column.day), { dateStyle: 'full' })}>
          {column.shifts.map(({ item, from, to }) => <div key={item.id} className="staff-calendar-shift-window"
            aria-hidden="true" style={{ '--entry-top': `${100 * (from - start) / (end - start)}%`,
              '--entry-height': `${100 * (to - from) / (end - start)}%` }} />)}
          {column.work.map(block => {
            const { item, from, layoutEnd, lane, laneCount, overlap } = block;
            const displayTo = Math.min(end, layoutEnd);
            const range = blockTime(block);
            const accessibleName = [item.title, range, copyText(types[item.kind]),
              overlap ? copyText('Trùng giờ') : ''].filter(Boolean).join(' · ');
            const position = {
              '--entry-top': `${100 * (from - start) / (end - start)}%`,
              '--entry-height': `${100 * (displayTo - from) / (end - start)}%`,
              '--entry-left': `${100 * lane / laneCount}%`,
              '--entry-width': `${100 / laneCount}%`,
            };
            return <button type="button" key={item.id} className={`staff-calendar-block kind-${item.kind.toLowerCase()}`}
              style={position} title={accessibleName} aria-label={accessibleName}
              onClick={event => onOpen(item, column.day, event.currentTarget)}>
              <strong>{item.title}</strong>
              <span>{range}</span>
              {overlap && <span className="staff-calendar-clash">{copyText('Trùng giờ')}</span>}
            </button>;
          })}
        </div>)}
      </div>
    </div>
    {blocks.length === 0 && <p className="staff-calendar-empty">{copyText('Tuần này chưa có lịch.')}</p>}
    {blocks.length > 0 && !columns.some(column => column.day === day && (column.shifts.length || column.work.length)) &&
      <p className="staff-calendar-empty staff-calendar-mobile">{copyText('Ngày này chưa có lịch.')}</p>}
  </div>;
}

function CalendarEntryEditor({ client, item, day, onClose, onSaved }) {
  const command = usePortalCommand(client);
  const [values, setValues] = useState(() => item ? {
    title: item.title, starts: localInput(item.starts_at), ends: localInput(item.ends_at),
  } : { title: '', starts: `${day}T09:00`, ends: `${day}T10:00` });
  const [error, setError] = useState('');
  const [removing, setRemoving] = useState(false);
  const change = key => event => {
    const value = event.target.value;
    setValues(current => ({ ...current, [key]: value }));
  };

  async function save(event) {
    event.preventDefault();
    if (values.ends <= values.starts) {
      setError('Giờ kết thúc phải sau giờ bắt đầu.');
      return;
    }
    setError('');
    const payload = { title: values.title, starts_at: `${values.starts}:00+07:00`, ends_at: `${values.ends}:00+07:00` };
    const result = item
      ? await command.run(`${source}/entries/${item.id}/edit`, { ...payload, expected_version: item.version })
      : await command.run(`${source}/entries`, payload);
    if (result) onSaved(localInput(result.starts_at).slice(0, 10), 'Đã lưu lịch.');
  }

  async function cancelEntry() {
    const result = await command.run(`${source}/entries/${item.id}/cancel`, { expected_version: item.version });
    if (result) onSaved(day, 'Đã bỏ khỏi lịch.');
  }

  return <form className="staff-calendar-editor" onSubmit={save}>
    <div className="staff-calendar-form">
      <label>{copyText('Tên công việc')}<input required maxLength={200} value={values.title} onChange={change('title')} autoFocus /></label>
      <label>{copyText('Bắt đầu')}<input type="datetime-local" required value={values.starts} onChange={change('starts')} /></label>
      <label>{copyText('Kết thúc')}<input type="datetime-local" required value={values.ends} onChange={change('ends')} /></label>
    </div>
    {error && <p role="alert" className="portal-error">{copyText(error)}</p>}
    <State state={command} />
    <div className="staff-calendar-actions">
      <button type="submit" className="button-primary" disabled={command.busy}>{copyText('Lưu lịch')}</button>
      <button type="button" className="button-secondary" onClick={onClose} disabled={command.busy}>{copyText('Đóng')}</button>
      {item && !removing && <button type="button" className="button-text" disabled={command.busy}
        onClick={() => setRemoving(true)}>{copyText('Bỏ khỏi lịch')}</button>}
      {removing && <button type="button" className="button-secondary" disabled={command.busy}
        onClick={cancelEntry}>{copyText('Xác nhận bỏ khỏi lịch')}</button>}
    </div>
  </form>;
}

export function StaffCalendar({ client, onOpenWorkOrder, onOpenRequest, workRevision = 0 }) {
  const today = localInput(new Date()).slice(0, 10);
  const [day, setDay] = useState(today);
  const [selected, setSelected] = useState(null);
  const [editor, setEditor] = useState(false);
  const [notice, setNotice] = useState('');
  const detailRef = useRef(null);
  const returnFocus = useRef(null);
  const addButton = useRef(null);
  const week = mondayOf(day);
  const state = usePortalData(client, source, { day: week });
  const previousRevision = useRef(workRevision);
  useEffect(() => {
    if (previousRevision.current === workRevision) return;
    previousRevision.current = workRevision;
    state.refresh();
  }, [workRevision, state.refresh]);
  const items = state.data?.items || [];
  const unscheduled = state.data?.unscheduled || [];
  const rangeStart = dateText(atMidnight(week), { day: 'numeric', month: 'numeric' });
  const rangeEnd = dateText(atMidnight(shiftDay(week, 6)), { day: 'numeric', month: 'numeric', year: 'numeric' });

  useEffect(() => {
    if (selected && !editor) detailRef.current?.focus();
  }, [selected, editor]);

  const close = () => { setSelected(null); setEditor(false); setNotice(''); };
  const dismiss = () => { close(); returnFocus.current?.focus(); };
  const changeDay = next => { close(); setDay(next); };
  const show = (item, date, trigger) => {
    returnFocus.current = trigger;
    setDay(date); setSelected(item); setEditor(false); setNotice('');
  };
  const save = (date, message) => {
    changeDay(date); setNotice(message); state.refresh(); addButton.current?.focus();
  };
  const appointmentTime = selected?.starts_at && dateText(selected.starts_at, { dateStyle: 'short', timeStyle: 'short' });
  const endTime = selected?.ends_at && dateText(selected.ends_at, { dateStyle: 'short', timeStyle: 'short' });

  return <section className="staff-calendar surface" aria-label={copyText('Lịch cá nhân')}>
    <header className="staff-calendar-header">
      <div><h2><CalendarDays size={22} aria-hidden="true" />{copyText('Lịch cá nhân')}</h2>
        <p>{phrase('Tuần {0} đến {1}', rangeStart, rangeEnd)}</p></div>
      <div className="staff-calendar-actions" role="group" aria-label={copyText('Điều hướng lịch')}>
        <button type="button" className="button-secondary" aria-label={copyText('Tuần trước')} onClick={() => changeDay(shiftDay(day, -7))}><ChevronLeft size={18} aria-hidden="true" /></button>
        <button type="button" className="button-secondary" onClick={() => changeDay(today)}>{copyText('Tuần này')}</button>
        <button type="button" className="button-secondary" aria-label={copyText('Tuần sau')} onClick={() => changeDay(shiftDay(day, 7))}><ChevronRight size={18} aria-hidden="true" /></button>
        <button type="button" className="button-primary" ref={addButton} onClick={() => {
          returnFocus.current = addButton.current;
          setSelected(null); setEditor(true); setNotice('');
        }}>
          <Plus size={18} aria-hidden="true" />{copyText('Thêm việc')}
        </button>
      </div>
    </header>
    {notice && <p role="status" className="staff-calendar-notice">{copyText(notice)}</p>}
    {editor && <CalendarEntryEditor key={selected?.id || day} client={client} item={selected} day={day} onClose={dismiss} onSaved={save} />}
    {selected && !editor && <section className="staff-calendar-detail">
      <h3 ref={detailRef} tabIndex={-1}>{selected.title}</h3>
      <p>{copyText(types[selected.kind])} · {statusText(selected.status)}</p>
      <p>{appointmentTime}{endTime && <> · {endTime} · {durationText((Date.parse(selected.ends_at) - Date.parse(selected.starts_at)) / minute)}</>}</p>
      <div className="staff-calendar-actions">
        {selected.kind === 'PERSONAL' && <button type="button" className="button-primary" onClick={() => setEditor(true)}>{copyText('Đổi giờ')}</button>}
        {selected.kind === 'REPAIR_APPOINTMENT' && selected.service_request_id && onOpenRequest && (
          <button type="button" className="button-primary" onClick={() => onOpenRequest({ recordId: selected.service_request_id, id: selected.code || selected.title })}>
            {copyText('Mở phản ánh')}
          </button>
        )}
        <button type="button" className="button-secondary" onClick={dismiss}>{copyText('Đóng')}</button>
      </div>
    </section>}
    <State state={state} />
    {state.data && <>
      <CalendarBoard week={week} day={day} today={today} items={items} onDayChange={changeDay} onOpen={show} />
      <section className="staff-calendar-backlog">
        <h3>{copyText('Việc chưa xếp giờ')}</h3>
        {unscheduled.length === 0 ? <p>{copyText('Không có việc chờ xếp giờ.')}</p> :
          <ul>{unscheduled.map(item => <li key={item.id}>
            <strong>{item.title}</strong>
            <span>{copyText(types[item.kind])} · {statusText(item.status)}</span>
            {item.due_at && <span>{phrase('Hạn xử lý {0}', dateText(item.due_at, { dateStyle: 'short', timeStyle: 'short' }))}</span>}
            {item.kind === 'WORK_ORDER' && item.status !== 'WAITING_ACK' && onOpenWorkOrder
              && <button type="button" className="button-text" onClick={() => onOpenWorkOrder(item.id)}>{copyText('Mở phiếu kỹ thuật')}</button>}
          </li>)}</ul>}
      </section>
    </>}
  </section>;
}
