import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useState } from 'react';
import { AlertCircle, ArrowDown, ArrowUp, ArrowUpRight, ChevronLeft, ChevronRight, GitBranch, List, ListFilter, LoaderCircle, RefreshCw, Search } from 'lucide-react';
import { normalizeSearch } from '../data/searchUtils';
import { ROUTING_DEPARTMENTS, SERVICE_REQUEST_STATUSES } from '../data/serviceRequestView';
import { WorkflowMonitorView } from './WorkflowMonitorView';

export const StatusBadge = ({ task }) => <span className={`status-badge status-${task.statusColor}`}>{task.apiStatus ? codeLabel(task.apiStatus) : copyText(task.status)}</span>;

const errorCopy = error => {
  if (error?.code === 'ERR-SCOPE-NOTFOUND') return {
    title: 'Chưa xác định được phạm vi dữ liệu',
    message: 'Máy chủ không tìm thấy site hoặc tòa nhà mà phiên hiện tại được phép xem. Hãy liên hệ quản trị viên nếu lỗi tiếp diễn.',
  };
  if (error?.code === 'ERR-NETWORK') return {
    title: 'Mất kết nối tới máy chủ',
    message: 'Danh sách chưa được cập nhật. Kiểm tra mạng hoặc trạng thái backend rồi thử lại.',
  };
  return { title: 'Không tải được danh sách yêu cầu', message: error?.message || 'Máy chủ chưa thể trả dữ liệu. Vui lòng thử lại.' };
};

