import catalogCore from './catalogCore.json' with { type: 'json' };
import { codeMessages } from './codeMessages.js';

const catalog = { ...catalogCore };
const listeners = new Set();
let englishLoaded = false;
let englishPromise = null;
let catalogRevision = 0;

function notifyCatalogListeners() {
  catalogRevision += 1;
  for (const listener of listeners) listener(catalogRevision);
}

export function ensureMessageCatalog(targetLanguage = language) {
  if (targetLanguage !== 'en' || englishLoaded) return Promise.resolve(catalogRevision);
  if (!englishPromise) {
    englishPromise = import('./catalogEn.json')
      .then(mod => {
        Object.assign(catalog, mod.default || mod);
        englishLoaded = true;
        notifyCatalogListeners();
        return catalogRevision;
      })
      .catch(() => {
        englishPromise = null;
        return catalogRevision;
      });
  }
  return englishPromise;
}

export function subscribeMessageCatalog(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function getMessageCatalogRevision() {
  return catalogRevision;
}

let language = 'vi';
export function setMessageLanguage(value) {
  language = value === 'en' ? 'en' : 'vi';
  if (language === 'en') void ensureMessageCatalog('en');
}
export function messageLocale() { return language === 'vi' ? 'vi-VN' : 'en-GB'; }

export function message(value) {
  if (typeof value !== 'string' || !value.trim()) return value;
  const key = value.trim().replace(/\s+/g, ' ');
  const entry = Object.hasOwn(catalog, key) ? catalog[key] : undefined;
  if (entry === undefined) return value;
  const text = Array.isArray(entry) ? entry[language === 'vi' ? 0 : 1] : language === 'vi' ? key : entry;
  return value.match(/^\s*/)[0] + text + value.match(/\s*$/)[0];
}

export function formatNumber(value) {
  return new Intl.NumberFormat(messageLocale()).format(value);
}

export function phrase(template, ...values) {
  return message(template).replace(/\{(\d+)\}/g, (_, index) => {
    const value = values[Number(index)];
    return value == null ? '' : typeof value === 'number' ? formatNumber(value) : String(value);
  });
}

export function roleLabels(value) {
  return String(value ?? '').split(' · ').map(message).join(' · ');
}

export function codeLabel(code) {
  if (code == null || code === '') return '—';
  const pair = Object.hasOwn(codeMessages, code) ? codeMessages[code] : null;
  return pair ? pair[language === 'vi' ? 0 : 1] : message('Không xác định');
}

const HTTP_ERRORS = {
  400: ['Yêu cầu chưa hợp lệ. Vui lòng kiểm tra lại thông tin.', 'The request is invalid. Check the information and try again.'],
  401: ['Không thể xác thực. Vui lòng kiểm tra thông tin đăng nhập.', 'Unable to authenticate. Check your sign-in details.'],
  403: ['Bạn chưa được cấp quyền thực hiện thao tác này.', 'You do not have permission to perform this action.'],
  404: ['Không tìm thấy thông tin trong phạm vi được cấp quyền.', 'This information could not be found within your access scope.'],
  409: ['Thông tin đã thay đổi hoặc thao tác đang bị trùng. Vui lòng tải lại và kiểm tra.', 'The information has changed or the action conflicts with another update. Refresh and check the details.'],
  422: ['Một số thông tin chưa hợp lệ. Vui lòng kiểm tra các trường đã nhập.', 'Some information is invalid. Check the fields you entered.'],
  429: ['Bạn đã gửi quá nhiều yêu cầu. Vui lòng thử lại sau.', 'You have sent too many requests. Please try again later.'],
};
const SERVER_ERROR = ['Không thể hoàn tất yêu cầu. Vui lòng thử lại.', 'Unable to complete the request. Please try again.'];
const API_ERRORS = {
  'ERR-NETWORK': ['Không thể kết nối. Vui lòng kiểm tra mạng và thử lại.', 'Unable to connect. Check your connection and try again.'],
  'ERR-SCOPE-NOTFOUND': HTTP_ERRORS[404],
  'ERR-INVALID-RESPONSE': ['Không thể đọc phản hồi từ máy chủ.', 'The server response could not be read.'],
  'ERR-METER-ASSESSMENT-DISABLED': ['Tính năng đánh giá mức tiêu thụ chưa được bật.', 'Consumption assessment is disabled.'],
  'ERR-METER-ASSIGNMENT-CHANGED': ['Thông tin gắn công tơ đã thay đổi. Hãy tải lại danh sách và chọn lại công tơ.', 'The meter assignment has changed. Reload the list and select the meter again.'],
  'ERR-BRIEF-WEEK': ['Chọn ngày thứ Hai của tuần hiện tại hoặc một tuần trước.', 'Choose the Monday of the current week or an earlier week.'],
  'ERR-BRIEF-DISABLED': ['Tính năng bản tin điều hành chưa được bật.', 'Executive briefings are disabled.'],
  'ERR-LEASE-CHECK-DISABLED': ['Tính năng kiểm tra hợp đồng thuê chưa được bật.', 'Lease document checks are disabled.'],
  'ERR-LEASE-CHECK-STATE': ['Chỉ kiểm tra hồ sơ thuê đang tiếp nhận hoặc cần bổ sung.', 'Only submitted leases or those awaiting information can be checked.'],
  'ERR-LEASE-CHECK-FILE': ['Chọn ảnh hợp đồng JPEG hoặc PNG tối đa 10 MB.', 'Choose a JPEG or PNG lease image up to 10 MB.'],
  'ERR-LEASE-CHECK-UNAVAILABLE': ['Tạm thời chưa đọc được hợp đồng. Bạn vẫn có thể mở tệp để kiểm tra.', 'The lease is temporarily unreadable. You can still open the original document.'],
  'ERR-LEASE-CHECK-CHANGED': ['Tài liệu đã thay đổi. Hãy tải lại hồ sơ để tiếp tục.', 'The document has changed. Refresh the dossier to continue.'],
  'ERR-TRANSLATION-DISABLED': ['Tính năng dịch tự động hiện chưa được bật.', 'Automated translation is currently disabled.'],
  'ERR-TRANSLATION-UNAVAILABLE': ['Tạm thời chưa dịch được nội dung này. Bạn vẫn có thể xem nguyên bản.', 'Translation is temporarily unavailable. You can still view the original text.'],
  'ERR-ASSISTANT-WORKFLOW-DISABLED': ['Trợ lý hội thoại đa bước hiện chưa được bật.', 'Multi-step AI chat workflow is currently disabled.'],
  'ERR-ASSISTANT-WORKFLOW-UNAVAILABLE': ['Trợ lý hội thoại đa bước tạm thời chưa phản hồi được.', 'Multi-step AI chat workflow is temporarily unavailable.'],
  'ERR-ASSISTANT-CHECKPOINT-STALE': ['Đề xuất này đã được xử lý hoặc không còn hiệu lực.', 'This proposal has already been processed or is no longer active.'],
};

export function errorMessage(error) {
  if (!error) return '';
  const original = typeof error === 'string' ? error : error.message;
  const translated = message(original);
  const key = typeof original === 'string' ? original.trim().replace(/\s+/g, ' ') : '';
  if (Object.hasOwn(catalog, key)) return translated;
  const pair = API_ERRORS[error.code] || HTTP_ERRORS[error.status] || SERVER_ERROR;
  if (language === 'vi' && !error.status && original && /[À-ỹđĐ]/.test(original)) return original;
  return pair[language === 'vi' ? 0 : 1];
}
