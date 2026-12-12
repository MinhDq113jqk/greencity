const assert = require('node:assert/strict');
const path = require('node:path');
const { chromium } = require('playwright');

const base = process.env.SUPPORT_CHAT_BASE_URL;
const password = process.env.SUPPORT_CHAT_TEST_PASSWORD;
const question = 'Tôi cần hướng dẫn xem hóa đơn.';
const answer = 'Bạn mở mục Công nợ và hóa đơn để xem chi tiết.';
const photoCaption = 'Ảnh vị trí rò nước dưới bồn rửa.';
const samplePngBuffer = Buffer.from(
  'iVBORw0KGgoAAAANSUhEUgAAABgAAAAYCAIAAABvFaqvAAAALElEQVR4nGPkL8tjoAZgooopDKMGEQNGA5swGA0jwmA0jAiD0TAiDAZfGAEAKEQBI+45dKMAAAAASUVORK5CYII=',
  'base64',
);

async function signIn(page, username) {
  await page.goto(base, { waitUntil: 'networkidle' });
  const field = page.locator('#staff-username');
  await field.fill(username);
  await page.locator('#staff-password').fill(password);
  await page.getByRole('button', { name: 'Đăng nhập', exact: true }).click();
}

async function capture(page, filename) {
  const directory = process.env.SUPPORT_CHAT_SCREEN_DIR;
  if (directory) await page.screenshot({ path: path.join(directory, filename) });
}

async function verifyLaunchers(resident) {
  const support = resident.getByRole('button', { name: /Nhắn tin với Chăm sóc khách hàng/ });
  const chatbot = resident.getByRole('button', { name: 'Trò chuyện nhanh GreenAssistant' });
  await support.waitFor();
  await chatbot.waitFor();
  const image = support.locator('img');
  await image.evaluate(element => element.decode());
  assert.equal(new URL(await image.evaluate(element => element.src)).pathname, '/messenger.png');
  assert.notEqual(await chatbot.locator('img').getAttribute('src'), await image.getAttribute('src'));
  const upper = await support.boundingBox();
  const lower = await chatbot.boundingBox();
  assert.ok(upper.y + upper.height <= lower.y, 'Staff messaging must sit above GreenAssistant');
  return { support, chatbot };
}

function observeVoiceMedia(requireRelay) {
  if (!navigator.mediaDevices || !window.RTCPeerConnection) return;
  const probe = { peers: [], tracks: [], denyNext: false, delayNextMs: 0, pendingMedia: 0, lastConstraints: null };
  window.supportVoiceProbe = probe;
  const NativePeer = window.RTCPeerConnection;
  window.RTCPeerConnection = class extends NativePeer {
    constructor(configuration) {
      probe.serverCount = configuration?.iceServers?.length ?? 0;
      probe.turnConfigured = configuration?.iceServers?.some(server =>
        [server.urls].flat().some(url => /^turns?:/.test(url)) && server.username && server.credential,
      ) === true;
      super(requireRelay ? { ...configuration, iceTransportPolicy: 'relay' } : configuration);
      probe.peers.push(this);
      this.addEventListener('icecandidateerror', event => { probe.iceError = event.errorCode; });
      this.addEventListener('icecandidate', event => {
        if (event.candidate?.type === 'relay') probe.relayGathered = true;
      });
    }
  };
  const captureMedia = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
  navigator.mediaDevices.getUserMedia = async constraints => {
    probe.lastConstraints = constraints;
    probe.pendingMedia += 1;
    try {
      if (probe.delayNextMs > 0) {
        const waitMs = probe.delayNextMs;
        probe.delayNextMs = 0;
        await new Promise(resolve => setTimeout(resolve, waitMs));
      }
      if (probe.denyNext) {
        probe.denyNext = false;
        throw new DOMException('Microphone denied by test', 'NotAllowedError');
      }
      const stream = await captureMedia(constraints);
      probe.tracks.push(...stream.getTracks());
      return stream;
    } finally {
      probe.pendingMedia -= 1;
    }
  };
}

