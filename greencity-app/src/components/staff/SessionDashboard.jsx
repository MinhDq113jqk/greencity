import { errorMessage as serviceErrorMessage, roleLabels, message as copyText, phrase } from "../../preferences/messages.js";
import React from 'react';
import { AlertCircle, ArrowRight, CheckSquare, Clock, MapPin, RefreshCw, ShieldCheck } from 'lucide-react';
import { StatusBadge } from '../TasksDesktopView';


export function SessionDashboard({ account, items, total, loading, error = null, onRetry, onNavigate, onSelectTask, onFilterTasks }) {
  const inProgress = items.filter(item => item.apiStatus === 'IN_PROGRESS').length;
  const waiting = items.filter(item => item.apiStatus === 'WAITING_INFO').length;
  const overdue = items.filter(item => item.isOverdue).length;
  const metrics = [
    { label: 'Tổng yêu cầu', value: total, status: 'all' },
    { label: 'Đang xử lý trong trang', value: inProgress, status: 'IN_PROGRESS' },
    { label: 'Chờ thông tin trong trang', value: waiting, status: 'WAITING_INFO' },
    { label: 'Quá SLA trong trang', value: overdue, status: 'all' },
  ];
  const attention = [...items].sort((a, b) => Number(b.isOverdue) - Number(a.isOverdue) || a.deadlineOrder - b.deadlineOrder).slice(0, 5);
  const unavailable = loading || Boolean(error);

  return <div className="desktop-page staff-dashboard">
    <div className="page-heading"><div><p className="eyebrow">{phrase("Không gian {0}", roleLabels(account.label))}</p><h1>{copyText(account.title)}</h1><p>{phrase("Xin chào {0}. {1}", account.name, copyText(account.summary))}</p></div></div>
    <section className="staff-scope-banner"><div><MapPin size={20} aria-hidden="true" /><div><span>{copyText("Phạm vi đang làm việc")}</span><strong>{copyText(account.site)}</strong></div></div>{account.canViewServiceRequests && <button className="button-primary" onClick={() => onNavigate('tasks')}>{copyText("Mở danh sách yêu cầu")}<ArrowRight size={16} aria-hidden="true" /></button>}</section>
    {account.canViewServiceRequests ? <>
      <div className="metric-grid staff-metrics" aria-busy={unavailable}>{metrics.map(metric => <button className="metric-card" key={metric.label} onClick={() => onFilterTasks(metric.status)} disabled={unavailable}><span className="metric-label">{copyText(metric.label)}</span><strong>{unavailable ? '—' : metric.value}</strong><span className="metric-link">{copyText("Mở danh sách")}<ArrowRight size={14} aria-hidden="true" /></span></button>)}</div>
      <section className="surface"><div className="section-heading"><div><h2>{copyText("Ưu tiên trong phạm vi của bạn")}</h2><p>{copyText("Dữ liệu từ trang yêu cầu hiện tại, sắp theo hạn SLA.")}</p></div><button className="button-text" onClick={() => onNavigate('tasks')}>{copyText("Xem tất cả")}<ArrowRight size={16} aria-hidden="true" /></button></div>
        <div className="attention-list">{!unavailable && attention.map(item => <button className="attention-task" key={item.recordId} onClick={() => onSelectTask(item)}><div><span className="task-code">{item.id}</span><h3>{item.title}</h3><p>{item.location}</p></div><div className="attention-task-meta"><StatusBadge task={item} /><span className={item.isOverdue ? 'deadline-overdue' : ''}>{item.deadline}</span></div></button>)}{!unavailable && !attention.length && <div className="empty-state"><CheckSquare size={28} aria-hidden="true" /><h3>{copyText("Chưa có yêu cầu trong phạm vi")}</h3><p>{copyText("Danh sách sẽ cập nhật khi máy chủ có dữ liệu bạn được phép xem.")}</p></div>}{loading && <div className="request-state request-loading" role="status"><Clock size={20} aria-hidden="true" /><span>{copyText("Đang tải dữ liệu từ máy chủ…")}</span></div>}{error && <div className="request-state request-error" role="alert"><AlertCircle size={20} aria-hidden="true" /><div><strong>{copyText("Không tải được yêu cầu")}</strong><p>{serviceErrorMessage(error)}</p>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}</div><button className="button-secondary" type="button" onClick={onRetry}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></div>}</div>
      </section>
    </> : <section className="surface empty-state"><ShieldCheck size={34} aria-hidden="true" /><h2>{copyText("Chưa có danh sách nghiệp vụ cho vai trò này")}</h2><p>{copyText("Phiên đã xác thực, nhưng backend hiện chưa cấp endpoint công việc phù hợp. Frontend không gọi Service Request thay cho một module khác.")}</p></section>}
  </div>;
}
