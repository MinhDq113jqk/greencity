const assert = require('node:assert/strict');
const { randomUUID } = require('node:crypto');

function departmentQueue(department) {
  const rows = Array.from({ length: 21 }, (_, index) => ({
    id: randomUUID(), code: 'SR-QUEUE-' + (index + 1), title: index === 20 ? 'Kiểm tra lại sảnh' : 'Hồ sơ cũ ' + index,
    building_id: randomUUID(), unit_id: randomUUID(), building_code: 'A', unit_number: 'A-1201',
    routing_department: department, status: index === 20 ? 'IN_PROGRESS' : 'CLOSED',
    routing_status: index === 20 ? 'REWORK' : 'RESOLVED', version: 1, priority: 'HIGH',
    created_at: new Date(Date.now() - index * 60000).toISOString(),
  }));
  return (url, route) => {
    const page = Number(url.searchParams.get('page'));
    const size = Number(url.searchParams.get('page_size'));
    const ordered = url.searchParams.get('work_first') === 'true' ? [rows[20], ...rows.slice(0, 20)] : rows;
    return route.fulfill({ json: {
      page, page_size: size, total: rows.length, status_counts: { all: 21, IN_PROGRESS: 1, CLOSED: 20 },
      items: ordered.slice((page - 1) * size, page * size),
    } });
  };
}

async function verifyDepartmentQueue(page) {
  const panel = page.locator('.dept-routed-section');
  await panel.getByText('Kiểm tra lại sảnh', { exact: true }).waitFor();
  assert.equal(await panel.locator('.dept-routed-card').count(), 1);
  await panel.getByText('1 đang mở', { exact: true }).waitFor();
  await panel.getByRole('button', { name: 'Xem tất cả và lịch sử' }).click();
  await panel.getByRole('button', { name: 'Trang sau' }).click();
  await panel.getByText('Hồ sơ cũ 19', { exact: true }).waitFor();
  await panel.getByText('1 đang mở', { exact: true }).waitFor();
  await panel.getByRole('button', { name: 'Thu gọn' }).click();
  await panel.getByText('Kiểm tra lại sảnh', { exact: true }).waitFor();
  console.log('PASS Department queue prioritizes rework, preserves totals and pages through history');
}

module.exports = { departmentQueue, verifyDepartmentQueue };
