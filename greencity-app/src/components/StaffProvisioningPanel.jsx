import React, { useState } from 'react';
import { message as copyText, phrase } from '../preferences/messages.js';
import { Badge, Field, State, usePortalCommand, usePortalData, when } from './PortalPanels';
import './StaffProvisioningPanel.css';

const root = '/staff-provisioning';
const roles = {
  commercial_manager: 'Phòng Kinh doanh',
  cskh: 'Chăm sóc khách hàng', accountant: 'Kế toán', technical_lead: 'Trưởng kỹ thuật',
  technician: 'Kỹ thuật viên', security: 'An ninh', cleaning: 'Vệ sinh môi trường',
};
const deliveryLabels = {
  NOT_CONFIGURED: 'Chưa gửi hướng dẫn kích hoạt', SENDING: 'Đang gửi email',
  SENT: 'Đã gửi email', FAILED: 'Gửi email chưa thành công', COUNTER: 'Đã cấp mã trực tiếp',
};

export function StaffProvisioningPanel({ client, initiallyOpen = false }) {
  const options = usePortalData(client, root + '/options');
  const [open, setOpen] = useState(initiallyOpen);
  const allowed = options.data?.scopes?.length > 0 || options.data?.can_designate;
  if (!allowed) return <State state={options} />;
  return <section className="surface staff-provisioning">
    <div className="staff-provisioning-heading">
      <div><h2>{copyText('Cấp tài khoản nhân viên')}</h2><p>{copyText('Mời nhân viên thuộc bộ phận và tòa nhà được giao phụ trách.')}</p></div>
      <button type="button" className="button-primary" aria-expanded={open} onClick={() => setOpen(!open)}>
        {copyText(open ? 'Đóng quản lý cấp tài khoản' : 'Quản lý cấp tài khoản')}
      </button>
    </div>
    {open && <StaffProvisioningWorkspace client={client} options={options} />}
  </section>;
}

function StaffProvisioningWorkspace({ client, options }) {
  const [tab, setTab] = useState('invite');
  return <div className="staff-provisioning-stack">
    <nav className="portal-tabs" aria-label={copyText('Cấp tài khoản nhân viên')}>
      <button type="button" className={tab === 'invite' ? 'button-primary' : 'button-secondary'} aria-pressed={tab === 'invite'}
        onClick={() => setTab('invite')}>{copyText('Mời và theo dõi nhân viên')}</button>
      {options.data.can_designate && <button type="button" className={tab === 'heads' ? 'button-primary' : 'button-secondary'} aria-pressed={tab === 'heads'}
        onClick={() => setTab('heads')}>{copyText('Chỉ định trưởng bộ phận')}</button>}
    </nav>
    {tab === 'invite' && <StaffInvitations client={client} options={options.data} />}
    {tab === 'heads' && options.data.can_designate && <HeadDesignation client={client} />}
  </div>;
}

function StaffInvitations({ client, options }) {
  const [username, setUsername] = useState('');
  const [page, setPage] = useState(1);
  const [selected, setSelected] = useState(null);
  const queue = usePortalData(client, root + '/invitations', { username, page });
  return <div className="staff-provisioning-stack">
    <InvitationForm client={client} scopes={options.scopes} onCreated={row => {
      setUsername(''); setPage(1); setSelected(row.id); queue.refresh();
    }} />
    <form className="staff-provisioning-actions" onSubmit={event => {
      event.preventDefault(); setUsername(new FormData(event.currentTarget).get('username').trim()); setPage(1); setSelected(null);
    }}>
      <Field label="Tra cứu theo tên đăng nhập" name="username" maxLength={100} />
      <button type="submit" className="button-secondary">{copyText('Tra cứu')}</button>
      <button type="button" className="button-text" onClick={queue.refresh}>{copyText('Làm mới')}</button>
    </form>
    <State state={queue} />
    {queue.data?.items?.length === 0 && <p>{copyText('Chưa có lời mời nhân viên trong phạm vi này.')}</p>}
    {queue.data?.items?.map(row => <article key={row.id} className="surface portal-record">
      <div className="staff-provisioning-heading">
        <div><h3>{row.full_name}</h3><p>{row.username} · {copyText(roles[row.role])} · {row.building_name}</p></div>
        {row.status === 'USED' ? <strong>{copyText('Đã kích hoạt')}</strong> : <Badge status={row.status} />}
      </div>
      <p>{row.email} · {copyText(deliveryLabels[row.delivery_status])}</p>
      {row.status !== 'USED' && <p>{copyText('Hạn kích hoạt')} · {when(row.expires_at)}</p>}
      {row.can_onboard && <>
        <button type="button" className="button-secondary" aria-expanded={selected === row.id}
          onClick={() => setSelected(selected === row.id ? null : row.id)}>{copyText('Tiếp nhận nhân viên')}</button>
        {selected === row.id && <StaffOnboarding client={client} row={row} />}
      </>}
      {['PENDING', 'SENT', 'EXPIRED'].includes(row.status) && <>
        <button type="button" className="button-secondary" aria-expanded={selected === row.id}
          onClick={() => setSelected(selected === row.id ? null : row.id)}>{copyText('Hướng dẫn kích hoạt')}</button>
        {selected === row.id && <InvitationDelivery key={row.version} client={client} row={row} emailEnabled={options.email_enabled} onChange={queue.refresh} />}
      </>}
    </article>)}
    {(page > 1 || queue.data?.has_more) && <div className="staff-provisioning-actions">
      <button type="button" className="button-secondary" disabled={page === 1 || queue.loading} onClick={() => { setPage(page - 1); setSelected(null); }}>{copyText('Trang trước')}</button>
      <span>{phrase('Trang {0}', page)}</span>
      <button type="button" className="button-secondary" disabled={!queue.data?.has_more || queue.loading} onClick={() => { setPage(page + 1); setSelected(null); }}>{copyText('Trang sau')}</button>
    </div>}
  </div>;
}

