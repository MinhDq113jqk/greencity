export const ASSISTANT_ANIMATIONS = Object.freeze({
  welcome: Object.freeze({
    src: '/assistant-animations/01_chao_hoi.gif',
    label: 'Chào hỏi',
    duration: 1380,
  }),
  idle: Object.freeze({
    src: '/assistant-animations/02_cho.gif',
    label: 'Đang chờ',
    duration: 0,
  }),
  hover: Object.freeze({
    src: '/assistant-animations/03_vui_mung.gif',
    label: 'Vui mừng',
    duration: 1440,
  }),
  listen: Object.freeze({
    src: '/assistant-animations/04_lang_nghe.gif',
    label: 'Đang lắng nghe',
    duration: 0,
  }),
  talk: Object.freeze({
    src: '/assistant-animations/05_dang_noi.gif',
    label: 'Đang trả lời',
    duration: 0,
  }),
  success: Object.freeze({
    src: '/assistant-animations/06_hoan_thanh.gif',
    label: 'Hoàn thành',
    duration: 2000,
  }),
});

export function resolveMascotState({ state, thinking = false, listening = false, transient = null } = {}) {
  if (state && Object.prototype.hasOwnProperty.call(ASSISTANT_ANIMATIONS, state)) return state;
  if (thinking) return 'talk';
  if (transient === 'success') return 'success';
  if (listening) return 'listen';
  if (transient === 'welcome') return 'welcome';
  if (transient === 'hover') return 'hover';
  return 'idle';
}
