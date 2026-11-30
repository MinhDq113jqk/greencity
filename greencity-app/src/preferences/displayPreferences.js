export const PREFERENCES_KEY = 'greencity.display-preferences';
export const DEFAULT_PREFERENCES = Object.freeze({
  language: 'vi',
  theme: 'system',
  lightFrom: '06:00',
  darkFrom: '18:00',
});
const validTime = value => typeof value === 'string' && /^(?:[01]\d|2[0-3]):[0-5]\d$/.test(value);
const minuteOf = time => Number(time.slice(0, 2)) * 60 + Number(time.slice(3));
const modes = new Set(['light', 'dark', 'system', 'scheduled']);

export function normalizePreferences(value) {
  const lightFrom = validTime(value?.lightFrom) ? value.lightFrom : DEFAULT_PREFERENCES.lightFrom;
  const darkFrom = validTime(value?.darkFrom) ? value.darkFrom : DEFAULT_PREFERENCES.darkFrom;
  return {
    language: value?.language === 'en' ? 'en' : 'vi',
    theme: modes.has(value?.theme) ? value.theme : 'system',
    lightFrom: lightFrom === darkFrom ? DEFAULT_PREFERENCES.lightFrom : lightFrom,
    darkFrom: lightFrom === darkFrom ? DEFAULT_PREFERENCES.darkFrom : darkFrom,
  };
}

export function loadPreferences() {
  try { return normalizePreferences(JSON.parse(window.localStorage.getItem(PREFERENCES_KEY))); }
  catch { return { ...DEFAULT_PREFERENCES }; }
}

export function resolveTheme(preferences, prefersDark, now = new Date()) {
  if (preferences.theme === 'system') return prefersDark ? 'dark' : 'light';
  if (preferences.theme !== 'scheduled') return preferences.theme;
  const light = minuteOf(preferences.lightFrom);
  const dark = minuteOf(preferences.darkFrom);
  const current = now.getHours() * 60 + now.getMinutes();
  const isLight = light < dark ? current >= light && current < dark : current >= light || current < dark;
  return isLight ? 'light' : 'dark';
}

export function nextThemeChange(preferences, now = new Date()) {
  return Math.min(...[preferences.lightFrom, preferences.darkFrom].map(time => {
    const candidate = new Date(now);
    candidate.setHours(0, minuteOf(time), 0, 0);
    if (candidate <= now) candidate.setDate(candidate.getDate() + 1);
    return +candidate;
  })) - +now;
}