const profileFields = { team: 'Tổ công tác', position: 'Vị trí công việc', territory: 'Địa bàn phụ trách' };

function StaffOnboarding({ client, row }) {
  const path = `${root}/invitations/${row.id}/onboarding`;
  const state = usePortalData(client, path);
  const command = usePortalCommand(client, state.refresh);
  const { profile, choices, shifts } = state.data || {};
  const formAvailable = state.data && (!profile || profile.editable);
  const missingCatalog = formAvailable && Object.keys(profileFields).some(field => !choices[field]?.length);

  return <section className="portal-detail staff-provisioning-stack" aria-label={copyText('Tiếp nhận nhân viên')}>
    <h4>{copyText('Hồ sơ nhân sự')}</h4>
    <State state={state} /><State state={command} />
    {profile && <Badge status={profile.status} />}
    {profile?.status === 'SUBMITTED' && <div className="staff-provisioning-actions">
      <p>{copyText('Hồ sơ đang chờ Giám đốc hoặc quản trị viên duyệt để có thể phân ca.')}</p>
      <button type="button" className="button-text" onClick={state.refresh}>{copyText('Làm mới')}</button>
    </div>}
    {profile && !profile.editable && ['DRAFT', 'REJECTED'].includes(profile.status) &&
      <p>{copyText('Liên hệ người lập để hoàn tất hồ sơ nhân sự đang có.')}</p>}
    {missingCatalog && <p>{copyText('Tòa nhà cần danh mục tổ công tác, vị trí và địa bàn đã được duyệt trước khi gửi hồ sơ.')}</p>}
    {formAvailable && !missingCatalog && <form className="staff-provisioning-stack" onSubmit={event => {
      event.preventDefault();
      const values = Object.fromEntries(new FormData(event.currentTarget));
      command.run(path, { ...values, expected_version: profile?.version ?? null,
        skills: values.skills.split(/[,\n]/).map(skill => skill.trim()).filter(Boolean) });
    }}>
      <div className="registration-grid">
        {Object.entries(profileFields).map(([field, label]) => <Field key={field} label={label}>
          <select name={field} defaultValue={profile?.[field] || (choices[field].length === 1 ? choices[field][0].code : '')} required>
            <option value="">{copyText('Chọn một mục')}</option>
            {choices[field].map(entry => <option key={entry.code} value={entry.code}>{entry.name}</option>)}
          </select>
        </Field>)}
        <Field label="Kỹ năng (cách nhau bằng dấu phẩy)" name="skills" defaultValue={profile?.skills.join(', ')} required maxLength={2000} />
      </div>
      <button type="submit" className="button-primary" disabled={command.busy}>{copyText('Gửi duyệt hồ sơ nhân sự')}</button>
    </form>}
    {profile?.status === 'APPROVED' && <>
      <h4>{copyText('Phân ca làm việc')}</h4>
      {shifts.map(shift => <div key={shift.id} className="staff-provisioning-actions">
        <span>{when(shift.starts_at)} – {when(shift.ends_at)} · {shift.task}</span><Badge status={shift.status} />
      </div>)}
      {shifts.length > 0 && <button type="button" className="button-text" onClick={state.refresh}>{copyText('Làm mới')}</button>}
      <form className="staff-provisioning-stack" onSubmit={event => {
        event.preventDefault();
        const values = Object.fromEntries(new FormData(event.currentTarget));
        command.run(path + '/shift', { ...values, starts_at: new Date(values.starts_at).toISOString(),
          ends_at: new Date(values.ends_at).toISOString() });
      }}>
        <div className="registration-grid">
          <Field label="Giờ bắt đầu ca" name="starts_at" type="datetime-local" required />
          <Field label="Giờ kết thúc ca" name="ends_at" type="datetime-local" required />
          <Field label="Kỹ năng yêu cầu"><select name="required_skill" defaultValue={profile.skills.length === 1 ? profile.skills[0] : ''} required>
            <option value="">{copyText('Chọn một mục')}</option>
            {profile.skills.map(skill => <option key={skill}>{skill}</option>)}
          </select></Field>
          <Field label="Nhiệm vụ trong ca" name="task" minLength={3} maxLength={2000} required />
        </div>
        <button type="submit" className="button-primary" disabled={command.busy}>{copyText('Gửi duyệt ca làm việc')}</button>
      </form>
    </>}
  </section>;
}