export function TasksDesktopView({
  filters = { query: '', status: 'all', department: 'all', sort: 'asc' },
  onFiltersChange,
  onSelectTask,
  tasks = [],
  title = 'Công việc & Yêu cầu',
  loading = false,
  error = null,
  onRetry,
  pagination = { page: 1, pageSize: 20, total: tasks.length },
  statusCounts = null,
  onPageChange,
  canCreate = false,
  onCreate,
  client = null,
  workflowRevision = 0,
  showDepartmentFilter = true,
}) {
  const [viewMode, setViewMode] = useState('table');
  const [monitorTaskId, setMonitorTaskId] = useState(null);
  const { query = '', status = 'all', department = 'all', sort = 'asc' } = filters;
  const set = change => onFiltersChange?.({ ...filters, ...change });
  const normalizedQuery = normalizeSearch(query);
  const filtered = tasks
    .filter(task => !normalizedQuery || normalizeSearch(`${task.id} ${task.recordId} ${task.title} ${task.location} ${task.routingDepartmentLabel || ''}`).includes(normalizedQuery))
    .filter(task => status === 'all' || task.apiStatus === status)
    .sort((a, b) => sort === 'asc' ? a.deadlineOrder - b.deadlineOrder : b.deadlineOrder - a.deadlineOrder);
  const reset = () => onFiltersChange?.({ query: '', status: 'all', department: 'all', sort: 'asc' });
  const errorMessage = errorCopy(error);
  const pageCount = Math.max(1, Math.ceil(pagination.total / pagination.pageSize));
  const hasFilters = Boolean(query) || status !== 'all' || department !== 'all';
  const openInWorkflow = task => {
    setMonitorTaskId(task.recordId);
    setViewMode('workflow');
  };

  return <div className="desktop-page">
    <div className="page-heading">
      <div><p className="eyebrow">{copyText("Điều phối vận hành")}</p><h1>{copyText(title)}</h1></div>
      <div className="page-heading-actions">
        <div className="tasks-view-toggle" role="group" aria-label={copyText("Chế độ hiển thị công việc")}>
          <button type="button" aria-pressed={viewMode === 'table'} onClick={() => setViewMode('table')}>
            <List size={15} aria-hidden="true" />
            {copyText("Danh sách")}
          </button>
          <button type="button" aria-pressed={viewMode === 'workflow'} onClick={() => setViewMode('workflow')}>
            <GitBranch size={15} aria-hidden="true" />
            {copyText("Biểu đồ luồng")}
          </button>
        </div>
        {canCreate && <button className="button-primary" type="button" onClick={onCreate}>{copyText("Tạo yêu cầu")}</button>}
        <span className="subtle-badge">{phrase("{0} yêu cầu", pagination.total)}</span>
      </div>
    </div>
    <section className="surface task-workspace" aria-label={copyText("Danh sách yêu cầu dịch vụ")} aria-busy={loading}>
      <div className="status-filters" aria-label={copyText("Lọc trạng thái")}>
        {SERVICE_REQUEST_STATUSES.map(option => {
          const badgeCount = Number.isInteger(statusCounts?.[option.value])
            ? statusCounts[option.value]
            : (!loading && !error && status === option.value ? pagination.total : null);
          return <button key={option.value} onClick={() => set({ status: option.value })} aria-pressed={status === option.value} className={status === option.value ? 'is-selected' : ''}>
            {copyText(option.label)}
            {badgeCount !== null && <span aria-hidden="true" className={badgeCount === 0 ? 'is-zero' : undefined}>{badgeCount}</span>}
          </button>;
        })}
      </div>
      <div className="table-toolbar">
        <div className="search-field"><Search size={17} aria-hidden="true" /><input aria-label={copyText("Tìm trong trang yêu cầu hiện tại")} placeholder={copyText("Tìm mã, tiêu đề, căn hộ hoặc tòa nhà…")} value={query} onChange={event => set({ query: event.target.value })} /></div>
        {showDepartmentFilter && (
          <select className="tasks-dept-filter" aria-label={copyText("Lọc theo bộ phận xử lý")} value={department}
            onChange={event => set({ department: event.target.value })}>
            {ROUTING_DEPARTMENTS.map(option => <option key={option.value} value={option.value}>{copyText(option.label)}</option>)}
          </select>
        )}
        <button className="button-text" onClick={reset} disabled={!hasFilters}>{copyText("Xóa bộ lọc")}</button>
      </div>

      {loading && <div className="request-state request-loading" role="status"><LoaderCircle className="request-spinner" size={20} aria-hidden="true" /><span>{copyText("Đang tải yêu cầu đúng phạm vi…")}</span></div>}
      {error && <div className="request-state request-error" role="alert"><AlertCircle size={22} aria-hidden="true" /><div><strong>{copyText(errorMessage.title)}</strong><p>{copyText(errorMessage.message)}</p>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}</div><button className="button-secondary" type="button" onClick={onRetry}><RefreshCw size={16} aria-hidden="true" />{copyText("Thử lại")}</button></div>}

      {!loading && !error && filtered.length === 0 && <div className="empty-state"><ListFilter size={30} aria-hidden="true" /><h2>{hasFilters ? copyText("Không có yêu cầu phù hợp") : copyText("Chưa có yêu cầu trong phạm vi")}</h2><p>{hasFilters ? copyText("Thử đổi từ khóa hoặc xóa bộ lọc. Bộ lọc trạng thái được áp dụng tại máy chủ.") : copyText("Khi có yêu cầu thuộc site hoặc tòa nhà được cấp, danh sách sẽ xuất hiện tại đây.")}</p>{hasFilters && <button className="button-secondary" onClick={reset}>{copyText("Hiển thị tất cả yêu cầu")}</button>}</div>}

      {filtered.length > 0 && viewMode === 'workflow' && (
        <WorkflowMonitorView
          tasks={filtered}
          client={client}
          selectedTaskId={monitorTaskId}
          onSelectTaskId={setMonitorTaskId}
          onOpenDetail={onSelectTask}
          refreshRevision={workflowRevision}
        />
      )}

      {filtered.length > 0 && viewMode === 'table' && <div className="table-scroll" role="region" aria-label={copyText("Bảng yêu cầu dịch vụ, có thể cuộn ngang")} tabIndex={0}>
        <table className="tasks-table"><caption className="sr-only">{copyText("Yêu cầu dịch vụ trong phạm vi phiên hiện tại")}</caption>
          <thead><tr><th scope="col">{copyText("Yêu cầu / Vị trí")}</th><th scope="col">{copyText("Trạng thái")}</th><th scope="col">{copyText("Ưu tiên")}</th><th scope="col">{copyText("Thời điểm tạo")}</th><th scope="col" aria-sort={sort === 'asc' ? 'ascending' : 'descending'}><button onClick={() => set({ sort: sort === 'asc' ? 'desc' : 'asc' })}>{copyText("SLA / Hạn xử lý ")}{sort === 'asc' ? <ArrowDown size={14} aria-hidden="true" /> : <ArrowUp size={14} aria-hidden="true" />}</button></th><th scope="col"><span className="sr-only">{copyText("Thao tác")}</span></th></tr></thead>
          <tbody>{filtered.map(task => <tr key={task.recordId}>
            <td><button className="task-title" onClick={() => onSelectTask(task)}>{task.title}</button><p className="task-meta"><span>{task.id}</span> · {task.location}{task.routingDepartmentLabel && <> · <span className={`wf-dept-badge is-${String(task.routingDepartment || 'technical').toLowerCase()}`}>{copyText(task.routingDepartmentLabel)}</span></>}</p></td>
            <td><StatusBadge task={task} /></td><td><span className={`priority-badge priority-${String(task.priority).toLowerCase()}`}>{copyText(task.priorityLabel)}</span></td><td>{task.createdAt}</td><td className={task.isOverdue ? 'deadline-overdue' : ''}>{task.isOverdue && <span className="sr-only">{copyText("Đã quá hạn. ")}</span>}{task.deadline}</td>
            <td><div className="tasks-row-actions">
              <button type="button" className="icon-button" aria-label={phrase("Xem luồng công việc {0}", task.id)} title={copyText("Xem biểu đồ luồng")} onClick={() => openInWorkflow(task)}><GitBranch size={17} aria-hidden="true" /></button>
              <button type="button" className="icon-button" aria-label={phrase("Mở yêu cầu {0}", task.id)} title={copyText("Mở chi tiết")} onClick={() => onSelectTask(task)}><ArrowUpRight size={18} aria-hidden="true" /></button>
            </div></td>
          </tr>)}</tbody>
        </table>
      </div>}

      <div className="table-footer" role="status"><span>{phrase("Hiển thị {0} / {1} yêu cầu", filtered.length, pagination.total)}</span><div className="pagination-controls"><button className="button-text" type="button" disabled={loading || pagination.page <= 1} onClick={() => onPageChange?.(pagination.page - 1)}><ChevronLeft size={16} aria-hidden="true" />{copyText("Trang trước")}</button><span>{phrase("Trang {0} / {1}", pagination.page, pageCount)}</span><button className="button-text" type="button" disabled={loading || pagination.page >= pageCount} onClick={() => onPageChange?.(pagination.page + 1)}>{copyText("Trang sau")}<ChevronRight size={16} aria-hidden="true" /></button></div></div>
    </section>
  </div>;
}
