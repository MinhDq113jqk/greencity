import { codeLabel, message, messageLocale, phrase } from './messages.js';

export function notificationCopy(item, fallbackBody = '') {
  const snapshot = item.template_snapshot;
  const authored = item.template_code === 'PORTAL_CONTENT' || snapshot?.template_revision != null;
  const title = snapshot?.title ?? item.title;
  const displayTitle = title?.startsWith('Nhắc mốc nghiệp vụ: ')
    ? phrase('Nhắc mốc nghiệp vụ: {0}', title.slice('Nhắc mốc nghiệp vụ: '.length))
    : message(title);
  const body = snapshot?.body ?? snapshot?.detail ?? snapshot?.message ?? item.detail;
  return {
    title: title ? authored ? title : displayTitle : message('Thông báo hệ thống'),
    body: body ? authored ? body : translateNotificationBody(body, snapshot?.title) : fallbackBody,
  };
}

function translateNotificationBody(body, title) {
  if (title === 'Nhắc thanh toán') {
    const match = /^Hóa đơn ([^:]+): ([\d,]+) VND\. (.+)$/s.exec(body);
    if (match) return phrase('Hóa đơn {0}: {1}. {2}', match[1], new Intl.NumberFormat(messageLocale(), { style: 'currency', currency: 'VND' }).format(Number(match[2].replaceAll(',', ''))), match[3]);
  }
  return message(body);
}

export function assistantReplyCopy(reply) {
  if (typeof reply !== 'string') return reply;
  return reply.split('\n').map(line => {
    if (/^Trạng thái: [A-Z][A-Z0-9_]*$/.test(line)) {
      return phrase('Trạng thái: {0}', codeLabel(line.slice('Trạng thái: '.length)));
    }
    if (line.startsWith('Mô tả: ')) {
      return phrase('Mô tả: {0}', line.slice('Mô tả: '.length));
    }
    if (line.startsWith('Đã chuyển đến CSKH: ')) {
      return phrase('Đã chuyển đến bộ phận chăm sóc khách hàng: {0}', line.slice('Đã chuyển đến CSKH: '.length));
    }
    if (line.startsWith('Ban quản lý xin phản hồi nội dung: ')) {
      return phrase('Ban quản lý xin phản hồi nội dung: {0}', line.slice('Ban quản lý xin phản hồi nội dung: '.length));
    }
    const citation = /^\[\d+\] .*\(phiên bản (\d+)\)$/.exec(line);
    return citation ? line.replace(/\(phiên bản \d+\)$/, phrase("(phiên bản {0})", Number(citation[1]))) : message(line);
  }).join('\n');
}
