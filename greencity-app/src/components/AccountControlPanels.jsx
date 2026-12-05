import { codeLabel, message as copyText, phrase } from "../preferences/messages.js";
import React, { useEffect, useState } from 'react';
import { Badge, Field, Page, Records, State, usePortalCommand, usePortalData, when } from './PortalPanels';
import { SUPPORTED_LANGUAGES, syncCachedPreferredLanguage, useTranslationOptions } from './TranslationControls';

const scopeLabels = { SELF: 'Bản thân', OWN_UNITS: 'Căn có quyền hợp lệ', BUILDING: 'Tòa được cấp quyền', SITE: 'Khu được cấp quyền', ASSIGNED_WORK: 'Công việc được giao', TENANT_ADMIN_OTHER_ACCOUNT: 'Quản trị toàn đơn vị, tài khoản khác', TARGET_AUTHORITY_REAUTHENTICATE: 'Theo thẩm quyền với tài khoản đích; xác thực lại', TENANT_ADMIN_INDEPENDENT: 'Quản trị toàn đơn vị; người xử lý độc lập', POLICY_PROJECTION_OR_ASSIGNMENT: 'Dữ liệu theo vai trò và phân công', SITE_BUILDING: 'Khu và tòa trong phạm vi', SITE_BUILDING_OR_ASSIGNMENT: 'Khu, tòa và phân công', SITE_BUILDING_INDEPENDENT_APPROVAL: 'Khu và tòa; duyệt độc lập', SITE_ROLE_BUILDING: 'Khu, vai trò và tòa' };
const actionLabels = { ACCOUNT_PROFILE: 'Cập nhật hồ sơ cá nhân', ACCOUNT_LOCK_ROLE_SESSIONS: 'Quản trị tài khoản và phiên', ACCOUNT_RECOVERY_VERIFY: 'Xác minh khôi phục tài khoản', ACCESS_REVIEW_RESOLVE: 'Xử lý dấu hiệu truy cập', UNIT_READ: 'Tra cứu căn hộ', PARKING_MANAGE: 'Quản lý bãi xe', PARKING_RECONCILIATION_READ: 'Xem đối chiếu bãi xe', SECURITY_OPERATIONS: 'Nghiệp vụ an ninh', FINANCIAL_CONTROL: 'Kiểm soát tài chính', TECHNICAL_CONTROL: 'Nghiệp vụ kỹ thuật', PORTAL_STAFF: 'Dịch vụ cư dân phía nhân viên' };

export function PermissionCatalog({ state }) {
  return <details className="surface portal-detail"><summary>{copyText("Vai trò, hành động và phạm vi quyền")}</summary><State state={state} />{state.data && <><p>{copyText(state.data.note)}</p><div className="portal-grid">{state.data.roles.map(r => <p key={r.role}><strong>{codeLabel(r.role)}</strong> · {copyText(scopeLabels[r.scope]) || codeLabel(r.scope)}</p>)}</div><h3>{copyText("Quyền trong khu đang mở")}</h3>{state.data.can_manage_accounts && <p>{copyText("Có quyền quản trị tài khoản toàn đơn vị.")}</p>}{state.data.current_grants.map((g, i) => <p key={i}>{codeLabel(g.role)} · {g.building_id || copyText("Theo phạm vi vai trò")}</p>)}<Records items={state.data.actions.map(a => ({ ...a, id: a.action }))}>{a => <><h3>{copyText(actionLabels[a.action]) || codeLabel(a.action)}</h3><p>{a.roles.map(codeLabel).join(', ')} · {copyText(scopeLabels[a.scope]) || codeLabel(a.scope)}</p></>}</Records></>}</details>;
}

