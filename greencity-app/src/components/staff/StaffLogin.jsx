import { errorMessage, message as copyText, phrase } from "../../preferences/messages.js";
import { LanguageSelect, ThemeToggle } from '../../preferences/Preferences.jsx';
import React, { useEffect, useState } from 'react';
import { AlertCircle, ArrowRight, Building2, Eye, EyeOff, ShieldCheck, LockKeyhole, LoaderCircle, Monitor, Info } from 'lucide-react';
import { GreenCityMark } from '../GreenCityLogo';
import { LazySection, lazyNamed } from '../LazySection';
import {
  clearApartmentLink,
  initialApartmentLink,
  initialMerchantActivation,
  initialRegistrationActivation,
  initialStaffActivation,
} from '../../data/activationLinks';
import './staff.css';
const ResidentRegistrationForm = lazyNamed(() => import('../ResidentRegistration'), 'ResidentRegistrationForm');
const ResidentRegistrationTracking = lazyNamed(() => import('../ResidentRegistration'), 'ResidentRegistrationTracking');
const ResidentRegistrationActivation = lazyNamed(() => import('../ResidentRegistration'), 'ResidentRegistrationActivation');
const StaffInvitationActivation = lazyNamed(() => import('../StaffProvisioningPanel'), 'StaffInvitationActivation');
const MerchantInvitationActivation = lazyNamed(() => import('../StaffProvisioningPanel'), 'MerchantInvitationActivation');
const RecoveryForm = lazyNamed(() => import('../PortalExtraPanels'), 'RecoveryForm');
const InvitationActivationForm = lazyNamed(() => import('../OperationalWorkspacePanel'), 'InvitationActivationForm');

