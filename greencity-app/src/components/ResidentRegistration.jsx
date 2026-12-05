import React, { useCallback, useEffect, useId, useRef, useState } from 'react';
import { codeLabel, message as copyText, phrase } from '../preferences/messages.js';
import { Field, State, usePortalData, when } from './PortalPanels';
import './ResidentRegistration.css';

const root = '/resident-registrations';
const relationships = { owner: 'Chủ sở hữu', tenant: 'Người thuê', family_member: 'Người ở cùng' };
const residencies = { TEMPORARY: 'Tạm trú', PERMANENT: 'Thường trú', UNSPECIFIED: 'Chưa xác định' };
const identityTypes = { CCCD: 'Căn cước công dân (12 số)', PASSPORT: 'Hộ chiếu (6–20 ký tự)', TAX_ID: 'Mã số thuế (10 số)' };
const identitySpec = type => {
  if (type === 'PASSPORT') return { label: 'Số hộ chiếu', pattern: '[A-Za-z0-9]{6,20}', minLength: 6, maxLength: 20, inputMode: 'text' };
  if (type === 'TAX_ID') return { label: 'Mã số thuế', pattern: '[0-9]{10}(-[0-9]{3})?', minLength: 10, maxLength: 14, inputMode: 'text' };
  return { label: 'Số định danh trên thẻ căn cước', pattern: '[0-9]{12}', minLength: 12, maxLength: 12, inputMode: 'numeric' };
};
const statuses = {
  SUBMITTED: 'Chờ duyệt', WAITING_INFO: 'Cần bổ sung', REJECTED: 'Từ chối',
  APPROVED: 'Đã duyệt · Chờ kích hoạt', ACTIVATED: 'Đã kích hoạt', LINKED: 'Đã liên kết căn hộ',
};
const deliveries = {
  COUNTER: 'Đã cấp mã tại quầy', EMAIL: 'Đã gửi liên kết qua email',
  EMAIL_SENDING: 'Đang gửi email', EMAIL_FAILED: 'Gửi email chưa thành công',
};
const uuidPattern = '[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}';
const tokenPattern = '[A-Za-z0-9_\\-]{32,128}';
const apartmentLinkPrefix = '#/register-resident?';
const nextSteps = {
  CONTACT_OWNER: 'Nhờ chủ sở hữu xác nhận trong mục Liên kết căn hộ. Nếu cần đối chiếu trực tiếp, liên hệ bộ phận Chăm sóc khách hàng.',
  WAIT_STAFF: 'Chủ sở hữu đã xác nhận. Chờ bộ phận Chăm sóc khách hàng kiểm tra hồ sơ.',
  WAITING_INFO: 'Đọc yêu cầu bên dưới và gửi thông tin bổ sung ngay tại đây.',
  WAIT_ISSUANCE: 'Hồ sơ đã được duyệt. Chờ bộ phận Chăm sóc khách hàng gửi hướng dẫn kích hoạt.',
  EMAIL_SENDING: 'Hệ thống đang gửi email kích hoạt. Tra cứu lại sau ít phút.',
  EMAIL_FAILED: 'Liên hệ bộ phận Chăm sóc khách hàng để kiểm tra email hoặc nhận mã tại quầy.',
  COUNTER: 'Nhận mã tại quầy Chăm sóc khách hàng, sau đó chọn Kích hoạt tài khoản cư dân.',
  EMAIL: 'Kiểm tra hộp thư đến và thư rác để mở liên kết kích hoạt.',
  ACTIVATION_EXPIRED: 'Mã kích hoạt đã hết hạn. Liên hệ bộ phận Chăm sóc khách hàng để xin cấp lại.',
  REJECTED: 'Xem lý do bên dưới. Liên hệ bộ phận Chăm sóc khách hàng nếu cần đối chiếu lại hồ sơ.',
  ACTIVATED: 'Đăng nhập GreenCity bằng tên đăng nhập bên dưới và mật khẩu bạn đã đặt.',
  LINKED: 'Mở cổng cư dân và chọn căn hộ vừa liên kết. Đăng nhập lại nếu căn hộ chưa xuất hiện.',
};

export function initialApartmentLink() {
  const fragment = globalThis.location?.hash || '';
  return fragment.startsWith(apartmentLinkPrefix)
    ? new URLSearchParams(fragment.slice(apartmentLinkPrefix.length)).get('code') || null : null;
}

export function clearApartmentLink() {
  if (window.location.hash.startsWith(apartmentLinkPrefix)) {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
  }
}