async function waitForAudio(page) {
  const requireRelay = process.env.SUPPORT_CHAT_REQUIRE_RELAY === '1';
  const deadline = Date.now() + 18000;
  const receivedAudio = async relayOnly => {
    const peer = window.supportVoiceProbe.peers.at(-1);
    if (peer?.connectionState !== 'connected') return false;
    const report = await peer.getStats();
    const stats = [...report.values()];
    const received = stats.some(
      entry => entry.type === 'inbound-rtp' && entry.kind === 'audio' && entry.bytesReceived > 0,
    );
    if (!received || !relayOnly) return received;
    const transport = stats.find(entry => entry.type === 'transport' && entry.selectedCandidatePairId);
    const pair = report.get(transport?.selectedCandidatePairId);
    return pair?.state === 'succeeded'
      && pair.bytesSent > 0 && pair.bytesReceived > 0
      && report.get(pair.localCandidateId)?.candidateType === 'relay';
  };
  while (Date.now() < deadline) {
    if (await page.evaluate(receivedAudio, requireRelay)) return;
    await new Promise(resolve => setTimeout(resolve, 250));
  }
  assert.fail(requireRelay ? 'No incoming audio over a selected TURN relay' : 'No incoming audio');
}

async function checkVoiceAndCrossTabPersistence(resident, staff, dialog, support) {
  const residentVoice = dialog.locator('.support-voice-call');
  const staffVoice = staff.locator('.support-voice-call');
  const residentCall = residentVoice.getByRole('button', { name: 'Gọi thoại', exact: true });
  const staffCall = staffVoice.getByRole('button', { name: 'Gọi thoại', exact: true });
  assert.equal(await resident.evaluate(() => window.supportVoiceProbe.tracks.length), 0);
  assert.equal(await staff.evaluate(() => window.supportVoiceProbe.tracks.length), 0);
  await residentCall.click();
  if (process.env.SUPPORT_CHAT_REQUIRE_RELAY === '1') {
    await resident.waitForFunction(() => {
      const probe = window.supportVoiceProbe;
      return probe.relayGathered || probe.peers.at(-1)?.connectionState === 'closed';
    }, null, { timeout: 12000 }).catch(() => {});
    const status = await resident.evaluate(() => {
      const probe = window.supportVoiceProbe;
      return { servers: probe.serverCount, configured: probe.turnConfigured, peers: probe.peers.length,
        error: probe.iceError, relay: Boolean(probe.relayGathered), tracks: probe.tracks.length };
    });
    assert.ok(status.relay, 'TURN_GATHER ' + JSON.stringify(status));
  }
  await staffVoice.getByRole('button', { name: 'Từ chối cuộc gọi', exact: true }).click();
  await residentVoice.getByText('Lời mời gọi đã được từ chối.', { exact: true }).waitFor();
  await dialog.getByRole('log').getByText('Lời mời gọi thoại đã bị từ chối.', { exact: true }).waitFor();
  assert.equal(await staff.evaluate(() => window.supportVoiceProbe.tracks.length), 0);
  await resident.waitForFunction(() => window.supportVoiceProbe.tracks.every(track => track.readyState === 'ended'));

  await staffCall.click();
  const cancelStaffInvite = staffVoice.getByRole('button', { name: 'Hủy cuộc gọi', exact: true });
  await cancelStaffInvite.waitFor();
  const delayedAnswer = residentVoice.getByRole('button', { name: 'Nhận cuộc gọi', exact: true });
  await delayedAnswer.waitFor();
  await resident.evaluate(() => { window.supportVoiceProbe.delayNextMs = 2600; });
  await delayedAnswer.click();
  await residentVoice.getByText('Đang chuẩn bị micro…', { exact: true }).waitFor();
  await cancelStaffInvite.click();
  await residentVoice.getByText('Đang chuẩn bị micro…', { exact: true }).waitFor({ state: 'hidden' });
  await residentCall.waitFor();
  await staffCall.waitFor();
  await Promise.all([resident, staff].map(page => page.waitForFunction(
    () => window.supportVoiceProbe.pendingMedia === 0
      && window.supportVoiceProbe.tracks.every(track => track.readyState === 'ended'),
  )));

  await dialog.getByRole('button', { name: 'Thu gọn cửa sổ nhắn tin' }).click();
  await staffCall.click();
  await resident.getByRole('button', { name: /Nhắn tin với Chăm sóc khách hàng.*Có cuộc gọi đến/ }).waitFor();
  await support.click();
  const answerCall = residentVoice.getByRole('button', { name: 'Nhận cuộc gọi', exact: true });
  await resident.evaluate(() => { window.supportVoiceProbe.denyNext = true; });
  await answerCall.click();
  await residentVoice.getByRole('alert').getByText('Hãy cho phép truy cập micro trong trình duyệt và thử lại.').waitFor();
  await answerCall.click();
  await Promise.all([
    staffVoice.getByText('Đang gọi thoại', { exact: true }).waitFor(),
    residentVoice.getByText('Đang gọi thoại', { exact: true }).waitFor(),
    waitForAudio(resident),
    waitForAudio(staff),
  ]);
  assert.equal(
    await resident.evaluate(() => {
      const audioConstraint = window.supportVoiceProbe.lastConstraints?.audio;
      const track = window.supportVoiceProbe.tracks.at(-1);
      const rootAudio = document.querySelector('.resident-chat > audio');
      return Boolean(
        audioConstraint?.autoGainControl
        && audioConstraint?.noiseSuppression
        && audioConstraint?.echoCancellation
        && track?.contentHint === 'speech'
        && rootAudio
        && !rootAudio.closest('[hidden]')
      );
    }),
    true,
  );
  await dialog.getByRole('button', { name: 'Thu gọn cửa sổ nhắn tin' }).click();
  await resident.getByRole('button', { name: /Nhắn tin với Chăm sóc khách hàng.*Cuộc gọi đang diễn ra/ }).waitFor();
  assert.equal(
    await resident.evaluate(() => !document.querySelector('.resident-chat > audio')?.closest('[hidden]')
      && window.supportVoiceProbe.peers.some(peer => peer.connectionState === 'connected')),
    true,
  );
  await support.click();
  await residentVoice.getByRole('button', { name: 'Âm lượng 100%', exact: true }).click();
  await residentVoice.getByRole('button', { name: 'Âm lượng 150%', exact: true }).click();
  await residentVoice.getByRole('button', { name: 'Âm lượng 200%', exact: true }).click();
  await residentVoice.getByRole('button', { name: 'Âm lượng 100%', exact: true }).waitFor();

  await staff.getByRole('button', { name: 'Xem hồ sơ căn hộ', exact: true }).click();
  const globalBar = staff.getByRole('region', { name: 'Cuộc gọi hỗ trợ đang diễn ra' });
  await globalBar.waitFor();
  assert.equal(
    await staff.evaluate(() => window.supportVoiceProbe.peers.some(peer => peer.connectionState === 'connected')
      && window.supportVoiceProbe.tracks.some(track => track.readyState === 'live')),
    true,
    'Active WebRTC call must stay connected when staff navigates to Unit 360',
  );
  await globalBar.getByRole('button', { name: 'Quay lại hội thoại', exact: true }).click();
  await staffVoice.getByText('Đang gọi thoại', { exact: true }).waitFor();

  await capture(resident, 'support-voice-resident.png');
  await capture(staff, 'support-voice-staff.png');
  await resident.setViewportSize({ width: 360, height: 800 });
  const endCall = residentVoice.getByRole('button', { name: 'Kết thúc cuộc gọi', exact: true });
  const endBounds = await endCall.boundingBox();
  assert.ok(endBounds.x >= 0 && endBounds.x + endBounds.width <= 360
    && endBounds.y >= 0 && endBounds.y + endBounds.height <= 800);
  await resident.waitForFunction(() => Number(
    document.querySelector('.support-voice-call time')?.dateTime.match(/PT(\d+)S/)?.[1],
  ) >= 1);
  await capture(resident, 'support-voice-resident-mobile.png');
  await residentVoice.getByRole('button', { name: 'Tắt micro', exact: true }).click();
  assert.equal(await resident.evaluate(() => window.supportVoiceProbe.tracks.at(-1).enabled), false);
  await residentVoice.getByRole('button', { name: 'Bật micro', exact: true }).click();
  assert.equal(await resident.evaluate(() => window.supportVoiceProbe.tracks.at(-1).enabled), true);
  await endCall.click();
  await staffVoice.getByText('Cuộc gọi đã kết thúc.', { exact: true }).waitFor();
  await staff.getByRole('log').getByText(/Cuộc gọi thoại đã kết thúc/).waitFor();
  await Promise.all([resident, staff].map(page => page.waitForFunction(
    () => window.supportVoiceProbe.tracks.every(track => track.readyState === 'ended'),
  )));
  const followup = 'Tôi đã mở được thông tin hóa đơn.';
  await dialog.getByRole('textbox', { name: 'Nội dung tin nhắn' }).fill(followup);
  await dialog.getByRole('button', { name: 'Gửi', exact: true }).click();
  await staff.getByRole('log').getByText(followup, { exact: true }).waitFor();
  await resident.setViewportSize({ width: 1280, height: 900 });
}

