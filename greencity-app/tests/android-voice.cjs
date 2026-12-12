const assert = require('node:assert/strict');
const { spawnSync } = require('node:child_process');
const { setTimeout: delay } = require('node:timers/promises');

const serial = process.env.SUPPORT_CHAT_ANDROID_EMULATOR;
const appId = 'vn.greencity.resident.dev';

function adb(args, input) {
  const result = spawnSync('adb', ['-s', serial, ...args], {
    input, encoding: 'utf8', timeout: 15000, windowsHide: true,
  });
  if (result.status !== 0) throw new Error('Android command failed: ' + args[0]);
  return result.stdout;
}

function inputField(value) {
  assert.ok(/^[a-zA-Z0-9_-]+$/.test(value));
  adb(['shell', '-T'], 'input text ' + value + '\n');
}

async function findAndroidNode(label, fieldIndex) {
  const deadline = Date.now() + 25000;
  while (Date.now() < deadline) {
    const xml = adb(['exec-out', 'uiautomator', 'dump', '/dev/tty']);
    const nodes = [...xml.matchAll(/<node\s+([^>]+)>/g)]
      .map(match => Object.fromEntries([...match[1].matchAll(/([\w-]+)="([^"]*)"/g)]
        .map(attr => [attr[1], attr[2]])))
      .filter(node => node.package === appId && node.enabled === 'true');
    const target = fieldIndex === undefined
      ? nodes.find(node => [node['content-desc'], node.text, node.tooltip].some(text =>
        text?.split(/&#10;|\n/).some(line => line === label || line.startsWith(label + ' ·'))))
      : nodes.filter(node => node.class === 'android.widget.EditText')[fieldIndex];
    if (target) return target.bounds.match(/\d+/g).map(Number);
    await delay(400);
  }
  throw new Error('Android control unavailable: ' + label);
}

async function tap(label, fieldIndex) {
  const [left, top, right, bottom] = await findAndroidNode(label, fieldIndex);
  adb(['shell', 'input', 'tap', String(Math.floor((left + right) / 2)), String(Math.floor((top + bottom) / 2))]);
  await delay(600);
}

async function verifyAndroidVoice({ base, staff, signIn, waitForAudio }) {
  assert.match(serial, /^emulator-\d+$/);
  assert.equal(adb(['shell', 'getprop', 'ro.kernel.qemu']).trim(), '1');
  const url = new URL(base);
  assert.equal(url.hostname, '127.0.0.1');
  assert.match(url.port, /^\d+$/);
  adb(['reverse', '--no-rebind', 'tcp:8000', 'tcp:' + url.port]);
  try {
    await signIn(staff, process.env.SUPPORT_CHAT_STAFF);
    await staff.getByRole('navigation', { name: 'Điều hướng chính' }).getByRole('button', { name: 'Hỗ trợ trực tiếp' }).click();
    await staff.getByRole('button', { name: 'Bắt đầu trực', exact: true }).click();
    await staff.getByRole('button', { name: 'Nhận cuộc tiếp theo' }).click();
    await staff.getByRole('log').getByText('Kiểm tra kết nối Android', { exact: true }).waitFor();
    adb(['shell', 'am', 'start', '-W', '-n', appId + '/vn.greencity.resident.MainActivity']);
    await tap('Tên đăng nhập', 0);
    inputField(process.env.SUPPORT_CHAT_RESIDENT);
    await tap('Mật khẩu', 1);
    inputField(process.env.SUPPORT_CHAT_TEST_PASSWORD);
    adb(['shell', 'input', 'keyevent', 'KEYCODE_ENTER']);
    await tap('Hỗ trợ');
    await tap('Nhắn với nhân viên');
    await tap('Gọi thoại với nhân viên');
    const voice = staff.locator('.support-voice-call');
    await voice.getByRole('button', { name: 'Nhận cuộc gọi', exact: true }).click();
    await waitForAudio(staff);
    await findAndroidNode('Đang trong cuộc gọi thoại');
    await tap('Tắt micro');
    await tap('Bật micro');
    const duration = Number(process.env.SUPPORT_CHAT_ANDROID_SECONDS);
    const readStats = async () => {
      const peer = window.supportVoiceProbe.peers.at(-1);
      const report = [...(await peer.getStats()).values()];
      const inbound = report.find(row => row.kind === 'audio' && row.type === 'inbound-rtp');
      const remote = report.find(row => row.kind === 'audio' && row.type === 'remote-inbound-rtp');
      return [inbound?.packetsReceived ?? 0, remote?.roundTripTimeMeasurements ?? 0];
    };
    const initial = await staff.evaluate(readStats);
    await staff.waitForFunction(seconds => Number(
      document.querySelector('.support-voice-call time')?.dateTime.match(/PT(\d+)S/)?.[1],
    ) >= seconds, duration, { timeout: (duration + 20) * 1000, polling: 1000 });
    await waitForAudio(staff);
    const final = await staff.evaluate(readStats);
    assert.ok(final[0] > initial[0] && final[1] > initial[1], 'Audio and remote reports must advance');
    await findAndroidNode('Đang trong cuộc gọi thoại');
    await tap('Kết thúc');
    await voice.getByText('Cuộc gọi đã kết thúc.', { exact: true }).waitFor();
    await staff.waitForFunction(() => window.supportVoiceProbe.tracks.every(track => track.readyState === 'ended'));
    process.stdout.write('ANDROID_VOICE=PASS\n');
  } finally {
    adb(['reverse', '--remove', 'tcp:8000']);
  }
}

module.exports = { verifyAndroidVoice };