function useRegistrationAction(client) {
  const [state, setState] = useState({});
  const running = useRef(null);
  useEffect(() => () => {
    running.current?.abort();
    running.current = null;
  }, [client]);

  const send = useCallback(async (path, body) => {
    if (running.current) return null;
    const controller = new AbortController();
    running.current = controller;
    setState({ loading: true });
    try {
      const result = await client.portalCommand(root + path, body, {
        signal: controller.signal, idempotencyKey: 'registration-' + crypto.randomUUID(),
      });
      if (controller.signal.aborted) return null;
      setState({});
      return result;
    } catch (error) {
      if (!controller.signal.aborted) setState({ error });
      return null;
    } finally {
      if (running.current === controller) running.current = null;
    }
  }, [client]);
  return { send, state };
}

function OptionField({ label, choices, name, value, onChange }) {
  return <Field label={label}><select name={name} value={value} onChange={onChange} required>
    <option value="">{copyText('Chọn một mục')}</option>
    {Object.entries(choices).map(([key, title]) => <option value={key} key={key}>{copyText(title)}</option>)}
  </select></Field>;
}

function StatusNote({ row }) {
  const help = nextSteps[row.next_action];
  return <div className="registration-note" role="status">
    <strong>{copyText(statuses[row.status])}</strong>
    {help && <p>{copyText(help)}</p>}
    {row.decision_reason && <p>{row.decision_reason}</p>}
    {row.username && <p>{copyText('Tên đăng nhập của bạn')} <strong>{row.username}</strong></p>}
  </div>;
}

