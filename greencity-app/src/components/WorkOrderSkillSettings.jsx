import React, { useState } from 'react';
import { message as copyText, messageLocale, phrase } from '../preferences/messages.js';
import { Field, State, usePortalCommand, usePortalData } from './PortalPanels';

const path = '/operations/work-order-skills';
const reviewKey = row => `${row.profile_id}:${row.original_skill}`;

function SkillEditor({ field, initialCode, skills, onSave, busy, emptyLabel, valueKey = 'skill_code' }) {
  const [skillCode, setSkillCode] = useState(initialCode || '');
  const [reason, setReason] = useState('');
  return <form className="portal-action-form" onSubmit={event => {
    event.preventDefault();
    onSave({ [valueKey]: skillCode || null, reason: reason.trim() });
  }}>
    <Field label={copyText(field)}>
      <select value={skillCode} onChange={event => setSkillCode(event.target.value)} disabled={busy}>
        <option value="">{copyText(emptyLabel)}</option>
        {initialCode && !skills.some(skill => skill.code === initialCode) &&
          <option value={initialCode} disabled>{initialCode}</option>}
        {skills.map(skill => <option key={skill.code} value={skill.code}>{skill.name} · {skill.code}</option>)}
      </select>
    </Field>
    <Field label={copyText('Lý do thay đổi')} value={reason} onChange={event => setReason(event.target.value)}
      minLength={3} maxLength={500} required disabled={busy} />
    <button type="submit" className="button-primary"
      disabled={busy || skillCode === (initialCode || '') || reason.trim().length < 3}>
      {copyText('Lưu thay đổi')}
    </button>
  </form>;
}

function DispatchMeasurements({ metrics }) {
  const number = new Intl.NumberFormat(messageLocale(), { maximumFractionDigits: 2 });
  const format = value => value == null ? copyText('Chưa đủ dữ liệu') : number.format(value);
  const suggested = metrics.suggested;
  return <details>
    <summary>{copyText('Hiệu quả phân công trong 30 ngày')}</summary>
    <p>{phrase('{0} lượt giao có gợi ý đã hiển thị', suggested.with_recommendations)}</p>
    <p>{phrase('Tỷ lệ chọn trong ba gợi ý: {0}', suggested.top_three_acceptance_percent == null
      ? format(null) : `${format(suggested.top_three_acceptance_percent)}%`)}</p>
    <p>{phrase('Thời gian giao trung bình khi có gợi ý (phút): {0}',
      format(suggested.mean_assignment_seconds == null ? null : suggested.mean_assignment_seconds / 60))}</p>
    {metrics.enabled_without_preview > 0 && <p>{phrase('{0} lượt bật tính năng nhưng chưa ghi nhận gợi ý',
      metrics.enabled_without_preview)}</p>}
    <p>{phrase('Thời gian đối chứng khi tắt gợi ý (phút): {0}',
      format(metrics.baseline.mean_assignment_seconds == null ? null : metrics.baseline.mean_assignment_seconds / 60))}</p>
    <p>{phrase('Mức giảm thời gian giao: {0}', metrics.assignment_time_improvement_percent == null
      ? format(null) : `${format(metrics.assignment_time_improvement_percent)}%`)}</p>
    <p>{phrase('Độ lệch tải trước và sau khi giao: {0} → {1}',
      format(suggested.mean_workload_stddev_before), format(suggested.mean_workload_stddev_after))}</p>
  </details>;
}

