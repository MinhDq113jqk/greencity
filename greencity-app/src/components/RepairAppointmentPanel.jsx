import React, { useCallback, useEffect, useRef, useState } from 'react';
import { CalendarCheck2, CalendarClock, CheckCircle2, Clock, LoaderCircle, RefreshCw, XCircle } from 'lucide-react';
import { errorMessage, message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import './RepairAppointmentPanel.css';

const VN_TIME_ZONE = 'Asia/Ho_Chi_Minh';

export const APPOINTMENT_STATUS_LABELS = {
  PROPOSED: 'Chờ cư dân xác nhận',
  RESCHEDULE_REQUESTED: 'Cư dân đề nghị đổi giờ',
  CONFIRMED: 'Đã xác nhận lịch hẹn',
  CANCELLED: 'Lịch hẹn đã hủy',
};

const RESIDENT_APPOINTMENT_STATUS_LABELS = {
  PROPOSED: 'Chờ bạn xác nhận',
  RESCHEDULE_REQUESTED: 'Đang chờ Ban quản lý đổi giờ',
  CONFIRMED: 'Đã xác nhận lịch hẹn',
  CANCELLED: 'Lịch hẹn đã hủy',
};

const APPOINTMENT_STATUS_TONES = {
  PROPOSED: 'amber',
  RESCHEDULE_REQUESTED: 'blue',
  CONFIRMED: 'emerald',
  CANCELLED: 'rose',
};

function vnParts(value) {
  const date = new Date(value);
  if (Number.isNaN(date.valueOf())) return null;
  const parts = new Intl.DateTimeFormat('en-GB', {
    timeZone: VN_TIME_ZONE,
    year: 'numeric',
    month: '2-digit',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
    hourCycle: 'h23',
  }).formatToParts(date);
  return Object.fromEntries(parts.map(({ type, value: part }) => [type, part]));
}

export function vnDateInput(value) {
  const parts = vnParts(value);
  return parts ? `${parts.year}-${parts.month}-${parts.day}` : '';
}

export function vnTimeInput(value) {
  const parts = vnParts(value);
  return parts ? `${parts.hour}:${parts.minute}` : '';
}

export function formatAppointmentWindow(startsAt, endsAt) {
  const start = vnParts(startsAt);
  const end = vnParts(endsAt);
  if (!start || !end) return '—';
  const sameDay = start.year === end.year && start.month === end.month && start.day === end.day;
  if (sameDay) {
    return `${start.hour}:${start.minute}–${end.hour}:${end.minute} · ${start.day}/${start.month}/${start.year}`;
  }
  return `${start.hour}:${start.minute} ${start.day}/${start.month}/${start.year} – ${end.hour}:${end.minute} ${end.day}/${end.month}/${end.year}`;
}

export function formatAppointmentShortTime(startsAt, endsAt) {
  const start = vnParts(startsAt);
  const end = vnParts(endsAt);
  if (!start || !end) return '—';
  return `${start.hour}:${start.minute}–${end.hour}:${end.minute}`;
}

function defaultTomorrowVn() {
  const now = new Date();
  const next = new Date(now.getTime() + 24 * 60 * 60 * 1000);
  return vnDateInput(next);
}

function toVnIso(day, hhmm) {
  if (!day || !hhmm) return '';
  return `${day}T${hhmm}:00+07:00`;
}

function makeKey(prefix) {
  if (globalThis.crypto?.randomUUID) return `${prefix}-${globalThis.crypto.randomUUID()}`;
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function appointmentErrorText(error) {
  if (!error) return '';
  if (messageLocale() === 'vi-VN' && typeof error?.message === 'string' && error.message.trim()
    && (String(error?.code || '').startsWith('ERR-APPOINTMENT-') || error?.code === 'ERR-STATE-TRANSITION')) {
    return error.message;
  }
  return errorMessage(error);
}

export function StaffRepairAppointmentPanel({
  client,
  request,
  workOrders = [],
  canManage = false,
  onUpdated,
  sectionRef,
}) {
  const appointment = request?.repair_appointment || null;
  const primaryOrder = workOrders.find(order => !['CANCELLED', 'CLOSED'].includes(order.status)) || null;
  const closedRequest = ['CLOSED', 'CANCELLED'].includes(request?.status);
  const editable = Boolean(canManage && !closedRequest && request?.unit_id && request?.link_type !== 'DUPLICATE');

  const initialDay = appointment?.resident_requested_starts_at
    ? vnDateInput(appointment.resident_requested_starts_at)
    : appointment?.starts_at
      ? vnDateInput(appointment.starts_at)
      : defaultTomorrowVn();
  const initialStaffId = appointment?.assigned_staff_id || primaryOrder?.assigned_to_id || '';
  const initialStart = appointment?.starts_at ? vnTimeInput(appointment.starts_at) : '09:00';
  const initialEnd = appointment?.ends_at ? vnTimeInput(appointment.ends_at) : '10:00';

  const [showForm, setShowForm] = useState(!appointment || appointment.status === 'RESCHEDULE_REQUESTED');
  const [day, setDay] = useState(initialDay);
  const [staffId, setStaffId] = useState(initialStaffId);
  const [startTime, setStartTime] = useState(initialStart);
  const [endTime, setEndTime] = useState(initialEnd);
  const [note, setNote] = useState(appointment?.staff_note || '');
  const [cancelReason, setCancelReason] = useState('');
  const [availability, setAvailability] = useState({ data: null, loading: false, error: null });
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [feedback, setFeedback] = useState('');
  const intentRef = useRef({ key: '', fingerprint: '' });
  const availAbort = useRef(null);
  const autoSelectedSchedule = useRef(null);

  useEffect(() => {
    setShowForm(!appointment || appointment.status === 'RESCHEDULE_REQUESTED');
    if (appointment) {
      setStaffId(appointment.assigned_staff_id || primaryOrder?.assigned_to_id || '');
      if (appointment.status === 'RESCHEDULE_REQUESTED' && appointment.resident_requested_starts_at && appointment.resident_requested_ends_at) {
        setDay(vnDateInput(appointment.resident_requested_starts_at));
        setStartTime(vnTimeInput(appointment.resident_requested_starts_at));
        setEndTime(vnTimeInput(appointment.resident_requested_ends_at));
      } else {
        setDay(vnDateInput(appointment.starts_at));
        setStartTime(vnTimeInput(appointment.starts_at));
        setEndTime(vnTimeInput(appointment.ends_at));
      }
      setNote(appointment.staff_note || '');
    } else if (primaryOrder?.assigned_to_id) {
      setStaffId(current => current || primaryOrder.assigned_to_id);
    }
  }, [appointment?.id, appointment?.version, appointment?.status, primaryOrder?.assigned_to_id]);

  const loadAvailability = useCallback(async (targetDay, targetStaffId) => {
    if (!editable || !targetDay || !client?.getServiceRequestAppointmentAvailability) return;
    availAbort.current?.abort();
    const controller = new AbortController();
    availAbort.current = controller;
    setAvailability(prev => ({ ...prev, loading: true, error: null }));
    try {
      const data = await client.getServiceRequestAppointmentAvailability(request.id, {
        day: targetDay,
        staffId: targetStaffId || undefined,
        signal: controller.signal,
      });
      if (controller.signal.aborted) return;
      setAvailability({ data, loading: false, error: null });
      if (!targetStaffId && data.staff_id) {
        autoSelectedSchedule.current = { requestId: request.id, day: targetDay, staffId: data.staff_id };
        setStaffId(data.staff_id);
      }
    } catch (caught) {
      if (!controller.signal.aborted && caught?.name !== 'AbortError') {
        setAvailability(prev => ({ ...prev, loading: false, error: caught }));
      }
    }
  }, [client, editable, request?.id]);

  useEffect(() => {
    const resolved = autoSelectedSchedule.current;
    autoSelectedSchedule.current = null;
    if (!showForm || !editable) return undefined;
    if (!resolved || resolved.requestId !== request.id || resolved.day !== day || resolved.staffId !== staffId) {
      loadAvailability(day, staffId);
    }
    return () => availAbort.current?.abort();
  }, [day, editable, loadAvailability, request?.id, showForm, staffId]);

  if (!request?.unit_id || request?.link_type === 'DUPLICATE') return null;

  const keyFor = (action, payload) => {
    const fingerprint = `${action}:${JSON.stringify(payload)}`;
    if (intentRef.current.fingerprint !== fingerprint) {
      intentRef.current = { fingerprint, key: makeKey(`appt-${action}`) };
    }
    return intentRef.current.key;
  };

  const applySuggestedSlot = slot => {
    setStartTime(vnTimeInput(slot.starts_at));
    setEndTime(vnTimeInput(slot.ends_at));
    setError(null);
  };

  const applyResidentPreferred = () => {
    if (!appointment?.resident_requested_starts_at || !appointment?.resident_requested_ends_at) return;
    const preferredDay = vnDateInput(appointment.resident_requested_starts_at);
    setDay(preferredDay);
    setStartTime(vnTimeInput(appointment.resident_requested_starts_at));
    setEndTime(vnTimeInput(appointment.resident_requested_ends_at));
    setShowForm(true);
    setError(null);
  };

  const handlePropose = async event => {
    event.preventDefault();
    if (!staffId) {
      setError({ message: 'Vui lòng chọn nhân viên phụ trách vào căn hộ.' });
      return;
    }
    if (!day || !startTime || !endTime || endTime <= startTime) {
      setError({ message: 'Giờ kết thúc phải sau giờ bắt đầu.' });
      return;
    }
    const values = {
      assigned_staff_id: staffId,
      starts_at: toVnIso(day, startTime),
      ends_at: toVnIso(day, endTime),
      work_order_id: primaryOrder?.id || undefined,
      note: note.trim() || undefined,
      expected_version: appointment?.version ?? undefined,
    };
    setBusy('propose');
    setError(null);
    setFeedback('');
    try {
      await client.proposeServiceRequestAppointment(request.id, values, {
        idempotencyKey: keyFor('propose', values),
      });
      intentRef.current = { key: '', fingerprint: '' };
      setFeedback(appointment ? 'Đã cập nhật khung giờ hẹn và gửi thông báo cho cư dân.' : 'Đã đề xuất lịch hẹn sửa chữa và gửi thông báo cho cư dân.');
      setShowForm(false);
      await onUpdated?.();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy('');
    }
  };

  const handleCancel = async event => {
    event.preventDefault();
    if (!appointment || cancelReason.trim().length < 3) return;
    const values = { expected_version: appointment.version, reason: cancelReason.trim() };
    setBusy('cancel');
    setError(null);
    setFeedback('');
    try {
      await client.cancelServiceRequestAppointment(request.id, values, {
        idempotencyKey: keyFor('cancel', values),
      });
      intentRef.current = { key: '', fingerprint: '' };
      setCancelReason('');
      setFeedback('Đã hủy lịch hẹn sửa chữa và gửi thông báo cho cư dân.');
      await onUpdated?.();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy('');
    }
  };

  const candidates = availability.data?.candidates || [];
  const shifts = availability.data?.shifts || [];
  const busySlots = availability.data?.busy_slots || [];
  const suggestedSlots = availability.data?.suggested_slots || [];
  const tone = appointment ? (APPOINTMENT_STATUS_TONES[appointment.status] || 'blue') : 'blue';

  return (
    <section
      ref={sectionRef}
      tabIndex={-1}
      className="workflow-section repair-appointment-card"
      aria-label={copyText('Lịch hẹn sửa chữa tại căn hộ')}
    >
      <div className="repair-appointment-head">
        <div className="workflow-section-heading">
          <CalendarClock size={18} aria-hidden="true" />
          <div>
            <h3>{copyText('Lịch hẹn sửa chữa tại căn hộ')}</h3>
            <p>{copyText('Đề xuất khung giờ dựa trên lịch nhân viên hiện có để cư dân xác nhận hoặc đề nghị đổi giờ.')}</p>
          </div>
        </div>
        {appointment && (
          <span className={`repair-appointment-badge is-${tone}`}>
            {copyText(APPOINTMENT_STATUS_LABELS[appointment.status] || appointment.status)}
          </span>
        )}
      </div>

      {feedback && (
        <p className="repair-appointment-feedback" role="status">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>{copyText(feedback)}</span>
        </p>
      )}
      {error && (
        <div className="repair-appointment-error" role="alert">
          <XCircle size={16} aria-hidden="true" />
          <span>{appointmentErrorText(error)}</span>
        </div>
      )}

      {appointment && (
        <div className={`repair-appointment-summary is-${tone}`}>
          <div className="repair-appointment-window">
            <CalendarCheck2 size={18} aria-hidden="true" />
            <div>
              <small>{copyText(appointment.status === 'CONFIRMED' ? 'Mốc hẹn đã thống nhất' : 'Khung giờ đang đề xuất')}</small>
              <strong>{formatAppointmentWindow(appointment.starts_at, appointment.ends_at)}</strong>
            </div>
          </div>
          <dl className="repair-appointment-facts">
            <div>
              <dt>{copyText('Căn hộ')}</dt>
              <dd>{appointment.unit_number || request.unit_number || '—'}</dd>
            </div>
            <div>
              <dt>{copyText('Nhân viên vào sửa')}</dt>
              <dd>{appointment.assigned_staff_name || '—'}</dd>
            </div>
            {appointment.confirmed_at && (
              <div>
                <dt>{copyText('Cư dân xác nhận lúc')}</dt>
                <dd>{new Intl.DateTimeFormat(messageLocale(), { dateStyle: 'short', timeStyle: 'short', timeZone: VN_TIME_ZONE }).format(new Date(appointment.confirmed_at))}</dd>
              </div>
            )}
          </dl>
          {appointment.staff_note && (
            <p className="repair-appointment-note">
              <strong>{copyText('Ghi chú vào căn hộ:')}</strong> {appointment.staff_note}
            </p>
          )}
          {appointment.status === 'CONFIRMED' && appointment.resident_note && (
            <p className="repair-appointment-note">
              <strong>{copyText('Lời nhắn của cư dân:')}</strong> {appointment.resident_note}
            </p>
          )}
          {appointment.status === 'CANCELLED' && appointment.cancel_reason && (
            <p className="repair-appointment-note">
              <strong>{copyText('Lý do hủy lịch:')}</strong> {appointment.cancel_reason}
            </p>
          )}
        </div>
      )}

      {appointment?.status === 'RESCHEDULE_REQUESTED' && appointment.resident_requested_starts_at && (
        <div className="repair-appointment-reschedule-box" role="status">
          <div>
            <strong>{copyText('Cư dân đề nghị đổi sang khung giờ mới')}</strong>
            <p className="repair-appointment-preferred">
              {formatAppointmentWindow(appointment.resident_requested_starts_at, appointment.resident_requested_ends_at)}
            </p>
            {appointment.resident_note && <p>{appointment.resident_note}</p>}
          </div>
          {editable && (
            <button type="button" className="button-secondary" onClick={applyResidentPreferred}>
              {copyText('Dùng khung giờ cư dân đề nghị')}
            </button>
          )}
        </div>
      )}

      {!appointment && !editable && (
        <p className="repair-appointment-muted">{copyText('Chưa có lịch hẹn vào căn hộ cho phản ánh này.')}</p>
      )}

      {editable && !showForm && (
        <div className="repair-appointment-actions">
          <button type="button" className="button-secondary" onClick={() => setShowForm(true)}>
            {copyText(appointment?.status === 'CANCELLED' ? 'Đề xuất lịch hẹn mới' : 'Đổi khung giờ hẹn')}
          </button>
        </div>
      )}

      {editable && showForm && (
        <form className="repair-appointment-form" onSubmit={handlePropose} noValidate>
          <div className="repair-appointment-grid">
            <label>
              {copyText('Nhân viên vào sửa')}
              <select
                value={staffId}
                disabled={Boolean(busy) || availability.loading}
                onChange={event => setStaffId(event.target.value)}
                required
              >
                <option value="">{copyText('Chọn nhân viên kỹ thuật')}</option>
                {candidates.map(person => (
                  <option key={person.id} value={person.id}>
                    {person.full_name}{person.is_primary_assignee ? ` · ${copyText('Đang phụ trách phiếu')}` : ''}
                  </option>
                ))}
              </select>
            </label>
            <label>
              {copyText('Ngày hẹn (giờ Việt Nam)')}
              <input
                type="date"
                value={day}
                disabled={Boolean(busy)}
                onChange={event => setDay(event.target.value)}
                required
              />
            </label>
            <label>
              {copyText('Giờ bắt đầu')}
              <input
                type="time"
                value={startTime}
                disabled={Boolean(busy)}
                onChange={event => setStartTime(event.target.value)}
                required
              />
            </label>
            <label>
              {copyText('Giờ kết thúc')}
              <input
                type="time"
                value={endTime}
                disabled={Boolean(busy)}
                onChange={event => setEndTime(event.target.value)}
                required
              />
            </label>
          </div>

          <div className="repair-availability-box" aria-live="polite">
            <div className="repair-availability-head">
              <strong>
                <Clock size={14} aria-hidden="true" />
                {copyText('Lịch khả dụng của nhân viên trong ngày')}
              </strong>
              <button
                type="button"
                className="button-text"
                disabled={availability.loading}
                onClick={() => loadAvailability(day, staffId)}
              >
                <RefreshCw size={13} className={availability.loading ? 'workflow-spin' : ''} aria-hidden="true" />
                {copyText('Kiểm tra lại lịch')}
              </button>
            </div>
            {availability.loading && (
              <p className="repair-appointment-muted">
                <LoaderCircle size={14} className="workflow-spin" aria-hidden="true" /> {copyText('Đang kiểm tra lịch nhân viên…')}
              </p>
            )}
            {availability.error && (
              <p className="repair-appointment-inline-error" role="alert">{appointmentErrorText(availability.error)}</p>
            )}
            {!availability.loading && !availability.error && availability.data && (
              <>
                {shifts.length > 0 && (
                  <p className="repair-appointment-muted">
                    {copyText('Ca làm việc: ')}{shifts.map(item => formatAppointmentShortTime(item.starts_at, item.ends_at)).join(', ')}
                  </p>
                )}
                {busySlots.length > 0 && (
                  <div className="repair-slot-group">
                    <span className="repair-slot-label">{copyText('Khung giờ đã bận (tránh chọn trùng):')}</span>
                    <ul className="repair-busy-list">
                      {busySlots.map((slot, index) => (
                        <li key={`${slot.starts_at}-${index}`}>
                          <strong>{formatAppointmentShortTime(slot.starts_at, slot.ends_at)}</strong>
                          <span>{copyText(slot.label)}</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
                <div className="repair-slot-group">
                  <span className="repair-slot-label">{copyText('Khung giờ trống gợi ý:')}</span>
                  {suggestedSlots.length > 0 ? (
                    <div className="repair-slot-chips">
                      {suggestedSlots.map(slot => {
                        const slotStart = vnTimeInput(slot.starts_at);
                        const slotEnd = vnTimeInput(slot.ends_at);
                        const selected = slotStart === startTime && slotEnd === endTime;
                        return (
                          <button
                            key={slot.starts_at}
                            type="button"
                            className={`repair-slot-chip${selected ? ' is-selected' : ''}`}
                            aria-pressed={selected}
                            onClick={() => applySuggestedSlot(slot)}
                          >
                            {slotStart}–{slotEnd}
                          </button>
                        );
                      })}
                    </div>
                  ) : (
                    <p className="repair-appointment-muted">{copyText('Không còn khe trống gợi ý trong ngày này. Hãy chọn ngày khác hoặc nhân viên khác.')}</p>
                  )}
                </div>
              </>
            )}
          </div>

          <label className="repair-appointment-wide">
            {copyText('Ghi chú vào căn hộ (không bắt buộc)')}
            <input
              value={note}
              maxLength={500}
              disabled={Boolean(busy)}
              placeholder={copyText('Ví dụ: Nhờ cư dân sắp xếp người mở cửa và giữ khu vực bếp thông thoáng')}
              onChange={event => setNote(event.target.value)}
            />
          </label>

          <div className="repair-appointment-actions">
            <button type="submit" className="button-primary" disabled={Boolean(busy) || !staffId}>
              {busy === 'propose'
                ? copyText('Đang gửi lịch hẹn…')
                : copyText(appointment && appointment.status !== 'CANCELLED' ? 'Cập nhật khung giờ hẹn' : 'Đề xuất lịch hẹn')}
            </button>
            {appointment && (
              <button type="button" className="button-secondary" disabled={Boolean(busy)} onClick={() => setShowForm(false)}>
                {copyText('Đóng')}
              </button>
            )}
          </div>
        </form>
      )}

      {editable && appointment && appointment.status !== 'CANCELLED' && (
        <details className="workflow-secondary-details repair-appointment-cancel">
          <summary>{copyText('Hủy lịch hẹn hiện tại')}</summary>
          <form className="repair-appointment-cancel-form" onSubmit={handleCancel}>
            <label>
              {copyText('Lý do hủy lịch')}
              <input
                value={cancelReason}
                minLength={3}
                maxLength={500}
                required
                disabled={Boolean(busy)}
                placeholder={copyText('Nhập lý do để thông báo cho cư dân…')}
                onChange={event => setCancelReason(event.target.value)}
              />
            </label>
            <button type="submit" className="button-secondary" disabled={Boolean(busy) || cancelReason.trim().length < 3}>
              {busy === 'cancel' ? copyText('Đang hủy…') : copyText('Xác nhận hủy lịch hẹn')}
            </button>
          </form>
        </details>
      )}
    </section>
  );
}

export function ResidentRepairAppointmentPanel({
  client,
  request,
  onUpdated,
  sectionRef,
}) {
  const appointment = request?.repair_appointment || null;
  const closedRequest = ['CLOSED', 'CANCELLED'].includes(request?.status);
  const [rescheduleOpen, setRescheduleOpen] = useState(false);
  const [day, setDay] = useState(() => (appointment?.starts_at ? vnDateInput(appointment.starts_at) : defaultTomorrowVn()));
  const [startTime, setStartTime] = useState(() => (appointment?.starts_at ? vnTimeInput(appointment.starts_at) : '14:00'));
  const [endTime, setEndTime] = useState(() => (appointment?.ends_at ? vnTimeInput(appointment.ends_at) : '15:00'));
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState('');
  const [error, setError] = useState(null);
  const [feedback, setFeedback] = useState('');
  const intentRef = useRef({ key: '', fingerprint: '' });

  useEffect(() => {
    setRescheduleOpen(false);
    setError(null);
    if (appointment?.starts_at && appointment?.ends_at) {
      setDay(vnDateInput(appointment.starts_at));
      setStartTime(vnTimeInput(appointment.starts_at));
      setEndTime(vnTimeInput(appointment.ends_at));
    }
  }, [appointment?.id, appointment?.version]);

  if (!appointment) return null;

  const keyFor = (action, payload) => {
    const fingerprint = `${action}:${JSON.stringify(payload)}`;
    if (intentRef.current.fingerprint !== fingerprint) {
      intentRef.current = { fingerprint, key: makeKey(`resident-appt-${action}`) };
    }
    return intentRef.current.key;
  };

  const handleConfirm = async () => {
    const values = { expected_version: appointment.version };
    setBusy('confirm');
    setError(null);
    setFeedback('');
    try {
      await client.confirmResidentServiceRequestAppointment(request.id, values, {
        idempotencyKey: keyFor('confirm', values),
      });
      intentRef.current = { key: '', fingerprint: '' };
      setFeedback('Bạn đã xác nhận mốc hẹn sửa chữa. Ban quản lý đã nhận được thông báo.');
      await onUpdated?.();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy('');
    }
  };

  const handleReschedule = async event => {
    event.preventDefault();
    if (!day || !startTime || !endTime || endTime <= startTime) {
      setError({ message: 'Giờ kết thúc mong muốn phải sau giờ bắt đầu.' });
      return;
    }
    if (reason.trim().length < 3) {
      setError({ message: 'Vui lòng nhập lý do đổi giờ (tối thiểu 3 ký tự).' });
      return;
    }
    const values = {
      expected_version: appointment.version,
      preferred_starts_at: toVnIso(day, startTime),
      preferred_ends_at: toVnIso(day, endTime),
      reason: reason.trim(),
    };
    setBusy('reschedule');
    setError(null);
    setFeedback('');
    try {
      await client.rescheduleResidentServiceRequestAppointment(request.id, values, {
        idempotencyKey: keyFor('reschedule', values),
      });
      intentRef.current = { key: '', fingerprint: '' };
      setReason('');
      setRescheduleOpen(false);
      setFeedback('Đã gửi đề nghị đổi giờ cho Ban quản lý. Bạn sẽ nhận thông báo khi có khung giờ mới.');
      await onUpdated?.();
    } catch (caught) {
      setError(caught);
    } finally {
      setBusy('');
    }
  };

  const tone = APPOINTMENT_STATUS_TONES[appointment.status] || 'blue';
  const canConfirm = !closedRequest && appointment.status === 'PROPOSED';
  const canReschedule = !closedRequest && ['PROPOSED', 'CONFIRMED', 'RESCHEDULE_REQUESTED'].includes(appointment.status);

  return (
    <section
      ref={sectionRef}
      tabIndex={-1}
      className={`resident-subsection repair-appointment-card is-resident is-${tone}`}
      aria-label={copyText('Lịch hẹn sửa chữa tại căn hộ')}
    >
      <div className="repair-appointment-head">
        <div className="repair-appointment-resident-title">
          <CalendarClock size={18} aria-hidden="true" />
          <h3>{copyText('Lịch hẹn sửa chữa tại căn hộ')}</h3>
        </div>
        <span className={`repair-appointment-badge is-${tone}`}>
          {copyText(RESIDENT_APPOINTMENT_STATUS_LABELS[appointment.status] || appointment.status)}
        </span>
      </div>

      {feedback && (
        <p className="repair-appointment-feedback" role="status">
          <CheckCircle2 size={15} aria-hidden="true" />
          <span>{copyText(feedback)}</span>
        </p>
      )}
      {error && (
        <div className="repair-appointment-error" role="alert">
          <XCircle size={16} aria-hidden="true" />
          <span>{appointmentErrorText(error)}</span>
        </div>
      )}

      <div className={`repair-appointment-summary is-${tone}`}>
        <div className="repair-appointment-window">
          <CalendarCheck2 size={18} aria-hidden="true" />
          <div>
            <small>
              {copyText(
                appointment.status === 'CONFIRMED'
                  ? 'Mốc hẹn đã xác nhận'
                  : appointment.status === 'CANCELLED'
                    ? 'Khung giờ trước đó đã hủy'
                    : 'Khung giờ Ban quản lý đề xuất',
              )}
            </small>
            <strong>{formatAppointmentWindow(appointment.starts_at, appointment.ends_at)}</strong>
          </div>
        </div>
        <dl className="repair-appointment-facts">
          <div>
            <dt>{copyText('Nhân viên phụ trách')}</dt>
            <dd>{appointment.assigned_staff_name || copyText('Bộ phận kỹ thuật')}</dd>
          </div>
          {appointment.unit_number && (
            <div>
              <dt>{copyText('Căn hộ')}</dt>
              <dd>{appointment.unit_number}</dd>
            </div>
          )}
        </dl>
        {appointment.staff_note && (
          <p className="repair-appointment-note">
            <strong>{copyText('Lưu ý từ Ban quản lý:')}</strong> {appointment.staff_note}
          </p>
        )}
        {appointment.status === 'CONFIRMED' && (
          <p className="repair-appointment-confirmed-hint">
            {copyText('Hai bên đã thống nhất mốc hẹn này. Bạn sẽ nhận thông báo ngay nếu lịch có thay đổi.')}
          </p>
        )}
        {appointment.status === 'CANCELLED' && appointment.cancel_reason && (
          <p className="repair-appointment-note">
            <strong>{copyText('Lý do hủy:')}</strong> {appointment.cancel_reason}
          </p>
        )}
      </div>

      {appointment.status === 'RESCHEDULE_REQUESTED' && appointment.resident_requested_starts_at && (
        <div className="repair-appointment-reschedule-box" role="status">
          <div>
            <strong>{copyText('Khung giờ bạn vừa đề nghị đổi')}</strong>
            <p className="repair-appointment-preferred">
              {formatAppointmentWindow(appointment.resident_requested_starts_at, appointment.resident_requested_ends_at)}
            </p>
            {appointment.resident_note && <p>{appointment.resident_note}</p>}
          </div>
        </div>
      )}

      {(canConfirm || canReschedule) && !rescheduleOpen && (
        <div className="repair-appointment-actions">
          {canConfirm && (
            <button type="button" className="resident-primary" disabled={Boolean(busy)} onClick={handleConfirm}>
              {busy === 'confirm' ? copyText('Đang xác nhận…') : copyText('Xác nhận lịch hẹn')}
            </button>
          )}
          {canReschedule && (
            <button type="button" className="button-secondary" disabled={Boolean(busy)} onClick={() => setRescheduleOpen(true)}>
              {copyText('Đề nghị đổi giờ')}
            </button>
          )}
        </div>
      )}

      {canReschedule && rescheduleOpen && (
        <form className="repair-appointment-form" onSubmit={handleReschedule} noValidate>
          <div className="repair-appointment-grid">
            <label>
              {copyText('Ngày mong muốn')}
              <input type="date" value={day} disabled={Boolean(busy)} onChange={event => setDay(event.target.value)} required />
            </label>
            <label>
              {copyText('Giờ bắt đầu mong muốn')}
              <input type="time" value={startTime} disabled={Boolean(busy)} onChange={event => setStartTime(event.target.value)} required />
            </label>
            <label>
              {copyText('Giờ kết thúc mong muốn')}
              <input type="time" value={endTime} disabled={Boolean(busy)} onChange={event => setEndTime(event.target.value)} required />
            </label>
          </div>
          <label className="repair-appointment-wide">
            {copyText('Lý do đổi giờ')}
            <textarea
              rows={2}
              minLength={3}
              maxLength={500}
              required
              disabled={Boolean(busy)}
              value={reason}
              placeholder={copyText('Ví dụ: Gia đình chỉ có người ở nhà sau 14 giờ chiều')}
              onChange={event => setReason(event.target.value)}
            />
          </label>
          <div className="repair-appointment-actions">
            <button type="submit" className="resident-primary" disabled={Boolean(busy)}>
              {busy === 'reschedule' ? copyText('Đang gửi đề nghị…') : copyText('Gửi đề nghị đổi giờ')}
            </button>
            <button type="button" className="button-secondary" disabled={Boolean(busy)} onClick={() => setRescheduleOpen(false)}>
              {copyText('Đóng')}
            </button>
          </div>
        </form>
      )}
    </section>
  );
}