export function ResidentRegistrationForm({ client, linkMode = false, apartmentCode = '' }) {
  const [result, setResult] = useState(null);
  const [tracking, setTracking] = useState('');
  const [copiedField, setCopiedField] = useState('');
  const [relationship, setRelationship] = useState('');
  const [residency, setResidency] = useState('UNSPECIFIED');
  const [identityType, setIdentityType] = useState('CCCD');
  const [showIdentity, setShowIdentity] = useState(false);
  const [code, setCode] = useState(apartmentCode);
  const [showCode, setShowCode] = useState(Boolean(apartmentCode));
  const [prefilled, setPrefilled] = useState(false);
  const [address, setAddress] = useState({ site_code: '', building_code: '', unit_number: '' });
  const action = useRegistrationAction(client);
  const { send: resolve, state: resolveState } = useRegistrationAction(client);
  const applyCode = useCallback(async value => {
    const location = await resolve('/apartment-links/resolve', { code: value.trim() });
    if (location) {
      setAddress(location);
      setPrefilled(true);
      setCode('');
      setShowCode(false);
    }
  }, [resolve]);
  useEffect(() => { if (apartmentCode) applyCode(apartmentCode); }, [apartmentCode, applyCode]);
  const setAddressField = field => event => {
    const value = event.target.value;
    setPrefilled(false);
    setAddress(previous => ({ ...previous, [field]: value }));
  };
  const copyValue = async (key, text) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedField(key);
    } catch {
      setCopiedField('');
    }
  };
  const idSpec = identitySpec(identityType);

  const submit = async event => {
    event.preventDefault();
    const form = Object.fromEntries(new FormData(event.currentTarget));
    const code = tracking || crypto.randomUUID() + crypto.randomUUID();
    setTracking(code);
    if (!linkMode && !form.email) delete form.email;
    const response = await action.send(linkMode ? '/link' : '', { ...form, tracking_code: code });
    if (response) setResult(response);
  };

  if (result) return <section className="registration-stack">
    <h3>{copyText('Đã gửi hồ sơ đăng ký')}</h3>
    <StatusNote row={result} />
    <p>{copyText('Lưu hai mã bên dưới để xem kết quả và gửi bổ sung khi được yêu cầu.')}</p>
    <Field label="Mã hồ sơ đăng ký" readOnly value={result.id} onFocus={event => event.target.select()} />
    <Field label="Mã tra cứu riêng" readOnly value={tracking} onFocus={event => event.target.select()} />
    <div className="registration-actions">
      <button type="button" className="button-secondary" onClick={() => copyValue('id', result.id)}>{copyText('Sao chép mã hồ sơ')}</button>
      <button type="button" className="button-secondary" onClick={() => copyValue('tracking', tracking)}>{copyText('Sao chép mã tra cứu')}</button>
      <button type="button" className="button-primary" onClick={() => copyValue('both', `Mã hồ sơ: ${result.id}\nMã tra cứu: ${tracking}`)}>{copyText('Sao chép cả 2 mã')}</button>
      {copiedField && <span role="status">{copyText(copiedField === 'id' ? 'Đã sao chép mã hồ sơ.' : copiedField === 'tracking' ? 'Đã sao chép mã tra cứu.' : 'Đã sao chép cả mã hồ sơ và mã tra cứu.')}</span>}
    </div>
  </section>;

  return <div className="registration-stack">
    {prefilled && <p className="registration-note" role="status">{copyText('Đã điền thông tin căn hộ từ mã liên kết.')}</p>}
    {!showCode && !prefilled && <button type="button" className="button-text" onClick={() => setShowCode(true)}>{copyText('Tôi có mã liên kết căn hộ')}</button>}
    {showCode && <form className="registration-stack" onSubmit={event => { event.preventDefault(); applyCode(code); }}>
      <Field label="Mã liên kết căn hộ" value={code} onChange={event => setCode(event.target.value)}
        autoComplete="off" maxLength={512} required />
      <div className="registration-actions">
        <button type="submit" className="button-secondary" disabled={resolveState.loading}>{copyText('Điền thông tin căn hộ')}</button>
        <button type="button" className="button-text" disabled={resolveState.loading} onClick={() => setShowCode(false)}>{copyText('Nhập mã căn hộ thủ công')}</button>
      </div>
      <State state={resolveState} />
    </form>}
    <form className="registration-stack" onSubmit={submit}>
    <p>{copyText(linkMode ? 'Gửi đề nghị ghép thêm căn hộ vào tài khoản đang sử dụng.'
      : 'Điền thông tin trên giấy tờ định danh và mã căn hộ. Sau khi hồ sơ được duyệt, bạn sẽ nhận hướng dẫn kích hoạt.')}</p>
    <State state={action.state} />
    <fieldset className="registration-grid" disabled={action.state.loading || resolveState.loading}>
      <legend>{copyText('Căn hộ đăng ký')}</legend>
      <Field label="Mã khu đô thị" name="site_code" value={address.site_code} onChange={setAddressField('site_code')} maxLength={50} required />
      <Field label="Mã tòa nhà" name="building_code" value={address.building_code} onChange={setAddressField('building_code')} maxLength={50} required />
      <Field label="Mã căn hộ" name="unit_number" value={address.unit_number} onChange={setAddressField('unit_number')} maxLength={50} required />
      <OptionField label="Quan hệ với căn hộ" name="relationship_type" choices={relationships} value={relationship}
        onChange={event => setRelationship(event.target.value)} />
      <OptionField label="Tình trạng cư trú khai báo" name="residency_type" choices={residencies} value={residency}
        onChange={event => setResidency(event.target.value)} />
    </fieldset>
    {!linkMode && <fieldset className="registration-grid" disabled={action.state.loading}>
      <legend>{copyText('Thông tin cá nhân và liên hệ')}</legend>
      <Field label="Họ và tên trên giấy tờ định danh" name="full_name" autoComplete="name" minLength={3} maxLength={200} required />
      <Field label="Ngày sinh" name="birth_date" type="date" min="1900-01-01" autoComplete="bday" required />
      <OptionField label="Loại giấy tờ định danh" name="identity_type" choices={identityTypes} value={identityType}
        onChange={event => setIdentityType(event.target.value)} />
      <div className="portal-field">
        <Field label={idSpec.label} name="identity_number" inputMode={idSpec.inputMode}
          type={showIdentity ? 'text' : 'password'} pattern={idSpec.pattern}
          minLength={idSpec.minLength} maxLength={idSpec.maxLength} autoComplete="off" required />
        <button type="button" className="button-secondary" onClick={() => setShowIdentity(prev => !prev)}>{copyText(showIdentity ? 'Ẩn số định danh' : 'Hiện số định danh')}</button>
      </div>
      <Field label="Số điện thoại" name="phone" type="tel" autoComplete="tel" pattern={'\\+?[0-9]{8,15}'} required />
      <Field label="Email nhận liên kết kích hoạt (nếu có)" name="email" type="email" maxLength={254} autoComplete="email" />
    </fieldset>}
    <button className="button-primary" type="submit" disabled={action.state.loading || resolveState.loading}>{copyText('Gửi hồ sơ')}</button>
    </form>
  </div>;
}