export function AccountProfilePanel({ client, onSessionEnded }) {
  const profile = usePortalData(client, '/account-profile');
  const permissions = usePortalData(client, '/control/permission-catalog');
  const translationOptions = useTranslationOptions(client);
  const [state, setState] = useState({});
  const [name, setName] = useState(''); const [password, setPassword] = useState('');
  const [email, setEmail] = useState(''); const [emailPassword, setEmailPassword] = useState('');
  const [challenge, setChallenge] = useState(''); const [token, setToken] = useState('');
  const [preferredLang, setPreferredLang] = useState('vi');
  useEffect(() => {
    if (profile.data?.preferred_language) setPreferredLang(profile.data.preferred_language);
  }, [profile.data?.preferred_language]);
  const saveLanguage = async event => {
    event.preventDefault();
    if (state.loading) return;
    setState({ loading: true });
    try {
      if (typeof client.updatePreferredLanguage === 'function') {
        await client.updatePreferredLanguage(preferredLang);
      } else {
        await client.portalCommand('/account-profile/language', { preferred_language: preferredLang }, { idempotencyKey: `account-lang-${crypto.randomUUID()}` });
      }
      syncCachedPreferredLanguage(client, preferredLang);
      setState({ notice: 'Đã lưu ngôn ngữ dịch ưu tiên.' });
      profile.refresh();
    } catch (error) {
      setState({ error });
    }
  };
  const send = async (path, body, done) => {
    if (state.loading) return;
    setState({ loading: true });
    try { const result = await client.portalCommand(path, body, { idempotencyKey: `account-${crypto.randomUUID()}` }); setState({ notice: result.message || 'Đã lưu thông tin tài khoản.' }); done?.(result); }
    catch (error) { setState({ error }); }
    finally { setPassword(''); setEmailPassword(''); setToken(''); }
  };
  const row = profile.data;
  return <section className="portal-detail"><h2>{copyText("Thông tin tài khoản")}</h2><button type="button" className="button-secondary" disabled={state.loading} onClick={profile.refresh}>{copyText("Làm mới thông tin")}</button><State state={profile} /><State state={state} />{row && <><p>{copyText("Tên đăng nhập: ")}<strong>{row.username}</strong>{phrase(" · Họ tên: {0}", row.full_name)}</p><p>{copyText("Email đã xác minh: ")}{row.email || copyText("Chưa có")} · {when(row.email_verified_at)}</p>{translationOptions.enabled && <form className="surface portal-form" onSubmit={saveLanguage}><Field label={copyText("Ngôn ngữ dịch nội dung tự động")}><select value={preferredLang} onChange={e => setPreferredLang(e.target.value)}>{SUPPORTED_LANGUAGES.map(item => <option key={item.code} value={item.code}>{item.label}</option>)}</select></Field><button className="button-secondary" type="submit" disabled={state.loading}>{copyText("Lưu ngôn ngữ dịch")}</button></form>}<form className="surface portal-form" onSubmit={e => { e.preventDefault(); send('/account-profile', { full_name: name, current_password: password, expected_version: row.profile_version }, () => { setName(''); profile.refresh(); }); }}><Field label={copyText("Họ tên mới")} minLength={2} maxLength={200} required value={name} onChange={e => setName(e.target.value)} /><Field label={copyText("Mật khẩu hiện tại để lưu hồ sơ")} type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /><button className="resident-primary" disabled={state.loading}>{copyText("Lưu họ tên")}</button></form><form className="surface portal-form" onSubmit={e => { e.preventDefault(); send('/account-profile/email/request', { email, current_password: emailPassword, expected_version: row.profile_version }, r => setChallenge(r.request_id)); }}><h3>{copyText("Đăng ký hoặc thay email xác thực")}</h3><Field label={copyText("Email mới")} type="email" maxLength={254} required value={email} onChange={e => setEmail(e.target.value)} /><Field label={copyText("Mật khẩu hiện tại để gửi mã")} type="password" autoComplete="current-password" required value={emailPassword} onChange={e => setEmailPassword(e.target.value)} /><button className="button-secondary" disabled={state.loading}>{copyText("Gửi mã xác minh qua email")}</button></form><form className="surface portal-form" onSubmit={e => { e.preventDefault(); send('/account-profile/email/confirm', { request_id: challenge, token }, () => { setChallenge(''); onSessionEnded?.(); }); }}><Field label={copyText("Mã yêu cầu xác minh email")} required value={challenge} onChange={e => setChallenge(e.target.value)} /><Field label={copyText("Mã xác minh trong email")} type="password" autoComplete="off" required minLength={32} value={token} onChange={e => setToken(e.target.value)} /><p>{copyText("Xác nhận thành công sẽ thu hồi các phiên và yêu cầu đăng nhập lại.")}</p><button className="resident-primary" disabled={state.loading}>{copyText("Xác nhận email")}</button></form></>}<PermissionCatalog state={permissions} /></section>;
}

