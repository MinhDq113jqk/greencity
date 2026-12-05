import React, { useEffect, useState } from 'react';
import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ClipboardList,
  Clock,
  Headphones,
  ShieldCheck,
  Sparkles,
  User,
  Wrench,
  XCircle,
  Zap,
} from 'lucide-react';
import { message as copyText, phrase } from '../preferences/messages.js';
import './WorkflowMonitor.css';

const STEP_ICON_MAP = {
  resident: User,
  cskh: Headphones,
  technical_lead: ClipboardList,
  technician: Wrench,
  cleaning: Sparkles,
  security: ShieldCheck,
  complete: CheckCircle2,
};

function iconForStep(step) {
  return STEP_ICON_MAP[step?.iconKey] || ClipboardList;
}

const STATUS_BADGES = {
  completed: 'Đã hoàn thành',
  active: 'Đang thực hiện',
  stuck: 'Đang kẹt / Cảnh báo',
  pending: 'Chưa tới lượt',
  cancelled: 'Đã hủy',
};

function connectorType(currentStatus, nextStatus) {
  if (currentStatus === 'completed' && nextStatus === 'completed') return 'completed';
  if (currentStatus === 'completed' && nextStatus === 'active') return 'active';
  if (currentStatus === 'completed' && nextStatus === 'stuck') return 'stuck';
  return 'pending';
}

export function WorkflowAlertBanner({ model, action }) {
  if (!model) return null;
  const activeStep = model.steps[model.currentStep] || model.steps[0];

  if (model.alertTone === 'stuck') {
    return (
      <div className="wf-banner wf-banner-stuck" role="status">
        <div className="wf-banner-main">
          <div className="wf-banner-icon" aria-hidden="true">
            <AlertTriangle size={20} />
          </div>
          <div className="wf-banner-copy">
            <div className="wf-banner-title-row">
              <span className="wf-banner-tag">{copyText('Cảnh báo điểm kẹt')}</span>
              <span className="wf-banner-title">
                {phrase('Đang tắc nghẽn tại Bước {0}: {1}', activeStep.index + 1, copyText(activeStep.name))}
              </span>
              {model.stuckDuration && <span className="wf-banner-duration">{copyText(model.stuckDuration)}</span>}
            </div>
            <p className="wf-banner-desc">
              <strong>{copyText('Phụ trách:')}</strong> {copyText(activeStep.assignee)} ·{' '}
              <strong>{copyText('Lý do:')}</strong> {copyText(model.stuckReason)}
            </p>
          </div>
        </div>
        {action}
      </div>
    );
  }

  if (model.alertTone === 'completed') {
    return (
      <div className="wf-banner wf-banner-completed" role="status">
        <div className="wf-banner-main">
          <div className="wf-banner-icon" aria-hidden="true">
            <CheckCircle2 size={20} />
          </div>
          <div className="wf-banner-copy">
            <span className="wf-banner-title">{copyText('Quy trình đã hoàn thành 100%')}</span>
            <p className="wf-banner-desc">
              {phrase('Yêu cầu {0} đã được nghiệm thu, công bố kết quả và đóng hoàn tất.', model.code)}
            </p>
          </div>
        </div>
        {action}
      </div>
    );
  }

  if (model.alertTone === 'cancelled') {
    return (
      <div className="wf-banner wf-banner-cancelled" role="status">
        <div className="wf-banner-main">
          <div className="wf-banner-icon" aria-hidden="true">
            <XCircle size={20} />
          </div>
          <div className="wf-banner-copy">
            <span className="wf-banner-title">{copyText('Yêu cầu đã hủy')}</span>
            <p className="wf-banner-desc">
              {phrase('Yêu cầu {0} đã kết thúc ở trạng thái hủy.', model.code)}
            </p>
          </div>
        </div>
        {action}
      </div>
    );
  }

  return (
    <div className="wf-banner wf-banner-active" role="status">
      <div className="wf-banner-main">
        <div className="wf-banner-icon" aria-hidden="true">
          <Zap size={19} />
        </div>
        <div className="wf-banner-copy">
          <span className="wf-banner-title">
            {phrase('Đang xử lý tại Bước {0}: {1}', activeStep.index + 1, copyText(activeStep.name))}
          </span>
          <p className="wf-banner-desc">
            {copyText('Phụ trách:')} <strong>{copyText(activeStep.assignee)}</strong> · {copyText(model.slaSummary)}
          </p>
        </div>
      </div>
      {action}
    </div>
  );
}