export function WorkOrderSkillSettings({ client, buildingId }) {
  const [open, setOpen] = useState(false);
  const [categoryId, setCategoryId] = useState('');
  const [selectedSkill, setSelectedSkill] = useState('');
  const [selectedAssetType, setSelectedAssetType] = useState('');
  const [selectedAsset, setSelectedAsset] = useState('');
  const state = usePortalData(client, path, { building_id: buildingId }, open && Boolean(buildingId));
  const command = usePortalCommand(client, state.refresh);
  const data = state.data;
  const category = data?.categories.find(item => item.id === categoryId);
  const review = data?.staff_skill_review.find(item => reviewKey(item) === selectedSkill);
  const assetTypes = data?.asset_types || [];
  const assetType = assetTypes.find(item => item.code === selectedAssetType);
  const asset = data?.assets?.find(item => item.id === selectedAsset);
  const unreviewedCount = data?.staff_skill_review.filter(item => !item.mapped_code ||
    !data.skills.some(skill => skill.code === item.mapped_code)).length;

  return <details className="surface portal-detail" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary>{copyText('Chuyên môn cho phiếu kỹ thuật')}</summary>
    {!buildingId && <p>{copyText('Chọn một tòa nhà để cấu hình chuyên môn.')}</p>}
    <State state={state} />
    <State state={command} />
    {buildingId && <button type="button" className="button-text" onClick={state.refresh}
      disabled={command.busy || state.loading}>{copyText('Tải lại cấu hình')}</button>}
    {data && <>
      {data.skills.length === 0 && <p>{copyText('Tòa nhà chưa có mã kỹ năng đang hiệu lực để lựa chọn.')}</p>}
      <h3>{copyText('Chuyên môn theo loại yêu cầu')}</h3>
      <p>{copyText('Khi quy tắc thay đổi, các phiếu đang chờ nhận thuộc loại yêu cầu này cần được giao lại.')}</p>
      <Field label={copyText('Loại yêu cầu')}>
        <select value={categoryId} onChange={event => setCategoryId(event.target.value)} disabled={command.busy}>
          <option value="">{copyText('Chọn loại yêu cầu')}</option>
          {data.categories.map(item => <option key={item.id} value={item.id}>{item.name}</option>)}
        </select>
      </Field>
      {category && <SkillEditor key={`category:${category.id}:${category.requirement.version}`}
        field="Chuyên môn bắt buộc" emptyLabel="Chưa cấu hình chuyên môn" skills={data.skills}
        initialCode={category.requirement.code} busy={command.busy} onSave={values =>
          command.run(`${path}/${buildingId}/categories/${category.id}`,
            { ...values, expected_version: category.requirement.version })} />}
      <h3>{copyText('Chuyên môn theo loại thiết bị')}</h3>
      {assetTypes.length === 0 && <p>{copyText('Hãy duyệt danh mục loại thiết bị của tòa nhà để cấu hình.')}</p>}
      {assetTypes.length > 0 && <Field label={copyText('Loại thiết bị')}>
        <select value={selectedAssetType} onChange={event => setSelectedAssetType(event.target.value)} disabled={command.busy}>
          <option value="">{copyText('Chọn loại thiết bị')}</option>
          {assetTypes.map(item => <option key={item.code} value={item.code}>{item.name}</option>)}
        </select>
      </Field>}
      {assetType && <SkillEditor key={`asset-type:${assetType.code}:${assetType.requirement.version}`}
        field="Chuyên môn bắt buộc cho thiết bị" emptyLabel="Chưa cấu hình chuyên môn"
        skills={assetType.active ? data.skills : []} initialCode={assetType.requirement.code}
        busy={command.busy} onSave={values => command.run(`${path}/${buildingId}/asset-types`,
          { ...values, asset_type_code: assetType.code, expected_version: assetType.requirement.version })} />}
      {data.assets?.length > 0 && <Field label={copyText('Thiết bị cần phân loại')}>
        <select value={selectedAsset} onChange={event => setSelectedAsset(event.target.value)} disabled={command.busy}>
          <option value="">{copyText('Chọn thiết bị')}</option>
          {data.assets.map(item => <option key={item.id} value={item.id}>{item.code} · {item.name}</option>)}
        </select>
      </Field>}
      {asset && <SkillEditor key={`asset:${asset.id}:${asset.version}`} field="Loại thiết bị đã xác nhận"
        emptyLabel="Chưa phân loại" valueKey="asset_type_code" initialCode={asset.asset_type_code}
        skills={assetTypes.filter(item => item.active)} busy={command.busy}
        onSave={values => command.run(`${path}/assets/${asset.id}/type`,
          { ...values, expected_version: asset.version })} />}
      <h3>{copyText('Đối chiếu kỹ năng trong hồ sơ nhân sự')}</h3>
      <p>{phrase('Số kỹ năng cần đối chiếu: {0}', unreviewedCount)}</p>
      {data.staff_skill_review.length > 0 && <Field label={copyText('Kỹ năng trong hồ sơ')}>
        <select value={selectedSkill} onChange={event => setSelectedSkill(event.target.value)} disabled={command.busy}>
          <option value="">{copyText('Chọn kỹ năng trong hồ sơ')}</option>
          {data.staff_skill_review.map(item => <option key={reviewKey(item)} value={reviewKey(item)}>
            {item.title} · {item.original_skill} · {item.mapped_code || copyText('Chưa đối chiếu')}
          </option>)}
        </select>
      </Field>}
      {review && <SkillEditor key={`staff:${reviewKey(review)}:${review.version}`}
        field="Mã kỹ năng đã xác nhận" emptyLabel="Chưa đối chiếu" skills={review.can_map ? data.skills : []}
        initialCode={review.mapped_code} busy={command.busy} onSave={values =>
          command.run(`${path}/staff/${review.profile_id}`,
            { ...values, expected_version: review.version, original_skill: review.original_skill })} />}
      {data.dispatch_metrics && <DispatchMeasurements metrics={data.dispatch_metrics} />}
    </>}
  </details>;
}
