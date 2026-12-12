const assert = require('node:assert/strict');
const fs = require('node:fs');
const http = require('node:http');
const path = require('node:path');
const { randomUUID } = require('node:crypto');
const { chromium } = require('playwright');

const distDir = path.resolve(__dirname, '../dist');
const mime = {
  '.html': 'text/html; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.gif': 'image/gif',
  '.json': 'application/json',
  '.woff2': 'font/woff2',
};

function startDistServer() {
  const server = http.createServer((req, res) => {
    const clean = (req.url || '/').split('?')[0];
    let filePath = path.join(distDir, clean === '/' ? 'index.html' : clean);
    if (!fs.existsSync(filePath) || fs.statSync(filePath).isDirectory()) {
      filePath = path.join(distDir, 'index.html');
    }
    res.writeHead(200, { 'Content-Type': mime[path.extname(filePath)] || 'application/octet-stream' });
    fs.createReadStream(filePath).pipe(res);
  });
  return new Promise(resolve => {
    server.listen(0, '127.0.0.1', () => resolve({ server, baseUrl: `http://127.0.0.1:${server.address().port}/` }));
  });
}

(async () => {
  const { server, baseUrl } = await startDistServer();
  const browser = await chromium.launch({ headless: true, channel: 'msedge' });
  const checks = [];
  const check = (label, condition) => {
    assert.ok(condition, label);
    checks.push(label);
    console.log(`PASS: ${label}`);
  };

  const tenantId = randomUUID();
  const siteId = randomUUID();
  const buildingId = randomUUID();
  const unitId = randomUUID();
  const categoryId = randomUUID();
  const cskhId = randomUUID();
  const techId = randomUUID();
  const residentId = randomUUID();
  const requestId = randomUUID();
  const appointmentId = randomUUID();
  const correlationId = randomUUID();

  const tomorrowDate = new Date(Date.now() + 24 * 60 * 60 * 1000);
  const tomorrow = new Intl.DateTimeFormat('en-CA', { timeZone: 'Asia/Ho_Chi_Minh' }).format(tomorrowDate);
  const [yr, mo, dy] = tomorrow.split('-');
  const displayDate = `${dy}/${mo}/${yr}`;

  const staffAccount = {
    account_id: cskhId,
    tenant_id: tenantId,
    username: 'cskh.appt',
    full_name: 'Lê CSKH',
    roles: ['cskh'],
    active_site_id: siteId,
    allowed_sites: [{ id: siteId, code: 'WEST', name: 'GreenCity West' }],
  };
  const residentAccount = {
    account_id: residentId,
    tenant_id: tenantId,
    username: 'resident.appt',
    full_name: 'Nguyễn Cư Dân',
    roles: ['resident'],
    active_site_id: siteId,
    allowed_sites: [{ id: siteId, code: 'WEST', name: 'GreenCity West' }],
    resident_person_id: residentId,
    resident_unit_ids: [unitId],
  };

  let appointment = null;
  const availabilityQueries = [];
  const residentNotices = [];
  const staffNotices = [];

  const serviceRequest = () => ({
    id: requestId,
    code: 'PA-HEN-001',
    tenant_id: tenantId,
    site_id: siteId,
    building_id: buildingId,
    building_name: 'Tòa B1',
    unit_id: unitId,
    unit_number: 'B1-0501',
    category_id: categoryId,
    category_code: 'TECHNICAL',
    category_name: 'Điện nước',
    linked_request_id: null,
    link_type: null,
    link_reason: null,
    title: 'Rò rỉ van nước nhà tắm',
    description: 'Cần kỹ thuật viên vào căn hộ kiểm tra và thay gioăng van khóa.',
    priority: 'HIGH',
    status: 'IN_PROGRESS',
    created_at: '2026-12-08T02:00:00Z',
    updated_at: '2026-12-08T02:30:00Z',
    sla_started_at: '2026-12-08T02:00:00Z',
    sla_duration_minutes: 240,
    sla_deadline: '2026-12-10T10:00:00Z',
    sla_breached_at: null,
    sla_paused: false,
    owner_account_id: cskhId,
    owner_name: 'Lê CSKH',
    created_by_name: 'Nguyễn Cư Dân',
    resolved_at: null,
    closed_at: null,
    csat_score: null,
    version: 2,
    routing_department: 'TECHNICAL',
    repair_appointment: appointment,
    workflow_events: [],
  });

  const attachApiMock = async (context, role) => {
    const token = role === 'staff' ? 'tok-staff' : 'tok-resident';
    await context.route('**/api/v1/**', async route => {
      const req = route.request();
      const url = new URL(req.url());
      const body = req.postData() ? req.postDataJSON() : null;
      const headers = { 'Content-Type': 'application/json', 'X-Correlation-ID': correlationId };
      const respond = (payload, status = 200) => route.fulfill({ status, headers, body: JSON.stringify(payload) });

      if (url.pathname.endsWith('/auth/login')) return respond({ access_token: token });
      if (url.pathname.endsWith('/auth/me')) return respond(role === 'staff' ? staffAccount : residentAccount);
      if (url.pathname.endsWith('/staff/overview')) {
        return respond({
          role: 'cskh',
          as_of: '2026-12-08T08:00:00Z',
          buildings: [{ id: buildingId, code: 'B1', name: 'Tòa B1' }],
          building_id: null,
          queues: { new_requests: 0, request_attention: 1 },
          priority_items: [{
            id: requestId,
            target_id: requestId,
            queue_key: 'request_attention',
            reference: 'PA-HEN-001',
            title: 'Rò rỉ van nước nhà tắm',
            reason: 'Cần sắp xếp lịch sửa chữa vào căn hộ',
            building: 'Tòa B1',
            building_id: buildingId,
            status: 'IN_PROGRESS',
            priority: 'HIGH',
            urgency: 'high',
            since: '2026-12-08T02:00:00Z',
            due_at: '2026-12-10T10:00:00Z',
          }],
          team: [],
          orders: {},
          previous_productivity: {},
          productivity: Array.from({ length: 7 }, (_, i) => ({
            date: `2026-12-0${i + 2}`,
            counts: {},
          })),
        });
      }
      const p = url.pathname.replace(/^\/api\/v1/, '');
      if (p === '/service-requests' && req.method() === 'GET') {
        const sr = serviceRequest();
        return respond({
          items: [{
            id: sr.id,
            code: sr.code,
            title: sr.title,
            unit_id: sr.unit_id,
            unit_number: sr.unit_number,
            building_id: sr.building_id,
            building_code: 'B1',
            building_name: sr.building_name,
            status: sr.status,
            priority: sr.priority,
            sla_deadline: sr.sla_deadline,
            sla_paused: false,
            created_at: sr.created_at,
            category_code: sr.category_code,
            category_name: sr.category_name,
            owner_name: sr.owner_name,
            work_order_count: 0,
            repair_appointment_status: appointment?.status || null,
            repair_appointment_starts_at: appointment?.starts_at || null,
            repair_appointment_ends_at: appointment?.ends_at || null,
            version: sr.version,
          }],
          page: 1,
          page_size: 20,
          total: 1,
          status_counts: { IN_PROGRESS: 1 },
        });
      }
      if (p === `/service-requests/${requestId}` && req.method() === 'GET') {
        return respond(serviceRequest());
      }
      if (p === `/service-requests/${requestId}/work-orders`) return respond([]);
      if (p === `/service-requests/${requestId}/assignees`) {
        return respond([{ id: cskhId, full_name: 'Lê CSKH', role: 'cskh' }]);
      }
      if (p === `/service-requests/${requestId}/duplicate-suggestions`) {
        return respond({ request_version: 2, items: [] });
      }
      if (p === `/service-requests/${requestId}/appointment-availability`) {
        const targetDay = url.searchParams.get('day') || tomorrow;
        availabilityQueries.push({ day: targetDay, staffId: url.searchParams.get('staff_id') });
        return respond({
          day: targetDay,
          staff_id: techId,
          staff_name: 'Nguyễn Kỹ Thuật 1',
          has_roster_shifts: true,
          shifts: [{ starts_at: `${targetDay}T08:00:00+07:00`, ends_at: `${targetDay}T17:00:00+07:00`, label: 'Ca kỹ thuật ngày' }],
          busy_slots: [{ starts_at: `${targetDay}T09:00:00+07:00`, ends_at: `${targetDay}T10:00:00+07:00`, kind: 'PERSONAL', label: 'Lịch cá nhân bận' }],
          suggested_slots: [
            { starts_at: `${targetDay}T10:00:00+07:00`, ends_at: `${targetDay}T11:00:00+07:00` },
            { starts_at: `${targetDay}T14:00:00+07:00`, ends_at: `${targetDay}T15:00:00+07:00` },
          ],
          candidates: [{ id: techId, full_name: 'Nguyễn Kỹ Thuật 1', role: 'technician', is_primary_assignee: true }],
        });
      }
      if (p === `/service-requests/${requestId}/appointment` && req.method() === 'POST') {
        if (body.starts_at.includes('T09:00')) {
          return respond({
            error: {
              code: 'ERR-APPOINTMENT-CONFLICT',
              message: `Nhân viên đã có lịch bận (Lịch cá nhân bận) trong khung 09:00–10:00 ngày ${displayDate}. Vui lòng chọn khung giờ khác.`,
              correlation_id: correlationId,
            },
          }, 409);
        }
        const nextVersion = (appointment?.version || 0) + 1;
        const isUpdate = Boolean(appointment);
        appointment = {
          id: appointmentId,
          service_request_id: requestId,
          unit_id: unitId,
          unit_number: 'B1-0501',
          building_id: buildingId,
          work_order_id: null,
          assigned_staff_id: techId,
          assigned_staff_name: 'Nguyễn Kỹ Thuật 1',
          proposed_by_id: cskhId,
          proposed_by_name: 'Lê CSKH',
          starts_at: body.starts_at,
          ends_at: body.ends_at,
          status: 'PROPOSED',
          staff_note: body.note || null,
          resident_requested_starts_at: null,
          resident_requested_ends_at: null,
          resident_note: null,
          confirmed_by_name: null,
          confirmed_at: null,
          cancelled_at: null,
          cancel_reason: null,
          version: nextVersion,
          created_at: '2026-12-08T03:00:00Z',
          updated_at: '2026-12-08T03:00:00Z',
        };
        residentNotices.unshift({
          id: randomUUID(),
          template_code: isUpdate ? 'REPAIR_APPOINTMENT_UPDATED' : 'REPAIR_APPOINTMENT_PROPOSED',
          template_snapshot: {
            title: isUpdate ? 'Lịch hẹn sửa chữa đã thay đổi' : 'Đề xuất lịch hẹn sửa chữa',
            body: `Yêu cầu PA-HEN-001: lịch hẹn vào căn hộ đã được cập nhật.`,
            service_request_id: requestId,
            unit_id: unitId,
            appointment_id: appointmentId,
          },
          delivery_status: 'PUBLISHED',
          delivered_at: '2026-12-08T03:00:00Z',
          read_at: null,
          acknowledged_at: null,
          correlation_id: correlationId,
          created_at: '2026-12-08T03:00:00Z',
        });
        return respond(appointment);
      }
      if (p === '/notifications' && req.method() === 'GET') {
        return respond({
          items: staffNotices.map(item => ({
            ...item,
            requires_work: item.template_code === 'REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED' && appointment?.status === 'RESCHEDULE_REQUESTED',
          })),
        });
      }
      if (p.startsWith('/notifications/') && p.endsWith('/read') && req.method() === 'POST') {
        const id = p.split('/')[2];
        const target = staffNotices.find(item => item.id === id);
        if (target) target.read_at = '2026-12-08T03:06:00Z';
        return respond(target || {});
      }
      if (p === '/outbox/events') return respond({ items: [] });
      if (p === '/portal/profile') {
        return respond({
          selected_unit_id: unitId,
          units: [{ id: unitId, unit_number: 'B1-0501', building_id: buildingId, building_name: 'Tòa B1', permissions: ['requests', 'profile'] }],
          relationships: [{ unit_id: unitId, relationship_type: 'owner' }],
        });
      }
      if (p === '/portal/payment-reminders') return respond({ items: [] });
      if (p === '/resident/businesses/recommendations') return respond({ items: [] });
      if (p === '/resident/service-request-options') {
        return respond({
          buildings: [{ id: buildingId, code: 'B1', name: 'Tòa B1' }],
          units: [{ id: unitId, unit_number: 'B1-0501', building_id: buildingId }],
          categories: [{ id: categoryId, code: 'TECHNICAL', name: 'Điện nước', building_id: buildingId }],
        });
      }
      if (p === '/resident/service-requests' && req.method() === 'GET') {
        return respond({ items: [serviceRequest()], page: 1, page_size: 50, total: 1 });
      }
      if (p === `/resident/service-requests/${requestId}` && req.method() === 'GET') {
        return respond(serviceRequest());
      }
      if (p === `/resident/service-requests/${requestId}/timeline`) return respond({ items: [] });
      if (p === `/resident/service-requests/${requestId}/evidence`) return respond({ items: [] });
      if (p === `/portal/requests/${requestId}/messages`) return respond({ items: [], version: 2 });
      if (p === `/resident/service-requests/${requestId}/appointment/reschedule` && req.method() === 'POST') {
        appointment = {
          ...appointment,
          status: 'RESCHEDULE_REQUESTED',
          resident_requested_starts_at: body.preferred_starts_at,
          resident_requested_ends_at: body.preferred_ends_at,
          resident_note: body.reason,
          confirmed_at: null,
          confirmed_by_name: null,
          version: appointment.version + 1,
        };
        staffNotices.unshift({
          id: randomUUID(),
          domain_event_id: randomUUID(),
          delivery_status: 'PUBLISHED',
          read_at: null,
          created_at: '2026-12-08T03:05:00Z',
          template_code: 'REPAIR_APPOINTMENT_RESCHEDULE_REQUESTED',
          template_snapshot: {
            title: 'Cư dân đề nghị đổi giờ sửa chữa',
            body: `Yêu cầu PA-HEN-001: ${body.reason}`,
            task_id: requestId,
            service_request_id: requestId,
            code: 'PA-HEN-001',
            appointment_id: appointmentId,
          },
        });
        return respond(appointment);
      }
      if (p === `/resident/service-requests/${requestId}/appointment/confirm` && req.method() === 'POST') {
        appointment = {
          ...appointment,
          status: 'CONFIRMED',
          confirmed_by_name: 'Nguyễn Cư Dân',
          confirmed_at: '2026-12-08T03:15:00Z',
          resident_requested_starts_at: null,
          resident_requested_ends_at: null,
          version: appointment.version + 1,
        };
        staffNotices.unshift({
          id: randomUUID(),
          domain_event_id: randomUUID(),
          delivery_status: 'PUBLISHED',
          read_at: null,
          created_at: '2026-12-08T03:15:00Z',
          template_code: 'REPAIR_APPOINTMENT_CONFIRMED',
          template_snapshot: {
            title: 'Cư dân đã xác nhận lịch hẹn sửa chữa',
            body: `Yêu cầu PA-HEN-001: cư dân đã xác nhận mốc hẹn 14:00–15:00 ngày ${displayDate}.`,
            task_id: requestId,
            service_request_id: requestId,
            code: 'PA-HEN-001',
            appointment_id: appointmentId,
          },
        });
        return respond(appointment);
      }
      if (p === '/resident/notifications' && req.method() === 'GET') {
        const unreadCount = residentNotices.filter(item => !item.read_at).length;
        return respond({ items: residentNotices, page: 1, page_size: 50, total: residentNotices.length, unread_count: unreadCount });
      }
      if (p.startsWith('/resident/notifications/') && p.endsWith('/read')) {
        const id = p.split('/')[3];
        const target = residentNotices.find(item => item.id === id);
        if (target) target.read_at = '2026-12-08T03:02:00Z';
        return respond(target || {});
      }
      if (p === '/portal/operations/my-schedule') {
        return respond({
          day: tomorrow,
          starts_at: `${tomorrow}T00:00:00+07:00`,
          ends_at: `${tomorrow}T23:59:59+07:00`,
          items: appointment?.status === 'CONFIRMED' ? [{
            id: appointment.id,
            kind: 'REPAIR_APPOINTMENT',
            title: 'Hẹn sửa chữa · Căn B1-0501 · PA-HEN-001',
            status: 'CONFIRMED',
            starts_at: appointment.starts_at,
            ends_at: appointment.ends_at,
            service_request_id: requestId,
            code: 'PA-HEN-001',
          }] : [],
          unscheduled: [],
        });
      }
      return respond({ items: [] });
    });
  };

  try {
    const staffCtx = await browser.newContext({ viewport: { width: 1366, height: 900 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
    await attachApiMock(staffCtx, 'staff');
    const staffPage = await staffCtx.newPage();
    const staffErrors = [];
    staffPage.on('pageerror', err => staffErrors.push(err.message));

    await staffPage.goto(baseUrl);
    await staffPage.locator('#staff-username').fill('cskh.appt');
    await staffPage.locator('#staff-password').fill('password');
    await staffPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await staffPage.getByRole('button', { name: 'Mở hồ sơ', exact: true }).first().click();

    const staffAppt = staffPage.getByRole('region', { name: 'Lịch hẹn sửa chữa tại căn hộ' });
    await staffAppt.waitFor();
    await staffAppt.getByText('09:00–10:00', { exact: true }).waitFor();
    await staffAppt.getByRole('button', { name: '10:00–11:00', exact: true }).waitFor();
    check('Staff sees existing busy staff slot and suggested open slots in request detail',
      await staffAppt.getByText('Lịch cá nhân bận', { exact: true }).isVisible()
      && await staffAppt.getByRole('button', { name: '10:00–11:00', exact: true }).isVisible());

    assert.deepEqual(availabilityQueries, [{ day: tomorrow, staffId: null }]);
    await Promise.all([
      staffPage.waitForResponse(response => response.url().includes('/appointment-availability?')),
      staffAppt.getByRole('button', { name: 'Kiểm tra lại lịch', exact: true }).click(),
    ]);
    await staffAppt.getByRole('button', { name: '10:00–11:00', exact: true }).waitFor();
    assert.deepEqual(availabilityQueries.slice(1), [{ day: tomorrow, staffId: techId }]);
    await staffAppt.getByRole('button', { name: 'Đề xuất lịch hẹn', exact: true }).click();
    await staffAppt.getByRole('alert').filter({ hasText: 'Nhân viên đã có lịch bận' }).waitFor();
    check('Overlapping slot displays conflict error cleanly without silent failure', true);

    await staffAppt.getByRole('button', { name: '10:00–11:00', exact: true }).click();
    await staffAppt.getByLabel('Ghi chú vào căn hộ (không bắt buộc)').fill('Nhờ cư dân mở cửa trước 5 phút.');
    await staffAppt.getByRole('button', { name: 'Đề xuất lịch hẹn', exact: true }).click();
    await staffAppt.getByText(`10:00–11:00 · ${displayDate}`, { exact: true }).waitFor();
    check('Staff proposes open slot and sees Chờ cư dân xác nhận status',
      await staffAppt.getByText('Chờ cư dân xác nhận', { exact: true }).first().isVisible());

    const residentCtx = await browser.newContext({ viewport: { width: 360, height: 800 }, locale: 'vi-VN', timezoneId: 'Asia/Ho_Chi_Minh' });
    await attachApiMock(residentCtx, 'resident');
    const residentPage = await residentCtx.newPage();
    const residentErrors = [];
    residentPage.on('pageerror', err => residentErrors.push(err.message));

    await residentPage.goto(baseUrl);
    await residentPage.locator('#staff-username').fill('resident.appt');
    await residentPage.locator('#staff-password').fill('password');
    await residentPage.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
    await residentPage.getByRole('tab', { name: /Thông báo/ }).click();
    await residentPage.getByRole('button', { name: 'Xem và xác nhận lịch hẹn', exact: true }).click();

    const resAppt = residentPage.getByRole('region', { name: 'Lịch hẹn sửa chữa tại căn hộ' });
    await resAppt.waitFor();
    check('Resident opens proposal directly from notification and sees identical proposed window at 360px without overflow',
      await resAppt.getByText(`10:00–11:00 · ${displayDate}`, { exact: true }).isVisible()
      && await residentPage.getByRole('button', { name: 'Xác nhận lịch hẹn sửa chữa', exact: true }).isVisible()
      && await residentPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

    await resAppt.getByRole('button', { name: 'Đề nghị đổi giờ', exact: true }).click();
    await resAppt.getByLabel('Giờ bắt đầu mong muốn').fill('14:00');
    await resAppt.getByLabel('Giờ kết thúc mong muốn').fill('15:00');
    await resAppt.getByLabel('Lý do đổi giờ').fill('Buổi sáng tôi đi làm, nhờ chuyển sang 14h chiều.');
    await resAppt.getByRole('button', { name: 'Gửi đề nghị đổi giờ', exact: true }).click();
    await resAppt.getByText(`14:00–15:00 · ${displayDate}`, { exact: true }).waitFor();
    check('Resident reschedule request updates status cleanly on 360px mobile',
      await resAppt.getByText('Đang chờ Ban quản lý đổi giờ', { exact: true }).isVisible()
      && await residentPage.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth));

    await staffPage.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();
    await staffPage.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: /Thông báo/ }).click();
    await staffPage.getByRole('button', { name: 'Xem đề nghị đổi giờ hẹn', exact: true }).click();
    await staffAppt.getByText('Cư dân đề nghị đổi sang khung giờ mới', { exact: true }).waitFor();
    await staffAppt.getByRole('button', { name: 'Dùng khung giờ cư dân đề nghị', exact: true }).click();
    await staffAppt.getByRole('button', { name: 'Cập nhật khung giờ hẹn', exact: true }).click();
    await staffAppt.getByText('Chờ cư dân xác nhận', { exact: true }).first().waitFor();
    assert.equal(await staffAppt.count(), 1);
    assert.equal(await staffAppt.locator('.repair-appointment-preferred').count(), 0);
    await staffAppt.getByText(`14:00–15:00 · ${displayDate}`, { exact: true }).waitFor();
    check('Staff opens reschedule notification, applies preferred slot, and updates appointment', true);

    await residentPage.getByRole('tab', { name: /Thông báo/ }).click();
    await residentPage.getByRole('button', { name: 'Xem lịch hẹn mới', exact: true }).click();
    await resAppt.getByRole('button', { name: 'Xác nhận lịch hẹn', exact: true }).click();
    await resAppt.getByText('Đã xác nhận lịch hẹn', { exact: true }).waitFor();
    check('Resident confirms updated slot and sees confirmed milestone',
      await resAppt.getByText(`14:00–15:00 · ${displayDate}`, { exact: true }).isVisible());

    await staffPage.setViewportSize({ width: 360, height: 800 });
    await staffPage.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();
    await staffPage.getByRole('button', { name: 'Xem lịch hẹn đã xác nhận', exact: true }).click();
    await staffAppt.getByText('Đã xác nhận lịch hẹn', { exact: true }).first().waitFor();
    check('Both staff and resident see the exact same confirmed appointment slot and 360px staff dialog fits cleanly',
      await staffAppt.getByText(`14:00–15:00 · ${displayDate}`, { exact: true }).isVisible()
      && await staffPage.evaluate(() => {
        const dlg = document.querySelector('dialog[open]');
        return Boolean(dlg && dlg.scrollWidth <= dlg.clientWidth + 1);
      }));

    check('Zero runtime browser errors on staff and resident flows', staffErrors.length === 0 && residentErrors.length === 0);
    await residentCtx.close();
    await staffCtx.close();
    console.log(`\nREPAIR APPOINTMENT UX PASSED: ${checks.length}/${checks.length} checks.`);
  } finally {
    await browser.close();
    server.close();
  }
})().catch(error => {
  console.error(error);
  process.exitCode = 1;
});