export function WorkflowStepDetail({ model, stepIndex }) {
  if (!model) return null;
  const totalSteps = model.totalSteps || model.steps.length;
  const step = model.steps[stepIndex] || model.steps[model.currentStep] || model.steps[0];
  const Icon = iconForStep(step);
  const isStuck = step.status === 'stuck';

  return (
    <div className="wf-panel" aria-label={phrase('Chi tiết bước {0}', step.index + 1)}>
      <div className="wf-detail-header">
        <div className="wf-detail-title-group">
          <div className="wf-detail-icon" aria-hidden="true">
            <Icon size={20} />
          </div>
          <div>
            <div className="wf-step-num">{phrase('Chi tiết Bước {0}/{1}', step.index + 1, totalSteps)}</div>
            <p className="wf-detail-heading">
              {copyText(step.name)} <span>— {copyText(step.subtitle)}</span>
            </p>
          </div>
        </div>
        <span className={`wf-step-badge is-${step.status}`}>{copyText(STATUS_BADGES[step.status] || step.status)}</span>
      </div>

      <div className="wf-detail-grid">
        <div className="wf-detail-box">
          <span className="wf-detail-label">{copyText('Nhân sự phụ trách')}</span>
          <span className="wf-detail-value">{copyText(step.assignee)}</span>
          <span className="wf-detail-sub">{copyText(step.role)}</span>
        </div>
        <div className="wf-detail-box">
          <span className="wf-detail-label">{copyText('Thời gian xử lý / Cập nhật')}</span>
          <span className={`wf-detail-value ${isStuck ? 'is-stuck' : ''}`}>{copyText(step.time)}</span>
          <span className="wf-detail-sub">{copyText(model.slaSummary)}</span>
        </div>
      </div>

      <div className="wf-detail-box">
        <span className="wf-detail-label">{copyText('Ghi chú công việc')}</span>
        <p className="wf-detail-note">{copyText(step.note)}</p>
      </div>

      {isStuck && model.stuckReason && (
        <div className="wf-stuck-callout" role="alert">
          <strong>{copyText('Lý do tắc nghẽn (Bottleneck)')}</strong>
          <p>{copyText(model.stuckReason)}</p>
        </div>
      )}
    </div>
  );
}