export function AccessReviewPanel({ client }) {
  const permissions = usePortalData(client, '/control/permission-catalog');
  return <><State state={permissions} />{permissions.data?.can_manage_accounts ? <AccessReviews client={client} /> : permissions.data && <p>{copyText("Hồ sơ dấu hiệu truy cập cần quyền quản trị tài khoản toàn đơn vị.")}</p>}</>;
}

function AccessReviews({ client }) {
  const accounts = usePortalData(client, '/control/accounts'); const rows = usePortalData(client, '/control/access-reviews');
  const command = usePortalCommand(client, rows.refresh);
  const [form, setForm] = useState({ target_account_id: '', evidence_reference: '', description: '' });
  const set = key => e => setForm(v => ({ ...v, [key]: e.target.value }));
  return <Page title={copyText("Dấu hiệu truy cập")} description={copyText("Lập hồ sơ có căn cứ, quản trị viên khác đánh giá và quyết định thu hồi phiên hoặc khóa tài khoản.")} onRefresh={rows.refresh}><State state={accounts} /><State state={rows} /><State state={command} /><form className="surface portal-form" onSubmit={async e => { e.preventDefault(); if (await command.run('/control/access-reviews', form)) setForm({ target_account_id: '', evidence_reference: '', description: '' }); }}><Field label={copyText("Tài khoản cần rà soát")}><select required value={form.target_account_id} onChange={set('target_account_id')}><option value="">{copyText("Chọn tài khoản")}</option>{accounts.data?.items?.map(a => <option value={a.id} key={a.id}>{a.username} · {a.full_name}</option>)}</select></Field><Field label={copyText("Căn cứ / mã hồ sơ")} minLength={3} maxLength={300} required value={form.evidence_reference} onChange={set('evidence_reference')} /><Field label={copyText("Dấu hiệu cần xử lý")}><textarea required minLength={10} maxLength={2000} value={form.description} onChange={set('description')} /></Field><button className="resident-primary" disabled={command.busy}>{copyText("Lập hồ sơ")}</button></form><Records items={rows.data?.items}>{r => <><h3>{accounts.data?.items?.find(a => a.id === r.target_account_id)?.username || r.target_account_id}</h3><Badge status={r.status} /><p>{copyText(r.description)}</p><p>{phrase("Căn cứ: {0}", r.evidence_reference)}</p>{r.decision && <p>{phrase("Quyết định: {0} · {1} · ", r.decision.action, r.decision.reason)}{when(r.decision.at)}</p>}{r.status === 'OPEN' && <ReviewDecision client={client} row={r} onDone={rows.refresh} />}</>}</Records></Page>;
}

function ReviewDecision({ client, row, onDone }) {
  const [action, setAction] = useState('REVIEW'); const [reason, setReason] = useState(''); const [password, setPassword] = useState(''); const [state, setState] = useState({});
  return <form className="portal-action-form" onSubmit={async e => { e.preventDefault(); if (state.loading) return; setState({ loading: true }); try { await client.portalCommand(`/control/access-reviews/${row.id}/resolve`, { action, reason, current_password: password, expected_version: row.version }, { idempotencyKey: `review-${crypto.randomUUID()}` }); setState({}); onDone(); } catch (error) { setState({ error }); } finally { setPassword(''); } }}><State state={state} /><Field label={copyText("Quyết định")}><select value={action} onChange={e => setAction(e.target.value)}><option value="REVIEW">{copyText("Ghi nhận kết luận rà soát")}</option><option value="REVOKE_SESSIONS">{copyText("Thu hồi tất cả phiên")}</option><option value="LOCK">{copyText("Khóa tài khoản và thu hồi phiên")}</option></select></Field><Field label={copyText("Lý do / kết luận")} minLength={10} maxLength={2000} required value={reason} onChange={e => setReason(e.target.value)} /><Field label={copyText("Mật khẩu quản trị viên xử lý")} type="password" autoComplete="current-password" required value={password} onChange={e => setPassword(e.target.value)} /><button className="button-secondary" disabled={state.loading}>{copyText("Xử lý độc lập")}</button></form>;
}
