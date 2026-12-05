import { errorMessage, message as copyText, phrase } from "../../preferences/messages.js";
import { LanguageSelect } from '../../preferences/Preferences.jsx';
import React, { useState } from 'react';
import { AlertCircle, ArrowRight, Info, LockKeyhole, LoaderCircle, Monitor, ShieldCheck } from 'lucide-react';
import { GreenCityMark } from '../GreenCityLogo';
import './staff.css';

export function PasswordChange({ username, onChangePassword, onLogout, error = null, isLoading = false }) {
  const [currentPassword, setCurrentPassword] = useState('');
  const [newPassword, setNewPassword] = useState('');
  const [confirmPassword, setConfirmPassword] = useState('');
  const [formError, setFormError] = useState('');

  const submit = event => {
    event.preventDefault();
    setFormError('');
    if (newPassword.length < 12) {
      setFormError('Mật khẩu mới cần có ít nhất 12 ký tự.');
      return;
    }
    if (newPassword !== confirmPassword) {
      setFormError('Hai lần nhập mật khẩu mới chưa khớp.');
      return;
    }
    void onChangePassword({ currentPassword, newPassword });
  };

  const visibleError = formError ? { message: formError } : error;

  return <main className="staff-login password-change-page">
    <div className="staff-login-backdrop" aria-hidden="true">
      <img src="/images/greencity-login-hero.jpg" alt="" width={1024} height={571} loading="eager" decoding="async" />
    </div>
    <section className="staff-login-story" aria-label={copyText("Bảo vệ tài khoản GreenCity")}>
      <div className="staff-login-brand">
        <span className="staff-login-brand-mark" aria-hidden="true"><GreenCityMark size={22} className="w-[22px] h-[22px]" /></span>
        <strong>Green<span>City</span></strong>
        <small>{copyText("Quản trị Vận hành Đô thị ")}</small>
      </div>
      <div className="staff-story-content">
        <h1>{copyText("Bảo vệ tài khoản")}<br />{copyText("trước khi tiếp tục.")}</h1>
        <p>{copyText("Mật khẩu cấp ban đầu chỉ dùng để mở phiên đầu tiên. Hãy đổi mật khẩu để vào không gian làm việc.")}</p>
        <div className="password-change-callout"><ShieldCheck size={20} aria-hidden="true" /><span><strong>{copyText("Phiên giới hạn")}</strong><small>{copyText("Chỉ đổi mật khẩu hoặc đăng xuất cho đến khi hoàn tất.")}</small></span></div>
      </div>
      <p className="staff-story-footer">{copyText("Quyền và phạm vi tiếp tục được xác minh bởi máy chủ.")}</p>
    </section>
    <section className="staff-login-form-side">
      <div className="staff-login-card"><div className="login-preferences"><LanguageSelect /></div>
        <div className="staff-login-badge"><Monitor size={15} aria-hidden="true" />{copyText("Bảo mật tài khoản")}</div>
        <h2>{copyText("Đổi mật khẩu")}</h2>
        <p className="staff-login-intro">{copyText("Tài khoản ")}<strong>{username}</strong>{copyText(" cần mật khẩu riêng trước khi mở GreenCity.")}</p>
        {visibleError && <div role="alert" className="staff-login-error"><AlertCircle size={18} aria-hidden="true" /><div><strong>{copyText("Chưa đổi được mật khẩu")}</strong><p>{errorMessage(visibleError)}</p>{visibleError.correlationId && <small>{phrase("Mã đối chiếu: {0}", visibleError.correlationId)}</small>}</div></div>}
        <form onSubmit={submit} aria-busy={isLoading}>
          <label className="field-label" htmlFor="current-password">{copyText("Mật khẩu hiện tại")}</label>
          <div className="staff-password-input"><LockKeyhole size={16} aria-hidden="true" /><input id="current-password" name="current-password" type="password" autoComplete="current-password" value={currentPassword} onChange={event => setCurrentPassword(event.target.value)} disabled={isLoading} required /></div>
          <label className="field-label" htmlFor="new-password">{copyText("Mật khẩu mới")}</label>
          <div className="staff-password-input"><LockKeyhole size={16} aria-hidden="true" /><input id="new-password" name="new-password" type="password" autoComplete="new-password" minLength={12} maxLength={128} value={newPassword} onChange={event => setNewPassword(event.target.value)} disabled={isLoading} required /></div>
          <p className="password-change-hint">{copyText("Dùng ít nhất 12 ký tự và không dùng lại mật khẩu hiện tại.")}</p>
          <label className="field-label" htmlFor="confirm-password">{copyText("Nhập lại mật khẩu mới")}</label>
          <div className="staff-password-input"><LockKeyhole size={16} aria-hidden="true" /><input id="confirm-password" name="confirm-password" type="password" autoComplete="new-password" minLength={12} maxLength={128} value={confirmPassword} onChange={event => setConfirmPassword(event.target.value)} disabled={isLoading} required /></div>
          <button className="button-primary staff-login-submit" type="submit" aria-busy={isLoading} disabled={isLoading || !currentPassword || !newPassword || !confirmPassword}>
            <span>{isLoading ? copyText("Đang cập nhật…") : copyText("Đổi mật khẩu")}</span>{isLoading ? <LoaderCircle className="request-spinner" size={18} aria-hidden="true" /> : <ArrowRight size={18} aria-hidden="true" />}
          </button>
        </form>
        <button type="button" className="button-text staff-login-help" onClick={onLogout}>{copyText("Đăng xuất")}</button>
        <p className="staff-login-disclaimer"><Info size={15} aria-hidden="true" />{copyText("Sau khi đổi mật khẩu, phiên hiện tại sẽ kết thúc và bạn cần đăng nhập lại.")}</p>
      </div>
      <p className="staff-login-copyright">{copyText("GreenCity · Hệ thống quản lý vận hành khu đô thị")}</p>
    </section>
  </main>;
}