export function WorkflowActivityLog({ logs = [] }) {
  return (
    <div className="wf-log-box">
      <p className="wf-section-eyebrow">
        <Clock size={14} aria-hidden="true" />
        {copyText('Nhật ký luồng gần nhất')}
      </p>
      {logs.length === 0 ? (
        <p className="wf-detail-sub">{copyText('Chưa có sự kiện chuyển bước nào được ghi nhận.')}</p>
      ) : (
        <ul className="wf-log-list">
          {logs.map(item => (
            <li key={item.id}>
              <span className="wf-log-dot" aria-hidden="true" />
              <span>
                <span className="wf-log-time">{item.time}</span> — {copyText(item.summary)}
                {item.actor ? ` (${copyText(item.actor)})` : ''}
                {item.reason ? `: ${item.reason}` : ''}
              </span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

export function WorkflowDiagram({
  model,
  selectedStepIndex,
  onSelectStep,
  compact = false,
  showBanner = true,
  bannerAction = null,
}) {
  const totalSteps = model ? (model.totalSteps || model.steps.length) : 5;
  const defaultStep = model ? (model.isCompleted ? totalSteps - 1 : model.currentStep) : 0;
  const [internalStep, setInternalStep] = useState(compact ? null : defaultStep);

  useEffect(() => {
    if (selectedStepIndex === undefined && model) {
      setInternalStep(compact ? null : (model.isCompleted ? totalSteps - 1 : model.currentStep));
    }
  }, [model?.requestId, model?.currentStep, model?.isCompleted, selectedStepIndex, compact, totalSteps]);

  if (!model) return null;

  const activeStepIndex = selectedStepIndex !== undefined ? selectedStepIndex : internalStep;
  const chooseStep = idx => {
    if (onSelectStep) onSelectStep(idx);
    else setInternalStep(previous => (compact && previous === idx ? null : idx));
  };

  const progressText = model.isCompleted
    ? phrase('Hoàn thành: {0}/{0} bước', totalSteps)
    : model.isCancelled
      ? copyText('Đã hủy')
      : phrase('Tiến độ: {0}/{1} bước', model.completedCount, totalSteps);

  return (
    <div className="wf-monitor">
      {showBanner && <WorkflowAlertBanner model={model} action={bannerAction} />}

      <section
        className={`wf-diagram-card ${compact ? 'is-compact' : ''}`}
        aria-label={copyText('Biểu đồ tiến độ luồng công việc')}
      >
        <div className="wf-diagram-header">
          <div>
            <div className="wf-diagram-heading-row">
              {!compact && <span className="wf-code-badge">#{model.code}</span>}
              {model.routingDepartmentLabel && (
                <span className={`wf-dept-badge is-${String(model.routingDepartment || 'technical').toLowerCase()}`}>
                  {copyText(model.routingDepartmentLabel)}
                </span>
              )}
              {compact ? (
                <p className="wf-diagram-title">{copyText('Tiến độ luồng xử lý')}</p>
              ) : (
                <h3 className="wf-diagram-title">{model.title}</h3>
              )}
            </div>
            <p className="wf-diagram-meta">
              {compact
                ? `${model.location} · ${copyText(model.slaSummary)}`
                : `${model.location} · ${phrase('Tạo lúc: {0}', model.createdAt)}`}
            </p>
          </div>
          <span className={`wf-progress-pill is-${model.alertTone}`}>{progressText}</span>
        </div>

        <div className="wf-track">
          {model.steps.map((step, idx) => {
            const Icon = iconForStep(step);
            const isSelected = activeStepIndex === idx;
            const nextStep = model.steps[idx + 1];
            const lineKind = nextStep ? connectorType(step.status, nextStep.status) : null;

            return (
              <React.Fragment key={step.key}>
                <button
                  type="button"
                  onClick={() => chooseStep(idx)}
                  aria-pressed={isSelected}
                  className={`wf-step-node is-${step.status} ${isSelected ? 'is-selected' : ''}`}
                >
                  <div className="wf-node-circle-wrap">
                    {step.status === 'stuck' && (
                      <>
                        <span className="wf-radar-ring" aria-hidden="true" />
                        <span className="wf-radar-ring wf-radar-ring-delay" aria-hidden="true" />
                      </>
                    )}
                    <div className={`wf-node-circle is-${step.status}`} aria-hidden="true">
                      <Icon size={compact ? 19 : 22} />
                      {step.status === 'completed' && (
                        <span className="wf-check-overlay">
                          <Check size={12} strokeWidth={3} />
                        </span>
                      )}
                    </div>
                  </div>

                  <div className="wf-node-body">
                    <span className="wf-step-num">{phrase('Bước {0}', idx + 1)}</span>
                    <span className="wf-step-name">{copyText(step.name)}</span>
                    <span className="wf-step-sub">{copyText(step.subtitle)}</span>

                    <span className={`wf-step-badge is-${step.status}`}>
                      {step.status === 'completed' && copyText('✓ Hoàn thành')}
                      {step.status === 'active' && (
                        <>
                          <span className="wf-ping-wrap" aria-hidden="true">
                            <span className="wf-ping-outer" />
                            <span className="wf-ping-inner" />
                          </span>
                          {copyText('Đang xử lý')}
                        </>
                      )}
                      {step.status === 'stuck' && copyText('⚠ ĐANG KẸT')}
                      {step.status === 'pending' && copyText('Chưa tới')}
                      {step.status === 'cancelled' && copyText('Đã hủy')}
                    </span>

                    <span className="wf-step-person" title={copyText(step.assignee)}>
                      {copyText(step.assignee)}
                    </span>
                    <span className={`wf-step-time ${step.status === 'stuck' ? 'is-stuck' : ''}`}>
                      {copyText(step.time)}
                    </span>
                  </div>
                </button>

                {lineKind && (
                  <>
                    <div className="wf-connector-desktop" aria-hidden="true">
                      {lineKind === 'completed' && (
                        <svg className="wf-connector-svg" viewBox="0 0 80 24" preserveAspectRatio="none">
                          <line x1="0" y1="12" x2="72" y2="12" stroke="#10b981" strokeWidth="3" strokeLinecap="round" />
                          <polygon points="70,7 80,12 70,17" fill="#10b981" />
                        </svg>
                      )}
                      {lineKind === 'active' && (
                        <>
                          <svg className="wf-connector-svg" viewBox="0 0 80 24" preserveAspectRatio="none">
                            <line x1="0" y1="12" x2="72" y2="12" stroke="#2563eb" strokeWidth="3" className="wf-dash-flow" />
                            <polygon points="70,7 80,12 70,17" fill="#2563eb" />
                          </svg>
                          <span className="wf-orb-x" />
                        </>
                      )}
                      {lineKind === 'stuck' && (
                        <svg className="wf-connector-svg" viewBox="0 0 80 24" preserveAspectRatio="none">
                          <line x1="0" y1="12" x2="72" y2="12" stroke="#ef4444" strokeWidth="3" className="wf-dash-alert" />
                          <polygon points="70,7 80,12 70,17" fill="#ef4444" />
                        </svg>
                      )}
                      {lineKind === 'pending' && (
                        <svg className="wf-connector-svg" viewBox="0 0 80 24" preserveAspectRatio="none">
                          <line x1="0" y1="12" x2="72" y2="12" stroke="#94a3b8" strokeWidth="2" strokeDasharray="5 5" />
                          <polygon points="70,8 78,12 70,16" fill="#94a3b8" />
                        </svg>
                      )}
                    </div>

                    <div className="wf-connector-mobile" aria-hidden="true">
                      <div className={`wf-vline is-${lineKind}`}>
                        {lineKind === 'active' && <span className="wf-orb-y" />}
                      </div>
                    </div>
                  </>
                )}
              </React.Fragment>
            );
          })}
        </div>

        <div className="wf-diagram-footer">
          <div className="wf-inline-legend">
            <span><span className="wf-dot wf-dot-completed" />{copyText('Hoàn thành')}</span>
            <span><span className="wf-dot wf-dot-active" />{copyText('Đang thực hiện')}</span>
            <span><span className="wf-dot wf-dot-stuck" />{copyText('Đang kẹt / Cảnh báo SLA')}</span>
            <span><span className="wf-dot wf-dot-pending" />{copyText('Chưa tới')}</span>
          </div>
          <span className="wf-diagram-hint">
            {copyText('Nhấn vào từng bước trên biểu đồ để xem chi tiết nhân sự & ghi chú')}
          </span>
        </div>

        {compact && activeStepIndex !== null && (
          <WorkflowStepDetail model={model} stepIndex={activeStepIndex} />
        )}
      </section>
    </div>
  );
}
