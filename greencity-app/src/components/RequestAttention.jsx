import React from 'react';
import { message as copyText, messageLocale } from '../preferences/messages.js';
import './RequestAttention.css';

const labels = {
  SLA_OVERDUE: 'Quá hạn xử lý',
  COMPLAINT_OPEN: 'Khiếu nại đang mở',
  RECHECK_PENDING: 'Cư dân đề nghị xem lại',
};

export function RequestAttention({ signals }) {
  if (!signals?.length) return null;
  const dateTime = new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'short', timeStyle: 'short', timeZone: 'Asia/Ho_Chi_Minh',
  });
  return <span className="request-attention">
    {signals.map(signal => <span className="request-attention-item" key={signal.code}>
      <strong>{copyText(labels[signal.code])}</strong>
      <time dateTime={signal.since}>{dateTime.format(new Date(signal.since))}</time>
      {signal.reason && <span className="request-attention-reason">{signal.reason}</span>}
    </span>)}
  </span>;
}