export function StaffLogin({ client, onLogin, notice = '', error = null, isLoading = false }) {
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [showPassword, setShowPassword] = useState(false);
  const [help, setHelp] = useState(false);
  const [activation, setActivation] = useState(initialRegistrationActivation);
  const [staffActivation, setStaffActivation] = useState(initialStaffActivation);
  const [merchantActivation, setMerchantActivation] = useState(initialMerchantActivation);
  const [apartmentCode, setApartmentCode] = useState(initialApartmentLink);
  const [screen, setScreen] = useState(
    merchantActivation ? 'merchant-activate'
      : staffActivation ? 'staff-activate'
        : activation ? 'activate'
          : apartmentCode ? 'register'
            : 'login',
  );
  useEffect(() => { document.title = copyText('Đăng nhập GreenCity'); });
  useEffect(() => {
    clearApartmentLink();
    if (
      window.location.hash.startsWith('#/resident-activation?')
      || window.location.hash.startsWith('#/staff-activation?')
      || window.location.hash.startsWith('#/merchant-activation?')
    ) {
      window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
    }
    const openApartmentLink = () => {
      const code = initialApartmentLink();
      if (!code) return;
      setApartmentCode(code);
      setScreen('register');
      clearApartmentLink();
    };
    window.addEventListener('hashchange', openApartmentLink);
    return () => window.removeEventListener('hashchange', openApartmentLink);
  }, []);

  const registrationScreens = [
    ['register', 'Đăng ký cư dân'],
    ['track', 'Theo dõi hồ sơ đăng ký'],
    ['activate', 'Kích hoạt tài khoản cư dân'],
    ['merchant-activate', 'Kích hoạt tài khoản kinh doanh'],
    ['staff-activate', 'Kích hoạt tài khoản nhân viên'],
  ];
  const title = registrationScreens.find(([id]) => id === screen)?.[1] || 'Đăng nhập GreenCity';

  const submit = event => {
    event.preventDefault();
    if (!username.trim() || !password || isLoading) return;
    onLogin({ username: username.trim(), password });
  };

  return <main className="staff-login">
    <div className="staff-login-backdrop" aria-hidden="true">
      <img src="/images/greencity-login-hero.jpg" alt="" width={1024} height={571} loading="eager" decoding="async" />
    </div>
    <section className="staff-login-story" aria-label={copyText("GreenCity dành cho người dùng đã được cấp quyền")}>
      <div className="staff-login-brand">
        <span className="staff-login-brand-mark" aria-hidden="true"><GreenCityMark size={22} className="w-[22px] h-[22px]" /></span>
        <strong>Green<span>City</span></strong>
        <small>{copyText("Quản trị Vận hành Đô thị ")}</small>
      </div>
      <div className="staff-story-content">
        <span className="staff-story-location"><Building2 size={14} aria-hidden="true" />GreenCity Central</span>
        <h1>{copyText("Quản lý khu đô thị GreenCity")}</h1>
        <p>{copyText("Kết nối cư dân, Ban quản lý và các đội vận hành trên cùng một ứng dụng.")}</p>
        <div className="staff-story-points"><div><ShieldCheck size={18} aria-hidden="true" /><span>{copyText("Menu theo quyền máy chủ cấp")}</span></div><div><Monitor size={18} aria-hidden="true" /><span>{copyText("Yêu cầu dịch vụ đúng phạm vi dữ liệu")}</span></div></div>
      </div>
      <p className="staff-story-footer">{copyText("Dành cho cư dân, nhân viên & Ban quản lý · Vai trò do máy chủ xác minh")}</p>
    </section>
    <section className="staff-login-form-side"><div className={`staff-login-card${screen === 'login' ? '' : ' registration-login-card'}`}>
      <div className="login-preferences"><LanguageSelect /><ThemeToggle /></div>
      <h2>{copyText(title)}</h2>
      {screen === 'login' && <>
      <p className="staff-login-intro">{copyText("Nhập tên đăng nhập và mật khẩu đã được cấp.")}</p>
      {notice && <p role="status" className="context-note">{copyText(notice)}</p>}
      {error && <div role="alert" className="staff-login-error"><AlertCircle size={18} aria-hidden="true" /><div><strong>{copyText("Không thể đăng nhập")}</strong><p>{errorMessage(error)}</p>{error.correlationId && <small>{phrase("Mã đối chiếu: {0}", error.correlationId)}</small>}</div></div>}
      <form onSubmit={submit} aria-busy={isLoading}>
        <label className="field-label" htmlFor="staff-username">{copyText("Tên đăng nhập")}</label>
        <input id="staff-username" name="username" autoComplete="username" value={username} onChange={event => setUsername(event.target.value)} disabled={isLoading} required autoFocus />
        <label className="field-label" htmlFor="staff-password">{copyText("Mật khẩu")}</label>
        <div className="staff-password-input">
          <LockKeyhole size={16} aria-hidden="true" />
          <input id="staff-password" name="password" type={showPassword ? 'text' : 'password'} autoComplete="current-password" value={password} onChange={event => setPassword(event.target.value)} disabled={isLoading} required />
          <button type="button" className="button-text staff-password-toggle" onClick={() => setShowPassword(prev => !prev)} aria-label={copyText(showPassword ? 'Ẩn ký tự đã nhập' : 'Hiện ký tự đã nhập')} title={copyText(showPassword ? 'Ẩn ký tự đã nhập' : 'Hiện ký tự đã nhập')} aria-pressed={showPassword}>
            {showPassword ? <EyeOff size={16} aria-hidden="true" /> : <Eye size={16} aria-hidden="true" />}
          </button>
        </div>
        <button className="button-primary staff-login-submit" type="submit" aria-busy={isLoading} disabled={isLoading || !username.trim() || !password}>
          <span>{isLoading ? copyText("Đang xác minh…") : copyText("Đăng nhập")}</span>{isLoading ? <LoaderCircle className="request-spinner" size={18} aria-hidden="true" /> : <ArrowRight size={18} aria-hidden="true" />}
        </button>
      </form>
      <button type="button" className="button-text staff-login-help" aria-expanded={help} onClick={() => setHelp(!help)}>{copyText("Cần hỗ trợ đăng nhập?")}</button>
      {help && <p className="context-note">{copyText("Liên hệ quản trị viên của Ban quản lý nếu không đăng nhập được. Không gửi mật khẩu qua kênh hỗ trợ.")}</p>}
      {help && client && <LazySection resetKey="login-help" fallback={<p role="status">{copyText("Đang mở hỗ trợ tài khoản…")}</p>}><RecoveryForm client={client} /><InvitationActivationForm client={client} /></LazySection>}
      <p className="staff-login-disclaimer"><Info size={15} aria-hidden="true" /><span>{copyText("Bạn không thể chọn hoặc thay đổi vai trò tại màn hình này. Quyền truy cập được xác nhận sau khi đăng nhập.")}</span></p>
      </>}
      {screen !== 'login' && <LazySection resetKey={screen} fallback={<p role="status">{copyText("Đang tải màn hình…")}</p>}>
        {screen === 'register' && <ResidentRegistrationForm client={client} apartmentCode={apartmentCode || ''} />}
        {screen === 'track' && <ResidentRegistrationTracking client={client} onActivate={identifier => {
          setActivation({ identifier }); setScreen('activate');
        }} />}
        {screen === 'activate' && <ResidentRegistrationActivation client={client} initial={activation} />}
        {screen === 'merchant-activate' && <MerchantInvitationActivation client={client} initial={merchantActivation} />}
        {screen === 'staff-activate' && <StaffInvitationActivation client={client} initial={staffActivation} />}
      </LazySection>}
      {client && <nav className="registration-login-actions" aria-label={copyText('Tài khoản cư dân')}>
        {screen !== 'login' && <button type="button" className="button-text" onClick={() => {
          setActivation(null);
          setStaffActivation(null);
          setMerchantActivation(null);
          setScreen('login');
        }}>{copyText('Quay lại đăng nhập')}</button>}
        {registrationScreens.filter(([id]) => id !== screen).map(([id, label]) => <button key={id} type="button"
          className={screen === 'login' && id === 'register' ? 'button-secondary' : 'button-text'}
          onClick={() => { setActivation(null); setStaffActivation(null); setMerchantActivation(null); setScreen(id); }}>{copyText(label)}</button>)}
      </nav>}
    </div><p className="staff-login-copyright">{copyText("GreenCity · Hệ thống quản lý vận hành khu đô thị")}</p></section>
  </main>;
}