function InvitationForm({ client, scopes, onCreated }) {
  const [building, setBuilding] = useState(scopes[0]?.building_id || '');
  const command = usePortalCommand(client);
  const scope = scopes.find(item => item.building_id === building);
  return <form className="portal-form staff-provisioning-stack" onSubmit={async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const row = await command.run('/control/invitations', Object.fromEntries(new FormData(form)));
    if (row) { form.reset(); onCreated(row); }
  }}>
    <h3>{copyText('Tạo lời mời nhân viên')}</h3>
    <State state={command} />
    <fieldset className="portal-grid staff-provisioning-fields" disabled={command.busy}>
      <Field label="Tòa nhà phụ trách"><select name="building_id" required value={building} onChange={event => setBuilding(event.target.value)}>
        {scopes.map(item => <option key={item.building_id} value={item.building_id}>{item.building_name}</option>)}
      </select></Field>
      <Field label="Bộ phận và vai trò"><select key={building} name="role" required>
        {scope?.roles.map(role => <option key={role} value={role}>{copyText(roles[role])}</option>)}
      </select></Field>
      <Field label="Họ và tên nhân viên" name="full_name" minLength={3} maxLength={200} autoComplete="off" required />
      <Field label="Tên đăng nhập nhân viên" name="username" pattern={'[a-zA-Z0-9_.\\-]{3,100}'} autoComplete="off" required />
      <Field label="Email nhân viên" name="email" type="email" maxLength={254} autoComplete="off" required />
      <Field label="Căn cứ tiếp nhận nhân viên" name="verification_reference" minLength={3} maxLength={300} required />
    </fieldset>
    <p>{copyText('Nhân viên tự đặt mật khẩu khi kích hoạt. Tài khoản hoạt động sau khi hoàn tất bước này.')}</p>
    <button className="button-primary" type="submit" disabled={command.busy || !scope?.roles?.length}>{copyText('Tạo lời mời')}</button>
  </form>;
}