export function ResidentRegistrationTracking({ client, onActivate }) {
  const [result, setResult] = useState(null);
  const [identifier, setIdentifier] = useState('');
  const [tracking, setTracking] = useState('');
  const [showTracking, setShowTracking] = useState(false);
  const action = useRegistrationAction(client);
  return <div className="registration-stack">
    <form className="registration-stack" onSubmit={async event => {
      event.preventDefault();
      const response = await action.send('/' + identifier.trim().toLowerCase() + '/status', { tracking_code: tracking.trim() });
      setResult(response);
    }}>
      <Field label="Mã hồ sơ đăng ký" value={identifier} onChange={event => { setIdentifier(event.target.value); setResult(null); }}
        pattern={uuidPattern} required />
      <div className="portal-field">
        <Field label="Mã tra cứu riêng" type={showTracking ? 'text' : 'password'} value={tracking} onChange={event => { setTracking(event.target.value); setResult(null); }}
          pattern={tokenPattern} autoComplete="off" required />
        <button type="button" className="button-secondary" onClick={() => setShowTracking(prev => !prev)}>
          {copyText(showTracking ? 'Ẩn mã tra cứu' : 'Hiện mã tra cứu')}
        </button>
      </div>
      <button type="submit" className="button-primary" disabled={action.state.loading}>{copyText('Xem trạng thái hồ sơ')}</button>
    </form>
    <State state={action.state} />
    {result && <StatusNote row={result} />}
    {result?.next_action === 'COUNTER' && onActivate && <button type="button" className="button-secondary"
      onClick={() => onActivate(result.id)}>{copyText('Kích hoạt tài khoản cư dân')}</button>}
    {result?.status === 'WAITING_INFO' && <form className="registration-stack" onSubmit={async event => {
      event.preventDefault();
      const note = new FormData(event.currentTarget).get('note');
      const response = await action.send('/' + result.id + '/supplement', { tracking_code: tracking.trim(), expected_version: result.version, note });
      if (response) setResult(response);
    }}>
      <Field label="Nội dung bổ sung hoặc mã đối chiếu"><textarea name="note" required minLength={3} maxLength={1000} /></Field>
      <button type="submit" className="button-secondary" disabled={action.state.loading}>{copyText('Gửi bổ sung')}</button>
    </form>}
  </div>;
}

export function initialRegistrationActivation() {
  const fragment = globalThis.location?.hash || '';
  if (!fragment.startsWith('#/resident-activation?')) return null;
  const params = new URLSearchParams(fragment.split('?')[1]);
  const identifier = params.get('registration') || '';
  const token = params.get('token') || '';
  return {
    identifier: new RegExp('^' + uuidPattern + '$').test(identifier) ? identifier.toLowerCase() : '',
    token: new RegExp('^' + tokenPattern + '$').test(token) ? token : '',
  };
}

export function ResidentRegistrationActivation({ client, initial }) {
  const [result, setResult] = useState(null);
  const [mismatch, setMismatch] = useState(false);
  const [showToken, setShowToken] = useState(false);
  const [showPassword, setShowPassword] = useState(false);
  const action = useRegistrationAction(client);
  if (result) return <section className="registration-stack">
    <StatusNote row={result} />
  </section>;
  return <form className="registration-stack" onSubmit={async event => {
    event.preventDefault();
    const { identifier, token, password, confirm } = Object.fromEntries(new FormData(event.currentTarget));
    setMismatch(password !== confirm);
    if (password !== confirm) return;
    const response = await action.send('/' + identifier.trim().toLowerCase() + '/activate', { token: token.trim(), password });
    if (response) setResult(response);
  }}>
    <State state={action.state} />
    {mismatch && <p role="alert">{copyText('Mật khẩu nhập lại chưa khớp.')}</p>}
    {!initial?.identifier && <Field label="Mã hồ sơ đăng ký" name="identifier" pattern={uuidPattern} required />}
    {initial?.identifier && <input type="hidden" name="identifier" value={initial.identifier} />}
    {!initial?.token && <div className="portal-field">
      <Field label="Mã kích hoạt cư dân" name="token" type={showToken ? 'text' : 'password'} pattern={tokenPattern} autoComplete="off" required />
      <button type="button" className="button-secondary" onClick={() => setShowToken(prev => !prev)}>
        {copyText(showToken ? 'Ẩn mã kích hoạt' : 'Hiện mã kích hoạt')}
      </button>
    </div>}
    {initial?.token && <input type="hidden" name="token" value={initial.token} />}
    <Field label="Mật khẩu mới" name="password" type={showPassword ? 'text' : 'password'} minLength={12} maxLength={128} autoComplete="new-password" required />
    <Field label="Nhập lại mật khẩu" name="confirm" type={showPassword ? 'text' : 'password'} minLength={12} maxLength={128} autoComplete="new-password" required />
    <div className="registration-actions">
      <button type="button" className="button-text" onClick={() => setShowPassword(prev => !prev)}>
        {copyText(showPassword ? 'Ẩn mật khẩu' : 'Hiện mật khẩu')}
      </button>
    </div>
    <button className="button-primary" type="submit" disabled={action.state.loading}>{copyText('Kích hoạt')}</button>
  </form>;
}