async function run() {
  assert.ok(base && password && process.env.SUPPORT_CHAT_RESIDENT && process.env.SUPPORT_CHAT_STAFF);
  const channel = process.env.SUPPORT_CHAT_BROWSER_CHANNEL;
  const requireRelay = process.env.SUPPORT_CHAT_REQUIRE_RELAY === '1';
  const browser = await chromium.launch({
    headless: true, ...(channel ? { channel } : {}),
    args: [
      '--use-fake-device-for-media-stream',
      '--use-fake-ui-for-media-stream',
      ...(process.env.SUPPORT_CHAT_LOOPBACK_RELAY === '1' && requireRelay
        ? ['--allow-loopback-in-peer-connection'] : []),
    ],
  });
  try {
    const residentContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    const staffContext = await browser.newContext({ viewport: { width: 1280, height: 900 } });
    await residentContext.addInitScript(observeVoiceMedia, requireRelay);
    await staffContext.addInitScript(observeVoiceMedia, requireRelay);
    const resident = await residentContext.newPage();
    const staff = await staffContext.newPage();
    if (process.env.SUPPORT_CHAT_ANDROID_EMULATOR) {
      const { verifyAndroidVoice } = require('./android-voice.cjs');
      await verifyAndroidVoice({ base, staff, signIn, waitForAudio });
      return;
    }
    await signIn(resident, process.env.SUPPORT_CHAT_RESIDENT);
    const { support, chatbot } = await verifyLaunchers(resident);
    await support.click();
    const dialog = resident.getByRole('dialog', { name: 'Chăm sóc khách hàng', exact: true });
    await dialog.getByText(/Hiện chưa có nhân viên Chăm sóc khách hàng đang trong ca trực/).waitFor();
    const composer = dialog.getByRole('textbox', { name: 'Nội dung tin nhắn' });
    await composer.fill(question);
    await chatbot.click();
    await resident.getByRole('dialog', { name: 'GreenAssistant', exact: true }).waitFor();
    await dialog.waitFor({ state: 'hidden' });
    await resident.getByRole('button', { name: 'Thu gọn GreenAssistant' }).click();
    await support.click();
    assert.equal(await composer.inputValue(), question);

    await resident.route('**/support-chat/resident/messages', async route => {
      const response = await route.fetch();
      assert.equal(response.status(), 200);
      await route.abort('failed');
    }, { times: 1 });
    await dialog.getByRole('button', { name: 'Gửi', exact: true }).click();
    await dialog.getByRole('alert').waitFor();
    assert.equal(await composer.inputValue(), question);
    await dialog.getByRole('button', { name: 'Gửi', exact: true }).click();
    await dialog.locator('header').getByText('Đang chờ nhân viên tiếp nhận').waitFor();
    await dialog.getByRole('log').getByText(question, { exact: true }).waitFor();
    assert.equal(await dialog.getByRole('log').getByText(question, { exact: true }).count(), 1);
    await dialog.getByRole('button', { name: 'Thu gọn cửa sổ nhắn tin' }).click();

    await signIn(staff, process.env.SUPPORT_CHAT_STAFF);
    await staff.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Hỗ trợ trực tiếp' }).click();
    await staff.getByText('1 cuộc đang chờ trong phạm vi của bạn', { exact: true }).waitFor();
    const claim = staff.getByRole('button', { name: 'Nhận cuộc tiếp theo' });
    assert.equal(await claim.isDisabled(), true);
    await staff.getByRole('button', { name: 'Bắt đầu trực', exact: true }).click();
    await claim.click();
    await staff.getByRole('log').getByText(question, { exact: true }).waitFor();

    await staff.getByRole('button', { name: 'Tạo yêu cầu dịch vụ', exact: true }).click();
    const createDialog = staff.getByRole('dialog', { name: 'Tạo yêu cầu dịch vụ' });
    await createDialog.waitFor();
    assert.match(await createDialog.locator('#service-request-title').inputValue(), /Hỗ trợ căn hộ/);
    await createDialog.getByRole('button', { name: 'Hủy', exact: true }).click();
    await createDialog.waitFor({ state: 'hidden' });

    await staff.getByRole('textbox', { name: 'Nội dung tin nhắn' }).fill(answer);
    await staff.getByRole('button', { name: 'Gửi', exact: true }).click();

    await resident.locator('.resident-unread-badge').waitFor();
    await support.click();
    await dialog.getByRole('log').getByText(answer, { exact: true }).waitFor();
    await dialog.locator('header').getByText('Nhân viên đã tiếp nhận', { exact: true }).waitFor();
    await dialog.getByText(/Nhân viên phụ trách:/).waitFor();

    const stop = staff.getByRole('button', { name: 'Kết thúc ca trực' });
    const stopBounds = await stop.boundingBox();
    assert.ok(stopBounds.y >= 0 && stopBounds.y + stopBounds.height <= 900, 'Shift controls must remain visible while replying');
    const panelHeader = await staff.locator('.support-staff-header').boundingBox();
    const staffQuestion = await staff.getByRole('log').getByText(question, { exact: true }).boundingBox();
    assert.ok(staffQuestion.y >= panelHeader.y + panelHeader.height, 'Shift controls must not obscure the conversation');

    assert.equal(await dialog.locator('input[type="file"][capture="environment"]').count(), 1);
    await dialog.locator('input[type="file"]:not([capture])').setInputFiles({
      name: 'leak-photo.png',
      mimeType: 'image/png',
      buffer: samplePngBuffer,
    });
    await dialog.getByRole('group', { name: 'Ảnh đính kèm chuẩn bị gửi' }).waitFor();
    await composer.fill(photoCaption);
    await dialog.getByRole('button', { name: 'Gửi', exact: true }).click();
    await dialog.getByRole('log').getByText(photoCaption, { exact: true }).waitFor();
    const residentThumb = dialog.locator('.support-chat-image-thumb');
    await residentThumb.waitFor();
    await resident.waitForFunction(() => {
      const img = document.querySelector('.resident-support-panel .support-chat-image-thumb');
      return Boolean(img && img.complete && img.naturalWidth === 24);
    });

    await staff.getByRole('log').getByText(photoCaption, { exact: true }).waitFor();
    await staff.waitForFunction(() => {
      const img = document.querySelector('.support-staff .support-chat-image-thumb');
      return Boolean(img && img.complete && img.naturalWidth === 24);
    });
    const staffThumbBox = await staff.locator('.support-staff .support-chat-image-thumb').boundingBox();
    assert.ok(staffThumbBox.y >= panelHeader.y + panelHeader.height);
    await staff.getByRole('button', { name: 'Phóng to ảnh leak-photo.png', exact: true }).click();
    const zoomDialog = staff.getByRole('dialog', { name: 'leak-photo.png', exact: true });
    await zoomDialog.waitFor();
    await zoomDialog.getByRole('button', { name: 'Đóng xem ảnh' }).click();
    await zoomDialog.waitFor({ state: 'hidden' });

    await staff.getByRole('button', { name: 'Tạo yêu cầu dịch vụ', exact: true }).click();
    const createWithPhotoDialog = staff.getByRole('dialog', { name: 'Tạo yêu cầu dịch vụ' });
    await createWithPhotoDialog.waitFor();
    assert.match(await createWithPhotoDialog.locator('#service-request-description').inputValue(), /\[Hình ảnh: leak-photo\.png\] Ảnh vị trí rò nước dưới bồn rửa\./);
    const photoTransferCheckbox = createWithPhotoDialog.getByRole('checkbox', { name: /leak-photo\.png/ });
    await photoTransferCheckbox.waitFor();
    assert.equal(await photoTransferCheckbox.isChecked(), true);
    const categorySelect = createWithPhotoDialog.locator('#service-request-category');
    await categorySelect.selectOption({ index: 1 });
    await createWithPhotoDialog.getByRole('button', { name: 'Tạo yêu cầu', exact: true }).click();
    await createWithPhotoDialog.waitFor({ state: 'hidden' });

    const staffLinkedCard = staff.getByRole('region', { name: 'Yêu cầu dịch vụ liên kết' });
    await staffLinkedCard.waitFor();
    const residentLinkedCard = dialog.getByRole('region', { name: 'Yêu cầu dịch vụ liên kết' });
    await residentLinkedCard.waitFor();
    await staffLinkedCard.getByRole('button', { name: 'Mở yêu cầu', exact: true }).click();
    const workOrderDialog = staff.getByRole('dialog', { name: /^SR-/ });
    await workOrderDialog.getByRole('region', { name: 'Ảnh hiện trạng đính kèm' }).waitFor();
    await workOrderDialog.getByText('leak-photo.png', { exact: true }).waitFor();
    await workOrderDialog.getByRole('button', { name: 'Đóng chi tiết', exact: true }).click();
    await workOrderDialog.waitFor({ state: 'hidden' });

    await checkVoiceAndCrossTabPersistence(resident, staff, dialog, support);
    await capture(staff, 'support-chat-staff.png');
    await capture(resident, 'support-chat-resident-desktop.png');

    await dialog.getByRole('button', { name: 'Thu gọn cửa sổ nhắn tin' }).click();
    await resident.waitForFunction(() => document.activeElement?.matches('.resident-chat-launcher'));
    await resident.setViewportSize({ width: 360, height: 800 });
    await verifyLaunchers(resident);
    assert.equal(await resident.evaluate(() => document.documentElement.scrollWidth <= window.innerWidth), true);
    await capture(resident, 'support-chat-resident-launchers-mobile.png');
    await support.click();
    await composer.waitFor();
    const mobilePanel = await dialog.boundingBox();
    assert.ok(mobilePanel.x >= 0 && mobilePanel.x + mobilePanel.width <= 360);
    assert.ok(mobilePanel.y >= 0 && mobilePanel.y + mobilePanel.height <= 800);
    assert.equal(await dialog.getByRole('combobox').count(), 0);
    await capture(resident, 'support-chat-resident-mobile.png');
    await stop.click();
    await dialog.locator('header').getByText('Đang chờ nhân viên tiếp nhận', { exact: true }).waitFor();
    await dialog.getByRole('log').getByText(answer, { exact: true }).waitFor();

    await dialog.getByRole('button', { name: 'Kết thúc trò chuyện', exact: true }).click();
    await dialog.getByRole('button', { name: 'Giữ lại', exact: true }).click();
    assert.equal(await composer.isVisible(), true);
    await dialog.getByRole('button', { name: 'Kết thúc trò chuyện', exact: true }).click();
    await dialog.getByRole('button', { name: 'Xác nhận kết thúc', exact: true }).click();
    await dialog.locator('header').getByText('Cuộc trò chuyện đã kết thúc', { exact: true }).waitFor();
    await composer.waitFor({ state: 'hidden' });
    await dialog.getByRole('combobox').waitFor();
    await dialog.getByRole('log').getByText(answer, { exact: true }).waitFor();

    const csatForm = dialog.getByRole('form', { name: 'Đánh giá mức độ hài lòng' });
    await csatForm.waitFor();
    await csatForm.getByRole('button', { name: 'Đánh giá 5 sao', exact: true }).click();
    await csatForm.getByRole('textbox', { name: 'Góp ý thêm cho Chăm sóc khách hàng' }).fill('Hỗ trợ rất nhanh và tận tâm.');
    await csatForm.getByRole('button', { name: 'Gửi đánh giá', exact: true }).click();
    await dialog.getByRole('region', { name: 'Đánh giá mức độ hài lòng' }).getByText('5/5', { exact: true }).waitFor();
    await dialog.getByText('Hỗ trợ rất nhanh và tận tâm.', { exact: true }).waitFor();
    if (requireRelay) process.stdout.write('VOICE_RELAY=PASS endpoints=2 inbound_audio=2\n');
    process.stdout.write('Chat, closed-loop service request, CSAT, and WebRTC voice passed in two real browser sessions.\n');
  } finally {
    await browser.close();
  }
}

run().catch(error => {
  const output = String(error.stack || error);
  process.stderr.write(password ? output.split(password).join('[REDACTED]') : output);
  process.exitCode = 1;
});