function InvitationDelivery({ client, row, emailEnabled, onChange }) {
  const [issued, setIssued] = useState(null);
  const [version, setVersion] = useState(row.version);
  const command = usePortalCommand(client);
  if (issued) return <div className="portal-detail staff-provisioning-stack" role="status">
    <p>{copyText('Giao mã trực tiếp sau khi đối chiếu nhân viên. Mã dùng một lần và có hiệu lực một giờ.')}</p>
    <Field label="Tên đăng nhập nhân viên" readOnly value={row.username} />
    <Field label="Mã lời mời nhân viên" readOnly value={row.id} />
    <Field label="Mã kích hoạt nhân viên" readOnly value={issued.token} />
    <button type="button" className="button-secondary" onClick={() => { setIssued(null); onChange(); }}>{copyText('Ẩn mã và làm mới')}</button>
  </div>;
  return <form className="portal-action-form staff-provisioning-stack" onSubmit={async event => {
    event.preventDefault();
    const action = event.nativeEvent.submitter.value;
    const reason = new FormData(event.currentTarget).get('reason');
    const body = { expected_version: version, reason };
    const path = action === 'EMAIL' ? '/control/invitations/' + row.id + '/send' : root + '/invitations/' + row.id + '/' + action.toLowerCase();
    if (action === 'EMAIL') body.action = 'SEND';
    if (action === 'COUNTER') body.verification_reference = reason;
    const result = await command.run(path, body);
    if (result) {
      setVersion(result.version);
      if (result.token) setIssued(result);
      else onChange();
    }
  }}>
    <State state={command} />
    <Field label="Căn cứ giao mã hoặc lý do xử lý" name="reason" minLength={3} maxLength={300} required />
    <div className="staff-provisioning-actions">
      <button type="submit" value="COUNTER" className="button-primary" disabled={command.busy}>{copyText('Cấp mã trực tiếp')}</button>
      {emailEnabled && <button type="submit" value="EMAIL" className="button-secondary" disabled={command.busy}>{copyText('Gửi liên kết qua email')}</button>}
      <button type="submit" value="REVOKE" className="button-text" disabled={command.busy}>{copyText('Thu hồi lời mời')}</button>
    </div>
    {!emailEnabled && <p>{copyText('Gửi email đang tắt. Có thể giao mã kích hoạt trực tiếp cho nhân viên.')}</p>}
  </form>;
}

function HeadDesignation({ client }) {
  const [username, setUsername] = useState('');
  const [query, setQuery] = useState('');
  const state = usePortalData(client, root + '/heads', { username: query }, Boolean(query));
  const command = usePortalCommand(client, state.refresh);
  return <div className="staff-provisioning-stack">
    <p>{copyText('Tra cứu tài khoản đang làm việc để giao hoặc thu hồi quyền cấp tài khoản cùng bộ phận. Trưởng kỹ thuật đã có quyền cấp tài khoản kỹ thuật viên trong tòa phụ trách.')}</p>
    <form className="staff-provisioning-actions" onSubmit={event => { event.preventDefault(); setQuery(username.trim()); }}>
      <Field label="Tên đăng nhập trưởng bộ phận" value={username} onChange={event => setUsername(event.target.value)} minLength={3} maxLength={100} required />
      <button className="button-secondary" type="submit">{copyText('Tra cứu')}</button>
    </form>
    <State state={state} /><State state={command} />
    {query && state.data?.items?.length === 0 && <p>{copyText('Không tìm thấy vai trò phù hợp trong khu đang mở.')}</p>}
    {state.data?.items?.map(row => <form key={row.id} className="surface portal-form staff-provisioning-stack" onSubmit={event => {
      event.preventDefault();
      command.run(root + '/heads/' + row.id, { enabled: !row.can_provision_staff,
        reason: new FormData(event.currentTarget).get('reason') });
    }}>
      <h3>{row.full_name} · {row.username}</h3>
      <p>{copyText(roles[row.role])} · {row.building_name || copyText('Toàn khu đang mở')}</p>
      <p>{copyText(row.can_provision_staff ? 'Được quyền cấp tài khoản cùng bộ phận' : 'Chưa được quyền cấp tài khoản cùng bộ phận')}</p>
      <Field label="Căn cứ chỉ định hoặc thu hồi" name="reason" minLength={3} maxLength={300} required />
      <button className="button-secondary" type="submit" disabled={command.busy}>
        {copyText(row.can_provision_staff ? 'Thu hồi quyền cấp tài khoản' : 'Giao quyền trưởng bộ phận')}
      </button>
    </form>)}
  </div>;
}

export function initialStaffActivation() {
  const fragment = globalThis.location?.hash || '';
  if (!fragment.startsWith('#/staff-activation?')) return null;
  const params = new URLSearchParams(fragment.slice(fragment.indexOf('?') + 1));
  const identifier = params.get('invitation') || '';
  const token = params.get('token') || '';
  return {
    identifier: /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(identifier) ? identifier : '',
    token: /^[A-Za-z0-9_\-]{32,200}$/.test(token) ? token : '',
  };
}

export function initialMerchantActivation() {
  const fragment = globalThis.location?.hash || '';
  if (!fragment.startsWith('#/merchant-activation?')) return null;
  const params = new URLSearchParams(fragment.slice(fragment.indexOf('?') + 1));
  const identifier = params.get('invitation') || '';
  const token = params.get('token') || '';
  return {
    identifier: /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(identifier) ? identifier : '',
    token: /^[A-Za-z0-9_\-]{32,200}$/.test(token) ? token : '',
  };
}