function OwnerRequests({ client, unitId }) {
  const queue = usePortalData(client, root + '/owner', { unit_id: unitId });
  const action = useRegistrationAction(client);
  return <section className="surface portal-form registration-stack">
    <h2>{copyText('Yêu cầu liên kết căn hộ của tôi')}</h2>
    <State state={queue} /><State state={action.state} />
    {queue.data?.items?.length === 0 && <p>{copyText('Chưa có yêu cầu liên kết đang chờ.')}</p>}
    {queue.data?.items?.map(row => <div className="registration-list-row" key={row.id}>
      <div><strong>{row.full_name}</strong><p>{copyText(relationships[row.relationship_type])}</p></div>
      {row.owner_confirmed ? <strong>{copyText('Đã xác nhận')}</strong> : <button className="button-secondary" type="button"
        disabled={action.state.loading} onClick={async () => {
          if (await action.send('/owner/' + row.id + '/confirm', {})) queue.refresh();
        }}>{copyText('Xác nhận liên kết')}</button>}
    </div>)}
  </section>;
}

function ApartmentLinkShare({ client, unitId }) {
  const [issued, setIssued] = useState(null);
  const [copied, setCopied] = useState(false);
  const action = useRegistrationAction(client);
  const url = issued ? `${window.location.origin}${window.location.pathname}${apartmentLinkPrefix}${new URLSearchParams({ code: issued.code })}` : '';
  return <section className="surface portal-form registration-stack">
    <h2>{copyText('Chia sẻ liên kết căn hộ')}</h2>
    <p>{copyText('Gửi liên kết cho người đăng ký để điền sẵn khu đô thị, tòa nhà và căn hộ.')}</p>
    <State state={action.state} />
    {!issued && <button type="button" className="button-primary" disabled={action.state.loading} onClick={async () => {
      const result = await action.send('/owner/apartment-links', { unit_id: unitId });
      if (result) setIssued(result);
    }}>{copyText('Tạo liên kết căn hộ')}</button>}
    {issued && <>
      <p>{phrase('Liên kết dùng đến {0}.', when(issued.expires_at))}</p>
      <Field label="Liên kết đăng ký căn hộ" readOnly value={url} onFocus={event => event.target.select()} />
      <Field label="Mã liên kết căn hộ" readOnly value={issued.code} onFocus={event => event.target.select()} />
      <div className="registration-actions"><button type="button" className="button-secondary" onClick={async () => {
        try { await navigator.clipboard.writeText(url); setCopied(true); }
        catch { setCopied(false); }
      }}>{copyText('Sao chép liên kết')}</button>{copied && <span role="status">{copyText('Đã sao chép liên kết.')}</span>}</div>
    </>}
  </section>;
}

export function ResidentRegistrationWorkspace({ client, unitId, isOwner, apartmentCode }) {
  const [selected, setMode] = useState(null);
  const mode = selected || (apartmentCode || !isOwner ? 'link' : 'owner');
  return <section className="registration-stack">
    <h1>{copyText('Liên kết căn hộ')}</h1>
    <nav className="portal-tabs" aria-label={copyText('Liên kết căn hộ')}>
      {isOwner && <button type="button" className={mode === 'owner' ? 'button-primary' : 'button-secondary'} aria-pressed={mode === 'owner'}
        onClick={() => setMode('owner')}>{copyText('Yêu cầu cần xác nhận')}</button>}
      <button type="button" className={mode === 'link' ? 'button-primary' : 'button-secondary'} aria-pressed={mode === 'link'}
        onClick={() => setMode('link')}>{copyText('Đăng ký thêm căn hộ')}</button>
      <button type="button" className={mode === 'track' ? 'button-primary' : 'button-secondary'} aria-pressed={mode === 'track'}
        onClick={() => setMode('track')}>{copyText('Theo dõi hồ sơ đăng ký')}</button>
    </nav>
    {mode === 'owner' && isOwner && <><ApartmentLinkShare client={client} unitId={unitId} /><OwnerRequests client={client} unitId={unitId} /></>}
    {mode === 'link' && <section className="surface portal-form"><ResidentRegistrationForm client={client} linkMode apartmentCode={apartmentCode} /></section>}
    {mode === 'track' && <section className="surface portal-form"><ResidentRegistrationTracking client={client} /></section>}
  </section>;
}

