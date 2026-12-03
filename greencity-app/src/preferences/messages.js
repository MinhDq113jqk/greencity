import catalog from './catalog.json' with { type: 'json' };
import { codeMessages } from './codeMessages.js';

let language = 'vi';
export function setMessageLanguage(value) { language = value === 'en' ? 'en' : 'vi'; }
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
  'ERR-METER-UNIT': ['Công tơ không thuộc căn hộ đã chọn. Hãy tải lại danh sách công tơ.', 'The meter is outside the selected unit. Reload the meter list.'],
  'ERR-METER-PHOTO-DISABLED': ['Tính năng đọc ảnh công tơ chưa được bật.', 'Meter photo reading is disabled.'],
  'ERR-METER-PHOTO-UNAVAILABLE': ['Tạm thời chưa đọc được ảnh. Bạn vẫn có thể nhập chỉ số bằng tay.', 'The photo could not be read. You can still enter the reading manually.'],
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
