import { errorMessage, message as copyText, phrase } from "../../preferences/messages.js";
import { LanguageSelect } from '../../preferences/Preferences.jsx';
import React, { useEffect, useState } from 'react';
import { AlertCircle, ArrowRight, Building2, ShieldCheck, LockKeyhole, LoaderCircle, Monitor, Info } from 'lucide-react';
import { GreenCityLogo } from '../GreenCityLogo';
import './staff.css';
const RecoveryForm = React.lazy(() => import('../PortalExtraPanels').then(module => ({ default: module.RecoveryForm })));
const InvitationActivationForm = React.lazy(() => import('../OperationalWorkspacePanel').then(module => ({ default: module.InvitationActivationForm })));

export function StaffLogin({ client, onLogin, notice = '', error = null, isLoading = false }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [help, setHelp] = useState(false);
  useEffect(() => { document.title = copyText('Đăng nhập GreenCity'); });

  const submit = event => {
    event.preventDefault();
    if (!username.trim() || !password || isLoading) return;
    onLogin({ username: username.trim(), password });
  };

  return <main className="staff-login">
    <section className="staff-login-story" aria-label={copyText("GreenCity dành cho người dùng đã được cấp quyền")}>
      <GreenCityLogo />
      <div className="staff-story-content"><h1>{copyText("Quản lý khu đô thị GreenCity")}</h1><p>{copyText("Kết nối cư dân, Ban quản lý và các đội vận hành trên cùng một ứng dụng.")}</p>
        <div className="staff-building-scene" aria-hidden="true"><div className="scene-orbit" /><div className="scene-tower tower-a"><i /><i /><i /><i /><i /><i /></div><div className="scene-tower tower-b"><i /><i /><i /><i /><i /><i /><i /><i /></div><div className="scene-tower tower-c"><i /><i /><i /><i /></div><div className="scene-path" /><span className="scene-label"><Building2 size={15} />GreenCity Central</span></div>
        <div className="staff-story-points"><div><ShieldCheck size={19} /><span>{copyText("Menu theo quyền máy chủ cấp")}</span></div><div><Monitor size={19} /><span>{copyText("Yêu cầu dịch vụ đúng phạm vi dữ liệu")}</span></div></div>
      </div><p className="staff-story-footer">{copyText("Dành cho cư dân, nhân viên & Ban quản lý · Vai trò do máy chủ xác minh")}</p>
    </section>
    <section className="staff-login-form-side"><div className="staff-login-card">
      <div className="login-preferences"><LanguageSelect /></div>
      <h2>{copyText("Đăng nhập GreenCity")}</h2><p className="staff-login-intro">{copyText("Nhập tên đăng nhập và mật khẩu đã được cấp.")}</p>
      {notice && <p role="status" className="context-note">{copyText(notice)}</p>}
      {error && <div role="alert" className="staff-login-error"><AlertCircle size={18} aria-hidden="true" /><div><strong>{copyText("Không thể đăng nhập")}</strong><p>{errorMessage(error)}</p>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}</div></div>}
      <form onSubmit={submit} aria-busy={isLoading}>
        <label className="field-label" htmlFor="staff-username">{copyText("Tên đăng nhập")}</label>
        <input id="staff-username" name="username" autoComplete="username" value={username} onChange={event => setUsername(event.target.value)} disabled={isLoading} required autoFocus />
        <label className="field-label" htmlFor="staff-password">{copyText("Mật khẩu")}</label>
        <div className="staff-password-input"><LockKeyhole size={16} aria-hidden="true" /><input id="staff-password" name="password" type="password" autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} disabled={isLoading} required /></div>
        <button className="button-primary staff-login-submit" type="submit" aria-busy={isLoading} disabled={isLoading || !username.trim() || !password}>
          <span>{isLoading ? copyText("Đang xác minh…") : copyText("Đăng nhập")}</span>{isLoading ? <LoaderCircle className="request-spinner" size={18} aria-hidden="true" /> : <ArrowRight size={18} aria-hidden="true" />}
        </button>
      </form>
      <button type="button" className="button-text staff-login-help" aria-expanded={help} onClick={() => setHelp(!help)}>{copyText("Cần hỗ trợ đăng nhập?")}</button>
      {help && <p className="context-note">{copyText("Liên hệ quản trị viên của Ban quản lý nếu không đăng nhập được. Không gửi mật khẩu qua kênh hỗ trợ.")}</p>}
      {help && client && <React.Suspense fallback={<p role="status">{copyText("Đang mở hỗ trợ tài khoản…")}</p>}><RecoveryForm client={client} /><InvitationActivationForm client={client} /></React.Suspense>}
      <p className="staff-login-disclaimer"><Info size={15} aria-hidden="true" /><span>{copyText("Bạn không thể chọn hoặc thay đổi vai trò tại màn hình này. Quyền truy cập được xác nhận sau khi đăng nhập.")}</span></p>
    </div><p className="staff-login-copyright">{copyText("GreenCity · Hệ thống quản lý vận hành khu đô thị")}</p></section>
  </main>;
}
