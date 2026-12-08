import React, { createContext, useContext, useEffect, useLayoutEffect, useState } from 'react';
import { Moon, Sun } from 'lucide-react';
import { DEFAULT_PREFERENCES, loadPreferences, nextThemeChange, normalizePreferences, PREFERENCES_KEY, resolveTheme } from './displayPreferences.js';
import { ensureMessageCatalog, getMessageCatalogRevision, setMessageLanguage, subscribeMessageCatalog } from './messages.js';

const PreferenceContext = createContext({ ...DEFAULT_PREFERENCES, update: () => {} });
const systemTheme = () => window.matchMedia('(prefers-color-scheme: dark)');
const prefersDarkNow = () => Boolean(globalThis.window?.matchMedia?.('(prefers-color-scheme: dark)')?.matches);

function applyPreferences(preferences) {
  document.documentElement.lang = preferences.language;
  document.documentElement.dataset.theme = resolveTheme(preferences, systemTheme().matches);
  setMessageLanguage(preferences.language);
}

export function initializePreferences() {
  const preferences = loadPreferences();
  applyPreferences(preferences);
  return preferences;
}

export function PreferencesProvider({ initial, children }) {
  const [preferences, setPreferences] = useState(initial);
  const [catalogRevision, setCatalogRevision] = useState(getMessageCatalogRevision);
  useEffect(() => {
    const unsubscribe = subscribeMessageCatalog(setCatalogRevision);
    if (preferences.language === 'en') void ensureMessageCatalog('en');
    return unsubscribe;
  }, [preferences.language]);
  const update = patch => {
    const next = normalizePreferences({ ...preferences, ...patch });
    applyPreferences(next);
    setPreferences(next);
    try { window.localStorage.setItem(PREFERENCES_KEY, JSON.stringify(next)); } catch { /* The current tab can still use the selection. */ }
  };

  useLayoutEffect(() => {
    applyPreferences(preferences);
    const query = systemTheme();
    let timer;
    const refresh = () => {
      document.documentElement.dataset.theme = resolveTheme(preferences, query.matches);
      clearTimeout(timer);
      if (preferences.theme === 'scheduled') {
        timer = setTimeout(refresh, nextThemeChange(preferences) + 25);
      }
    };
    refresh();
    query.addEventListener('change', refresh);
    window.addEventListener('focus', refresh);
    document.addEventListener('visibilitychange', refresh);
    return () => {
      clearTimeout(timer);
      query.removeEventListener('change', refresh);
      window.removeEventListener('focus', refresh);
      document.removeEventListener('visibilitychange', refresh);
    };
  }, [preferences]);

  return <PreferenceContext.Provider value={{ ...preferences, catalogRevision, update }}>{children}</PreferenceContext.Provider>;
}

export function usePreferences() {
  return useContext(PreferenceContext);
}

export function LanguageSelect() {
  const { language, update } = usePreferences();
  const english = language === 'en';
  return <label className="display-control">
    <span>{english ? 'Language' : 'Ngôn ngữ'}</span>
    <select aria-label={english ? "Language" : "Ngôn ngữ"} value={language} onChange={event => update({ language: event.target.value })}>
      <option value="vi">{english ? 'Vietnamese' : 'Tiếng Việt'}</option>
      <option value="en">{english ? 'English' : 'Tiếng Anh'}</option>
    </select>
  </label>;
}

export function ThemeToggle() {
  const preferences = usePreferences();
  const isDark = resolveTheme(preferences, prefersDarkNow()) === 'dark';
  const english = preferences.language === 'en';
  const label = isDark
    ? (english ? 'Switch to light theme' : 'Chuyển sang giao diện sáng')
    : (english ? 'Switch to dark theme' : 'Chuyển sang giao diện tối');
  return <button
    type="button"
    className="theme-toggle-btn"
    onClick={() => preferences.update({ theme: isDark ? 'light' : 'dark' })}
    aria-label={label}
    title={label}
    aria-pressed={isDark}
  >
    {isDark ? <Sun size={18} aria-hidden="true" /> : <Moon size={18} aria-hidden="true" />}
  </button>;
}

export function DisplaySettings() {
  const { language, theme, lightFrom, darkFrom, update } = usePreferences();
  const [times, setTimes] = useState({ lightFrom, darkFrom });
  const [saved, setSaved] = useState(false);
  const english = language === 'en';
  const modes = english
    ? { light: 'Light', dark: 'Dark', system: 'Follow device settings', scheduled: 'Scheduled' }
    : { light: 'Sáng', dark: 'Tối', system: 'Theo thiết bị', scheduled: 'Theo giờ' };
  useEffect(() => { setTimes({ lightFrom, darkFrom }); }, [lightFrom, darkFrom]);
  const invalid = !times.lightFrom || !times.darkFrom || times.lightFrom === times.darkFrom;
  return <section className="surface portal-form" aria-labelledby="display-settings-heading">
    <h2 id="display-settings-heading">{english ? 'Display settings' : 'Cài đặt hiển thị'}</h2>
    <div className="display-settings-grid">
      <LanguageSelect />
      <label className="display-control">
        <span>{english ? 'Appearance' : 'Chế độ hiển thị'}</span>
        <select aria-label={english ? "Appearance" : "Chế độ hiển thị"} value={theme} onChange={event => { setSaved(false); update({ theme: event.target.value }); }}>
          {Object.entries(modes).map(([value, name]) => <option key={value} value={value}>{name}</option>)}
        </select>
      </label>
    </div>
    {theme === 'scheduled' && <form className="display-schedule" onSubmit={event => {
      event.preventDefault();
      if (!invalid) { update(times); setSaved(true); }
    }}>
      <p>{english ? 'The schedule follows the time on this device.' : 'Lịch chuyển chế độ sử dụng giờ trên thiết bị này.'}</p>
      <div className="display-settings-grid">
        {[['lightFrom', english ? 'Switch to light at' : 'Chuyển sang chế độ sáng lúc'], ['darkFrom', english ? 'Switch to dark at' : 'Chuyển sang chế độ tối lúc']].map(([field, label]) =>
          <label className="display-control" key={field}><span>{label}</span><input type="time" required value={times[field]} onChange={event => {
            setSaved(false);
            setTimes({ ...times, [field]: event.target.value });
          }} /></label>
        )}
      </div>
      {invalid && <p role="status">{english ? 'Choose two different times.' : 'Chọn hai giờ chuyển chế độ khác nhau.'}</p>}
      <button className="button-primary" type="submit" disabled={invalid}>{english ? 'Save schedule' : 'Lưu lịch hiển thị'}</button>
      {saved && <p role="status">{english ? 'Display schedule saved.' : 'Đã lưu lịch hiển thị.'}</p>}
    </form>}
  </section>;
}