function RegistrationReview({ client, row, onChange, onReload }) {
  const [decision, setDecision] = useState('APPROVE');
  const [existingPerson, setExistingPerson] = useState('');
  const [showVerifyId, setShowVerifyId] = useState(false);
  const [issued, setIssued] = useState(null);
  const [resultNotice, setResultNotice] = useState('');
  const [evidenceError, setEvidenceError] = useState(false);
  const evidenceErrorId = useId();
  const resultRef = useRef(null);
  const action = useRegistrationAction(client);
  const reviewIdSpec = identitySpec(row.identity_type || 'CCCD');

  useEffect(() => { if (resultNotice) resultRef.current?.focus(); }, [resultNotice]);

  const applyResult = (result, reason) => {
    const status = result.status || row.status;
    const delivery = result.activation_delivery ?? result.delivery ?? row.activation_delivery;
    onChange({ id: row.id, version: result.version, status, activation_delivery: delivery,
      decision_reason: reason ?? row.decision_reason });
    setIssued(result.token ? result : null);
    if (result.delivery_error === 'ERR-MAIL-NOT-CONFIGURED') {
      setResultNotice('Hồ sơ đã duyệt. Hệ thống chưa cấu hình gửi email. Có thể cấp mã tại quầy.');
    } else if (delivery === 'EMAIL_FAILED') {
      setResultNotice('Hồ sơ đã duyệt. Gửi email chưa thành công. Bạn có thể gửi lại liên kết.');
    } else if (status === 'APPROVED' && delivery === 'EMAIL') {
      setResultNotice('Hồ sơ đã duyệt và liên kết kích hoạt đã gửi qua email.');
    } else if (status === 'APPROVED' && delivery === 'COUNTER') {
      setResultNotice('Hồ sơ đã duyệt và mã kích hoạt đã sẵn sàng bàn giao.');
    } else {
      setResultNotice(statuses[status]);
    }
  };

  const deliveryInput = event => {
    const form = event.currentTarget;
    const channel = event.nativeEvent.submitter?.value;
    const data = Object.fromEntries(new FormData(form));
    const evidence = form.elements.namedItem('evidence_reference');
    if (channel === 'COUNTER' && (data.evidence_reference?.trim().length ?? 0) < 3) {
      setEvidenceError(true);
      evidence?.focus();
      return null;
    }
    setEvidenceError(false);
    for (const key of ['evidence_reference', 'identity_number', 'person_id']) {
      if (typeof data[key] === 'string' && !data[key].trim()) delete data[key];
    }
    return { data, channel };
  };

  const sendDecision = async event => {
    event.preventDefault();
    const input = deliveryInput(event);
    if (!input) return;
    setResultNotice('');
    const { data, channel } = input;
    const activation = channel === 'EMAIL' || channel === 'COUNTER' ? { activation_channel: channel } : {};
    const result = await action.send('/review/' + row.id + '/decision', {
      ...data, ...activation, expected_version: row.version, action: decision,
    });
    if (result) applyResult(result, data.reason);
  };
  const sendActivation = async event => {
    event.preventDefault();
    const input = deliveryInput(event);
    if (!input?.channel) return;
    setResultNotice('');
    const result = await action.send('/review/' + row.id + '/activation', {
      ...input.data, expected_version: row.version, channel: input.channel,
    });
    if (result) applyResult(result);
  };
  const evidenceProps = {
    name: 'evidence_reference', minLength: 3, maxLength: 200,
    'aria-invalid': evidenceError || undefined, 'aria-describedby': evidenceError ? evidenceErrorId : undefined,
    onInput: () => setEvidenceError(false),
  };
  const evidenceHint = evidenceError && <p className="registration-field-error" role="alert" id={evidenceErrorId}>
    {copyText('Nhập căn cứ đối chiếu để giao mã tại quầy.')}
  </p>;
  const needsCounterEvidence = !row.owner_confirmed || Boolean(existingPerson)
    || (!row.existing_account && row.relationship_type === 'owner');
  const blockApprove = decision === 'APPROVE' && row.duplicate_identity;
  const reloadRequired = action.state.error?.status === 409 || action.state.error?.code === 'ERR-NETWORK';
  const showDeliveryForm = row.status === 'APPROVED' && !issued?.token;

  return <section className="surface portal-form registration-stack registration-review" aria-busy={Boolean(action.state.loading)}>
    <h2>{row.full_name}</h2>
    <p>{row.building_name} · {row.unit_number} · {copyText(relationships[row.relationship_type])} · {copyText(residencies[row.residency_type])}</p>
    <StatusNote row={row} />
    <dl className="portal-facts">
      {row.identity_suffix && <div><dt>{copyText('Giấy tờ định danh (4 ký tự cuối)')}</dt><dd>{codeLabel(row.identity_type || 'CCCD')} · ***{row.identity_suffix}</dd></div>}
      {row.birth_date && <div><dt>{copyText('Ngày sinh')}</dt><dd>{row.birth_date}</dd></div>}
      {row.phone_masked && <div><dt>{copyText('Số điện thoại')}</dt><dd>{row.phone_masked}</dd></div>}
      {row.email_masked && <div><dt>Email</dt><dd>{row.email_masked}</dd></div>}
      <div><dt>{copyText('Xác nhận của chủ căn')}</dt><dd>{copyText(row.owner_confirmed ? 'Đã xác nhận' : 'Chờ xác nhận')}</dd></div>
    </dl>
    {row.duplicate_identity && <p role="alert">{copyText('Định danh đã có tài khoản. Hướng dẫn cư dân đăng nhập để liên kết căn hộ.')}</p>}
    {row.supplement && <p>{copyText('Nội dung bổ sung')} · {row.supplement}</p>}
    {resultNotice && <p className="registration-result" tabIndex={-1} ref={resultRef} role="status">{copyText(resultNotice)}</p>}
    <State state={action.state} />
    {reloadRequired && <button type="button" className="button-secondary" onClick={onReload}>{copyText('Tải lại hồ sơ')}</button>}
    {row.status === 'SUBMITTED' && <>
      <div className="registration-actions registration-decisions" role="group" aria-label={copyText('Quyết định xử lý')}>
        {[['APPROVE', 'Duyệt hồ sơ'], ['SUPPLEMENT', 'Yêu cầu bổ sung'], ['REJECT', 'Từ chối']].map(([value, label]) => (
          <button type="button" className="button-secondary" key={value} aria-pressed={decision === value}
            disabled={action.state.loading} onClick={() => { setDecision(value); setEvidenceError(false); }}>{copyText(label)}</button>
        ))}
      </div>
      <form className="registration-stack" key={decision} onSubmit={sendDecision}>
        {decision === 'APPROVE' && !blockApprove && <>
          {!row.existing_account && <div className="portal-field">
            <Field label="Số định danh đã đối chiếu" name="identity_number" type={showVerifyId ? 'text' : 'password'}
              autoComplete="off" inputMode={reviewIdSpec.inputMode} pattern={reviewIdSpec.pattern}
              minLength={reviewIdSpec.minLength} maxLength={reviewIdSpec.maxLength} required />
            <button type="button" className="button-secondary" onClick={() => setShowVerifyId(prev => !prev)}>{copyText(showVerifyId ? 'Ẩn số định danh' : 'Hiện số định danh')}</button>
          </div>}
          {!row.existing_account && row.matching_people?.length > 0 && <Field label="Hồ sơ cá nhân đã có"><select name="person_id" value={existingPerson}
            onChange={event => setExistingPerson(event.target.value)} required={row.relationship_type === 'owner'}>
            <option value="">{copyText('Chọn hồ sơ phù hợp')}</option>
            {row.matching_people.map(person => <option key={person.id} value={person.id}>{person.full_name} · {person.id.slice(0, 8)}</option>)}
          </select></Field>}
          <Field label="Căn cứ đối chiếu tại quầy" {...evidenceProps} required={needsCounterEvidence} />
          {evidenceHint}
        </>}
        {!blockApprove && <>
          <Field label={decision === 'SUPPLEMENT' ? 'Thông tin cần bổ sung' : 'Lý do xử lý'}>
            <textarea name="reason" required minLength={3} maxLength={1000} />
          </Field>
          <div className="registration-actions registration-review-actions">
            {decision === 'APPROVE' && !row.existing_account && <>
              {row.email_masked && <button type="submit" className="button-primary" value="EMAIL" disabled={action.state.loading}>{copyText('Duyệt và gửi liên kết kích hoạt')}</button>}
              <button type="submit" className={row.email_masked ? 'button-secondary' : 'button-primary'}
                value="COUNTER" disabled={action.state.loading}>{copyText('Duyệt và cấp mã tại quầy')}</button>
              <button type="submit" className="button-text" disabled={action.state.loading}>{copyText('Duyệt trước, cấp sau')}</button>
            </>}
            {decision === 'APPROVE' && row.existing_account && <button type="submit" className="button-primary" disabled={action.state.loading}>{copyText('Duyệt liên kết căn hộ')}</button>}
            {decision !== 'APPROVE' && <button type="submit" className={decision === 'REJECT' ? 'button-danger' : 'button-primary'}
              disabled={action.state.loading}>{copyText(decision === 'SUPPLEMENT' ? 'Gửi yêu cầu bổ sung' : 'Xác nhận từ chối')}</button>}
          </div>
        </>}
      </form>
    </>}
    {row.status === 'APPROVED' && <>
      {!resultNotice && row.activation_delivery && <p role="status">{copyText(deliveries[row.activation_delivery])}</p>}
      {showDeliveryForm && <form className="registration-stack" onSubmit={sendActivation}>
        <Field label="Mã đối chiếu khi giao tại quầy" {...evidenceProps} />
        {evidenceHint}
        <div className="registration-actions registration-review-actions">
          {row.email_masked && <button className="button-primary" type="submit" value="EMAIL" disabled={action.state.loading}>
            {copyText(row.activation_delivery?.startsWith('EMAIL') ? 'Gửi lại liên kết' : 'Gửi liên kết kích hoạt')}
          </button>}
          <button className={row.email_masked ? 'button-secondary' : 'button-primary'} type="submit" value="COUNTER"
            disabled={action.state.loading}>{copyText('Cấp mã tại quầy')}</button>
        </div>
      </form>}
      {issued?.token && <div className="registration-note">
        <p>{phrase('Giao mã trực tiếp cho cư dân đã đối chiếu. Mã dùng một lần, hết hạn lúc {0}.', when(issued.expires_at))}</p>
        <Field label="Mã hồ sơ đăng ký" readOnly value={row.id} />
        <Field label="Mã kích hoạt cư dân" readOnly value={issued.token} />
        <button className="button-secondary" type="button" onClick={() => setIssued(null)}>{copyText('Ẩn mã')}</button>
      </div>}
    </>}
  </section>;
}

