import React, { useEffect, useMemo, useState } from 'react';
import {
  AlertCircle,
  ExternalLink,
  Layers,
  LoaderCircle,
  RefreshCw,
  SlidersHorizontal,
} from 'lucide-react';
import { buildWorkflowModel, summarizeListTaskWorkflow } from '../data/workflowProgress.js';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { WorkflowActivityLog, WorkflowDiagram, WorkflowStepDetail } from './WorkflowDiagram';
import './WorkflowMonitor.css';

export function WorkflowMonitorView({
  tasks = [],
  client,
  selectedTaskId,
  onSelectTaskId,
  onOpenDetail,
  refreshRevision = 0,
}) {
  const [detailState, setDetailState] = useState({ requestId: null, request: null, workOrders: [], loading: false, error: null });
  const [selectedStepIndex, setSelectedStepIndex] = useState(0);
  const [reloadTick, setReloadTick] = useState(0);

  const activeTask = useMemo(() => (
    tasks.find(task => task.recordId === selectedTaskId) || tasks[0] || null
  ), [selectedTaskId, tasks]);

  useEffect(() => {
    if (!activeTask || !client?.getServiceRequest || !client?.listServiceRequestWorkOrders) {
      setDetailState({ requestId: null, request: null, workOrders: [], loading: false, error: null });
      return undefined;
    }
    const controller = new AbortController();
    setDetailState(previous => ({
      requestId: activeTask.recordId,
      request: previous.requestId === activeTask.recordId ? previous.request : null,
      workOrders: previous.requestId === activeTask.recordId ? previous.workOrders : [],
      loading: true,
      error: null,
    }));
    Promise.all([
      client.getServiceRequest(activeTask.recordId, { signal: controller.signal }),
      client.listServiceRequestWorkOrders(activeTask.recordId, { signal: controller.signal }),
    ]).then(([request, workOrders]) => {
      if (controller.signal.aborted) return;
      setDetailState({ requestId: activeTask.recordId, request, workOrders, loading: false, error: null });
    }).catch(error => {
      if (!controller.signal.aborted && error?.name !== 'AbortError') {
        setDetailState({ requestId: activeTask.recordId, request: null, workOrders: [], loading: false, error });
      }
    });
    return () => controller.abort();
  }, [activeTask?.recordId, client, reloadTick, refreshRevision]);

  const model = useMemo(() => {
    if (!activeTask || !detailState.request || detailState.request.id !== activeTask.recordId) return null;
    return buildWorkflowModel({
      request: detailState.request,
      workOrders: detailState.workOrders,
      task: activeTask,
    });
  }, [activeTask, detailState.request, detailState.workOrders]);

  useEffect(() => {
    if (model) {
      const lastIdx = (model.totalSteps || model.steps.length) - 1;
      setSelectedStepIndex(model.isCompleted ? lastIdx : model.currentStep);
    }
  }, [model?.requestId, model?.currentStep, model?.isCompleted, model?.totalSteps]);

  return (
    <div className="wf-monitor">
      <section className="wf-selector-section" aria-label={copyText('Danh sách phiếu yêu cầu theo dõi luồng')}>
        <div className="wf-selector-header">
          <p className="wf-section-eyebrow">
            <Layers size={15} aria-hidden="true" />
            {copyText('Danh sách phiếu yêu cầu')}
          </p>
          <div className="wf-inline-legend">
            <span><span className="wf-dot wf-dot-stuck" />{copyText('Đang kẹt')}</span>
            <span><span className="wf-dot wf-dot-active" />{copyText('Đang xử lý')}</span>
            <span><span className="wf-dot wf-dot-completed" />{copyText('Hoàn thành')}</span>
          </div>
        </div>

        <div className="wf-ticket-grid">
          {tasks.map(task => {
            const summary = summarizeListTaskWorkflow(task);
            const isSelected = activeTask?.recordId === task.recordId;
            return (
              <button
                key={task.recordId}
                type="button"
                onClick={() => onSelectTaskId?.(task.recordId)}
                aria-pressed={isSelected}
                className={`wf-ticket-card ${isSelected ? 'is-selected' : ''}`}
              >
                <div className="wf-ticket-card-top">
                  <span className="wf-ticket-code">
                    <span className={`wf-dot wf-dot-${summary.tone}`} aria-hidden="true" />
                    #{task.id}
                  </span>
                  <span className={`wf-ticket-pill is-${summary.tone}`}>{copyText(summary.badge)}</span>
                </div>
                <span className="wf-ticket-title">{task.title}</span>
                <span className="wf-ticket-meta">
                  {task.location}{task.routingDepartmentLabel ? ` · ${copyText(task.routingDepartmentLabel)}` : ''}
                </span>
              </button>
            );
          })}
        </div>
      </section>

      {detailState.loading && !model && (
        <div className="request-state request-loading surface" role="status">
          <LoaderCircle className="request-spinner" size={20} aria-hidden="true" />
          <span>{copyText('Đang tải tiến độ luồng công việc từ máy chủ…')}</span>
        </div>
      )}

      {detailState.error && (
        <div className="request-state request-error surface" role="alert">
          <AlertCircle size={22} aria-hidden="true" />
          <div>
            <strong>{copyText('Chưa tải được tiến độ luồng công việc')}</strong>
            <p>{errorMessage(detailState.error)}</p>
            {detailState.error.correlationId && (
              <small>{phrase('Mã đối chiếu: {0}', detailState.error.correlationId)}</small>
            )}
          </div>
          <button type="button" className="button-secondary" onClick={() => setReloadTick(value => value + 1)}>
            <RefreshCw size={15} aria-hidden="true" />
            {copyText('Thử lại')}
          </button>
        </div>
      )}

      {model && (
        <>
          <WorkflowDiagram
            model={model}
            selectedStepIndex={selectedStepIndex}
            onSelectStep={setSelectedStepIndex}
            bannerAction={activeTask ? (
              <button
                type="button"
                className={model.isStuck ? 'button-danger' : 'button-secondary'}
                onClick={() => onOpenDetail?.(activeTask)}
              >
                <ExternalLink size={15} aria-hidden="true" />
                {copyText('Mở hồ sơ xử lý')}
              </button>
            ) : null}
          />

          <section className="wf-bottom-grid">
            <div className="wf-panel">
              <p className="wf-section-eyebrow">
                <SlidersHorizontal size={14} aria-hidden="true" />
                {copyText('Điều khiển & Giám sát')}
              </p>

              <div className="wf-control-actions">
                {activeTask && (
                  <button
                    type="button"
                    className="button-primary"
                    onClick={() => onOpenDetail?.(activeTask)}
                  >
                    <ExternalLink size={15} aria-hidden="true" />
                    {copyText('Mở hồ sơ xử lý chi tiết')}
                  </button>
                )}

                <button
                  type="button"
                  className="button-secondary"
                  disabled={detailState.loading}
                  onClick={() => setReloadTick(value => value + 1)}
                >
                  <RefreshCw size={15} aria-hidden="true" />
                  {copyText(detailState.loading ? 'Đang cập nhật…' : 'Làm mới tiến độ')}
                </button>
              </div>

              <WorkflowActivityLog logs={model.logs} />
            </div>

            <WorkflowStepDetail model={model} stepIndex={selectedStepIndex} />
          </section>
        </>
      )}
    </div>
  );
}
