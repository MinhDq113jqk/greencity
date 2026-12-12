import { ArrowUpRight, Bell, ChevronRight, CircleAlert, Megaphone } from 'lucide-react';
import React, { useState } from 'react';
import { message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { notificationCopy } from '../preferences/serverCopy.js';
import { Dialog } from './Dialog';
import { PortalContentCover } from './PortalContentCover';
import { State, usePortalData } from './PortalPanels';
import { TranslatedRecord } from './TranslationControls';
import './ResidentOverview.css';

const alertKinds = { OUTAGE: 'Gián đoạn dịch vụ', MAINTENANCE: 'Bảo trì' };
const newsKinds = {
  NOTICE: 'Thông báo chung', EVENT: 'Hoạt động cộng đồng', SURVEY: 'Khảo sát',
  VOTE: 'Biểu quyết', MEETING: 'Họp cư dân',
};

function dateFormatter(dateOnly) {
  return new Intl.DateTimeFormat(messageLocale(), {
    dateStyle: 'medium', ...(dateOnly ? {} : { timeStyle: 'short' }), timeZone: 'Asia/Ho_Chi_Minh',
  });
}

function formatTime(value, dateOnly = false) {
  return dateFormatter(dateOnly).format(new Date(value));
}

function publicationTime(item, showSchedule) {
  if (showSchedule && item.starts_at && item.ends_at) {
    return dateFormatter(false).formatRange(new Date(item.starts_at), new Date(item.ends_at));
  }
  if (showSchedule && item.starts_at) return phrase('Từ {0}', formatTime(item.starts_at));
  if (showSchedule && item.ends_at) return phrase('Đến {0}', formatTime(item.ends_at));
  return formatTime(item.publish_at, true);
}

function PublicationRow({ item, label, showSchedule, onOpen, client, unitId }) {
  const hasThumbnail = Boolean(client && item.image_mime_type);
  return <li>
    <button type="button" className={hasThumbnail ? 'resident-overview-row has-thumbnail' : 'resident-overview-row'} onClick={() => onOpen(item)}>
      {hasThumbnail && <PortalContentCover client={client} row={item} unitId={unitId} thumbnail />}
      <span className="resident-overview-row-copy">
        <span className="resident-overview-meta">{copyText(label)}<span aria-hidden="true"> · </span>{publicationTime(item, showSchedule)}</span>
        <strong>{item.title}</strong>
        <span className="resident-overview-excerpt">{item.body}</span>
      </span>
      <ChevronRight size={18} aria-hidden="true" />
    </button>
  </li>;
}

export function ResidentOverview({ client, unitId, canReadPublications, profileLoading, notifications, onRetryNotifications, onOpenNotification, onOpenInbox, onOpenPublications, children }) {
  const publications = usePortalData(client, '/content', { unit_id: unitId }, canReadPublications);
  const [selectedPublicationId, setSelectedPublicationId] = useState(null);
  const now = Date.now();
  const published = (publications.data?.items || []).filter(item => item.status === 'PUBLISHED' && (!item.ends_at || Date.parse(item.ends_at) > now));
  const alerts = published.filter(item => Object.hasOwn(alertKinds, item.kind))
    .sort((first, second) => Number(Date.parse(first.starts_at) > now) - Number(Date.parse(second.starts_at) > now));
  const news = published.filter(item => Object.hasOwn(newsKinds, item.kind));
  const selected = [...alerts, ...news].find(item => item.id === selectedPublicationId);
  const unread = notifications.items.filter(item => !item.read_at);
  const preview = [...unread.filter(item => item.template_snapshot?.requires_ack),
    ...unread.filter(item => !item.template_snapshot?.requires_ack)].slice(0, 4);
  const openPublication = item => setSelectedPublicationId(item.id);
  const closePublication = () => setSelectedPublicationId(null);

  return <div className="resident-page resident-overview">
    <header className="resident-page-heading"><h1>{copyText('Bảng tin cư dân')}</h1></header>
    {alerts.length > 0 && <section className="resident-overview-alerts" aria-labelledby="resident-overview-alerts-title">
      <h2 id="resident-overview-alerts-title"><CircleAlert size={21} aria-hidden="true" />{copyText('Cảnh báo và lịch gián đoạn')}</h2>
      <ul className="resident-overview-list">
        {alerts.slice(0, 2).map(item => <PublicationRow key={item.id} item={item} label={alertKinds[item.kind]} showSchedule onOpen={openPublication} />)}
      </ul>
      {alerts.length > 2 && <button type="button" className="resident-overview-link" onClick={onOpenPublications}>
        {copyText('Xem tất cả cảnh báo và lịch')}<ArrowUpRight size={16} aria-hidden="true" />
      </button>}
    </section>}
    {children}
    <div className="resident-overview-columns">
      <section className="surface resident-overview-panel" aria-labelledby="resident-overview-news-title">
        <header><h2 id="resident-overview-news-title"><Megaphone size={20} aria-hidden="true" />{copyText('Bản tin và thông báo chung')}</h2></header>
        {profileLoading || publications.loading ? <p className="resident-overview-status" role="status">{copyText('Đang tải bản tin…')}</p>
          : publications.error ? <div className="resident-overview-status"><State state={publications} /></div>
            : news.length > 0 ? <ul className="resident-overview-list">
              {news.slice(0, 4).map(item => <PublicationRow key={item.id} item={item} label={newsKinds[item.kind]}
                showSchedule={item.kind === 'EVENT'} onOpen={openPublication} client={client} unitId={unitId} />)}
            </ul> : <p className="resident-overview-status">{copyText('Chưa có bản tin cho phạm vi đang xem.')}</p>}
        {canReadPublications && <button type="button" className="resident-overview-link" onClick={onOpenPublications}>
          {copyText('Xem cẩm nang và lịch')}<ArrowUpRight size={16} aria-hidden="true" />
        </button>}
      </section>
      <section className="surface resident-overview-panel" aria-labelledby="resident-overview-inbox-title">
        <header>
          <h2 id="resident-overview-inbox-title"><Bell size={20} aria-hidden="true" />{copyText('Thông báo của bạn')}</h2>
          {notifications.unreadCount > 0 && <p>{phrase('{0} thông báo chưa đọc', notifications.unreadCount)}</p>}
        </header>
        {notifications.loading ? <p className="resident-overview-status" role="status">{copyText('Đang tải thông báo…')}</p>
          : notifications.error ? <div className="resident-overview-status"><State state={{ error: notifications.error, refresh: onRetryNotifications }} /></div>
            : preview.length > 0 ? <ul className="resident-overview-list">{preview.map(item => {
              const { title, body } = notificationCopy(item);
              return <li key={item.id}><button type="button" className="resident-overview-row" onClick={() => onOpenNotification(item.id)}>
                <span className="resident-overview-row-copy">
                  <span className="resident-overview-meta">{item.template_snapshot?.requires_ack && <strong>{copyText('Cần xác nhận')} · </strong>}{formatTime(item.created_at, true)}</span>
                  <strong>{title}</strong>
                  <span className="resident-overview-excerpt">{body}</span>
                </span>
                <ChevronRight size={18} aria-hidden="true" />
              </button></li>;
            })}</ul> : <p className="resident-overview-status">{copyText('Bạn đã xem hết thông báo mới.')}</p>}
        <button type="button" className="resident-overview-link" onClick={onOpenInbox}>
          {copyText('Mở hộp thư thông báo')}<ArrowUpRight size={16} aria-hidden="true" />
        </button>
      </section>
    </div>
    <Dialog open={Boolean(selected)} onClose={closePublication} title={selected?.title || ''} wide>
      {selected && <div className="resident-overview-publication">
        <p className="resident-overview-meta">{copyText(alertKinds[selected.kind] || newsKinds[selected.kind])} · {publicationTime(selected, Object.hasOwn(alertKinds, selected.kind) || selected.kind === 'EVENT')}</p>
        {selected.image_mime_type && <PortalContentCover client={client} row={selected} unitId={unitId} />}
        <TranslatedRecord client={client} resourceType="PORTAL_CONTENT" resourceId={selected.id} version={selected.version || 1} unitId={unitId} original={{ title: selected.title, body: selected.body }}>
          {({ values, controls, isShowingTranslation }) => <>
            {controls}
            {isShowingTranslation && <h3>{values.title}</h3>}
            <p className="portal-content-body">{values.body}</p>
          </>}
        </TranslatedRecord>
        {selected.document_id || ['EVENT', 'SURVEY', 'VOTE'].includes(selected.kind) ? <button type="button" className="button-secondary" onClick={onOpenPublications}>{copyText('Mở cẩm nang và lịch')}</button> : null}
      </div>}
    </Dialog>
  </div>;
}