export function ResidentRegistrationReviewQueue({ client, buildingId, unitId, initialRecordId = '' }) {
  const [page, setPage] = useState(1);
  const [status, setStatus] = useState('');
  const [identifier, setIdentifier] = useState(initialRecordId);
  const [selected, setSelected] = useState(initialRecordId || null);
  const [updates, setUpdates] = useState({});
  const queue = usePortalData(client, root + '/review', { building_id: buildingId, unit_id: unitId, registration_id: identifier, status, page });
  useEffect(() => { if (queue.data) setUpdates({}); }, [queue.data]);
  return <section className="registration-stack">
    <h2>{copyText('Duyệt đăng ký cư dân')}</h2>
    <form className="registration-actions" onSubmit={event => {
      event.preventDefault();
      const value = new FormData(event.currentTarget).get('identifier').trim();
      setIdentifier(value);
      setStatus('');
      setPage(1);
      setSelected(value.toLowerCase() || null);
    }}>
      <Field label="Mã hồ sơ đăng ký" name="identifier" pattern={uuidPattern} defaultValue={initialRecordId} />
      <button className="button-secondary" type="submit">{copyText('Tra cứu hồ sơ')}</button>
    </form>
    <div className="registration-actions">
      <Field label="Trạng thái hồ sơ"><select value={status} onChange={event => { setStatus(event.target.value); setPage(1); setSelected(null); }}>
        <option value="">{copyText('Hồ sơ cần xử lý')}</option>
        {Object.entries(statuses).map(([value, label]) => <option key={value} value={value}>{copyText(label)}</option>)}
      </select></Field>
      <button className="button-secondary" type="button" onClick={queue.refresh}>{copyText('Làm mới')}</button>
    </div>
    <State state={queue} />
    {!queue.loading && queue.data?.items?.length === 0 && <p>{copyText('Chưa có hồ sơ đăng ký trong phạm vi này.')}</p>}
    {queue.data?.items?.map(original => {
      const item = { ...original, ...updates[original.id] };
      return <div key={item.id}><div className="surface registration-list-row">
      <div><strong>{item.full_name}</strong><p>{item.building_name} · {item.unit_number}</p></div>
      <span>{copyText(statuses[item.status])}</span>
      <button type="button" className="button-secondary" aria-expanded={selected === item.id}
        onClick={() => setSelected(selected === item.id ? null : item.id)}>{copyText(selected === item.id ? 'Đóng hồ sơ' : 'Mở hồ sơ')}</button>
    </div>
      {selected === item.id && <RegistrationReview client={client} row={item}
        onChange={update => setUpdates(previous => ({ ...previous, [update.id]: update }))} onReload={queue.refresh} />}
    </div>;
    })}
    {(page > 1 || queue.data?.has_more) && <div className="registration-actions">
      <button type="button" className="button-secondary" disabled={page <= 1 || queue.loading} onClick={() => { setPage(page - 1); setSelected(null); }}>{copyText('Trang trước')}</button>
      <span>{phrase('Trang {0}', page)}</span>
      <button type="button" className="button-secondary" disabled={!queue.data?.has_more || queue.loading} onClick={() => { setPage(page + 1); setSelected(null); }}>{copyText('Trang sau')}</button>
    </div>}
  </section>;
}