export function MerchantInvitationActivation({ client, initial }) {
  const [result, setResult] = useState(null);
  const [state, setState] = useState({});
  const [mismatch, setMismatch] = useState(false);
  if (result) return <div className="staff-provisioning-stack" role="status">
    <p>{copyText('Đã kích hoạt tài khoản kinh doanh và liên kết cơ sở thành công. Dùng tên đăng nhập và mật khẩu vừa đặt để vào Cổng Đơn vị kinh doanh.')}</p>
    {result.username && <Field label="Tên đăng nhập đơn vị kinh doanh" readOnly value={result.username} />}
  </div>;
  return <form className="portal-form staff-provisioning-stack" onSubmit={async event => {
    event.preventDefault();
    if (state.loading) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    setMismatch(values.password !== values.confirm);
    if (values.password !== values.confirm) return;
    let identifier = (values.identifier || '').trim();
    let token = (values.token || '').trim();
    if (identifier.includes(':') && !token) {
      const [idPart, tokenPart] = identifier.split(':', 2);
      identifier = idPart.trim();
      token = (tokenPart || '').trim();
    }
    setState({ loading: true });
    try { setResult(await client.acceptInvitation(identifier, token, values.password)); setState({}); }
    catch (error) { setState({ error }); }
  }}>
    <p className="context-note">{copyText('Nhập Mã lời mời và Mã kích hoạt nhận trực tiếp trên Phiếu bàn giao tại quầy Phòng Kinh doanh.')}</p>
    <State state={state} />
    {mismatch && <p role="alert">{copyText('Mật khẩu nhập lại chưa khớp.')}</p>}
    {initial?.identifier ? <input type="hidden" name="identifier" value={initial.identifier} />
      : <Field label="Mã phiếu lời mời kinh doanh" name="identifier" required maxLength={250} />}
    {initial?.token ? <input type="hidden" name="token" value={initial.token} />
      : <Field label="Mã kích hoạt nhận tại quầy" name="token" type="password" autoComplete="off" minLength={32} maxLength={200} required />}
    <Field label="Mật khẩu mới" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required />
    <Field label="Nhập lại mật khẩu" name="confirm" type="password" autoComplete="new-password" minLength={12} maxLength={128} required />
    <button type="submit" className="button-primary" disabled={state.loading}>{copyText('Kích hoạt tài khoản kinh doanh')}</button>
  </form>;
}

export function StaffInvitationActivation({ client, initial }) {
  const [result, setResult] = useState(null);
  const [state, setState] = useState({});
  const [mismatch, setMismatch] = useState(false);
  if (result) return <div className="staff-provisioning-stack" role="status">
    <p>{copyText('Đã kích hoạt tài khoản nhân viên. Dùng tên đăng nhập và mật khẩu vừa đặt để đăng nhập.')}</p>
    {result.username && <Field label="Tên đăng nhập nhân viên" readOnly value={result.username} />}
  </div>;
  return <form className="portal-form staff-provisioning-stack" onSubmit={async event => {
    event.preventDefault();
    if (state.loading) return;
    const values = Object.fromEntries(new FormData(event.currentTarget));
    setMismatch(values.password !== values.confirm);
    if (values.password !== values.confirm) return;
    setState({ loading: true });
    try { setResult(await client.acceptInvitation(values.identifier.trim(), values.token.trim(), values.password)); setState({}); }
    catch (error) { setState({ error }); }
  }}>
    <State state={state} />
    {mismatch && <p role="alert">{copyText('Mật khẩu nhập lại chưa khớp.')}</p>}
    {initial?.identifier ? <input type="hidden" name="identifier" value={initial.identifier} />
      : <Field label="Mã lời mời nhân viên" name="identifier" required maxLength={36} />}
    {initial?.token ? <input type="hidden" name="token" value={initial.token} />
      : <Field label="Mã kích hoạt nhân viên" name="token" type="password" autoComplete="off" minLength={32} maxLength={200} required />}
    <Field label="Mật khẩu mới" name="password" type="password" autoComplete="new-password" minLength={12} maxLength={128} required />
    <Field label="Nhập lại mật khẩu" name="confirm" type="password" autoComplete="new-password" minLength={12} maxLength={128} required />
    <button type="submit" className="button-primary" disabled={state.loading}>{copyText('Kích hoạt tài khoản nhân viên')}</button>
  </form>;
}
