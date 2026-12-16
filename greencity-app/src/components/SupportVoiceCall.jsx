import React, { useCallback, useEffect, useRef, useState } from 'react';
import { BellOff, Mic, MicOff, Phone, PhoneCall, PhoneIncoming, PhoneOff, Volume2 } from 'lucide-react';
import { errorMessage, message as copyText, phrase } from '../preferences/messages.js';
import { useRealtimeChannel } from '../services/useRealtimeChannel.js';

const callResults = {
  declined: 'Lời mời gọi đã được từ chối.',
  missed: 'Hết thời gian chờ nhận cuộc gọi.',
  ended: 'Cuộc gọi đã kết thúc.',
  interrupted: 'Cuộc gọi bị gián đoạn. Bạn có thể tiếp tục nhắn tin.',
};

const POLL_REQUEST_TIMEOUT_MS = 7000;
const SIGNAL_REQUEST_TIMEOUT_MS = 10000;
const SETUP_TIMEOUT_MS = 22000;
const RING_TIMEOUT_MS = 50000;
const DISCONNECT_RECOVERY_MS = 15000;
const HEARTBEAT_INTERVAL_MS = 5500;
const CONNECTED_SILENCE_LIMIT_MS = 38000;

export const SPEAKER_BOOST_STEPS = [1, 1.5, 2];
export const INCOMING_RINGTONE_URL = '/sounds/incoming-call-ringtone.mp3';

export const VOICE_CAPTURE_CONSTRAINTS = {
  audio: {
    echoCancellation: { ideal: true },
    noiseSuppression: { ideal: true },
    autoGainControl: { ideal: true },
    channelCount: { ideal: 1 },
    sampleRate: { ideal: 48000 },
    sampleSize: { ideal: 16 },
  },
  video: false,
};

export function enhanceOpusFmtp(sdp) {
  if (typeof sdp !== 'string' || !sdp) return sdp;
  const lineBreak = sdp.includes('\r\n') ? '\r\n' : '\n';
  const lines = sdp.split(/\r?\n/);
  const rtpmapLine = lines.find(line => /^a=rtpmap:(\d+)\s+opus\/48000/i.test(line));
  if (!rtpmapLine) return sdp;
  const payloadType = rtpmapLine.match(/^a=rtpmap:(\d+)\s+/i)?.[1];
  if (!payloadType) return sdp;
  const desired = [
    ['useinbandfec', '1'],
    ['usedtx', '0'],
    ['stereo', '0'],
    ['sprop-stereo', '0'],
    ['maxaveragebitrate', '48000'],
  ];
  const fmtpPrefix = `a=fmtp:${payloadType} `;
  let updated = false;
  const nextLines = lines.map(line => {
    if (!line.startsWith(fmtpPrefix)) return line;
    updated = true;
    const rawParams = line.slice(fmtpPrefix.length).trim();
    const entries = rawParams ? rawParams.split(';').map(part => part.trim()).filter(Boolean) : [];
    const paramsMap = new Map();
    for (const entry of entries) {
      const eqIndex = entry.indexOf('=');
      if (eqIndex > 0) {
        paramsMap.set(entry.slice(0, eqIndex).trim().toLowerCase(), entry.slice(eqIndex + 1).trim());
      } else {
        paramsMap.set(entry.toLowerCase(), '');
      }
    }
    for (const [key, val] of desired) {
      paramsMap.set(key, val);
    }
    const serialized = Array.from(paramsMap.entries())
      .map(([key, val]) => (val === '' ? key : `${key}=${val}`))
      .join(';');
    return `${fmtpPrefix}${serialized}`;
  });
  if (!updated) {
    const rtpmapIndex = nextLines.findIndex(line => line === rtpmapLine);
    if (rtpmapIndex >= 0) {
      const serialized = desired.map(([key, val]) => `${key}=${val}`).join(';');
      nextLines.splice(rtpmapIndex + 1, 0, `${fmtpPrefix}${serialized}`);
    }
  }
  return nextLines.join(lineBreak);
}

export function makeSupportUuid() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = new Uint8Array(16);
  if (globalThis.crypto?.getRandomValues) {
    globalThis.crypto.getRandomValues(bytes);
  } else {
    for (let index = 0; index < 16; index += 1) {
      bytes[index] = Math.floor(Math.random() * 256);
    }
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, value => value.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function withTimeoutSignal(parentSignal, timeoutMs) {
  const controller = new AbortController();
  let timedOut = false;
  const onParentAbort = () => controller.abort();
  if (parentSignal) {
    if (parentSignal.aborted) {
      controller.abort();
    } else {
      parentSignal.addEventListener('abort', onParentAbort, { once: true });
    }
  }
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  return {
    signal: controller.signal,
    didTimeout: () => timedOut,
    cleanup: () => {
      clearTimeout(timer);
      parentSignal?.removeEventListener('abort', onParentAbort);
    },
  };
}

async function callWithTimeout(parentSignal, timeoutMs, operation) {
  const scoped = withTimeoutSignal(parentSignal, timeoutMs);
  try {
    return await operation(scoped.signal);
  } catch (failure) {
    if (scoped.didTimeout() && !parentSignal?.aborted) {
      const timeoutError = new Error('Yêu cầu tín hiệu cuộc gọi quá thời gian chờ.');
      timeoutError.code = 'ERR-NETWORK';
      throw timeoutError;
    }
    throw failure;
  } finally {
    scoped.cleanup();
  }
}

function playSoftChime(audioContext) {
  const now = audioContext.currentTime;
  const notes = [
    [587.33, 0, 0.18],
    [880, 0.2, 0.24],
  ];
  for (const [frequency, offset, duration] of notes) {
    const oscillator = audioContext.createOscillator();
    const gain = audioContext.createGain();
    oscillator.type = 'sine';
    oscillator.frequency.setValueAtTime(frequency, now + offset);
    gain.gain.setValueAtTime(0.0001, now + offset);
    gain.gain.exponentialRampToValueAtTime(0.055, now + offset + 0.03);
    gain.gain.exponentialRampToValueAtTime(0.0001, now + offset + duration);
    oscillator.connect(gain);
    gain.connect(audioContext.destination);
    oscillator.addEventListener('ended', () => {
      oscillator.disconnect();
      gain.disconnect();
    }, { once: true });
    oscillator.start(now + offset);
    oscillator.stop(now + offset + duration + 0.02);
  }
}

export function useIncomingRingtone(ringKey) {
  const [mutedKey, setMutedKey] = useState('');
  const audioRef = useRef(null);
  const unlockCleanupRef = useRef(null);
  const contextRef = useRef(null);
  const timerRef = useRef(null);
  const muted = Boolean(ringKey && mutedKey === ringKey);

  const clearUnlockListeners = useCallback(() => {
    const cleanup = unlockCleanupRef.current;
    unlockCleanupRef.current = null;
    if (cleanup) cleanup();
  }, []);

  const stopChimeFallback = useCallback(() => {
    if (timerRef.current) {
      clearInterval(timerRef.current);
      timerRef.current = null;
    }
    const current = contextRef.current;
    contextRef.current = null;
    if (current && current.state !== 'closed') {
      void current.close().catch(() => {});
    }
  }, []);

  const stopRing = useCallback(() => {
    clearUnlockListeners();
    const audio = audioRef.current;
    audioRef.current = null;
    if (audio) {
      try {
        audio.pause();
        audio.currentTime = 0;
      } catch {
        void 0;
      }
    }
    stopChimeFallback();
  }, [clearUnlockListeners, stopChimeFallback]);

  useEffect(() => {
    if (!ringKey || muted) {
      stopRing();
      return undefined;
    }
    let cancelled = false;
    const startChimeFallback = () => {
      if (cancelled || timerRef.current) return;
      const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
      if (!AudioCtx) return;
      const ringOnce = () => {
        try {
          if (!contextRef.current || contextRef.current.state === 'closed') {
            contextRef.current = new AudioCtx();
          }
          const context = contextRef.current;
          if (context.state === 'suspended') {
            void context.resume().catch(() => {});
          }
          if (context.state === 'running') {
            playSoftChime(context);
          }
        } catch {
          return;
        }
      };
      ringOnce();
      timerRef.current = setInterval(ringOnce, 3200);
    };

    const AudioCtor = globalThis.Audio;
    if (typeof AudioCtor !== 'function') {
      startChimeFallback();
      return () => {
        cancelled = true;
        stopRing();
      };
    }

    const attachUnlockRetry = targetAudio => {
      clearUnlockListeners();
      if (typeof globalThis.addEventListener !== 'function') return;
      const retryPlay = () => {
        if (cancelled || audioRef.current !== targetAudio) return;
        clearUnlockListeners();
        try {
          const resumed = targetAudio.play();
          if (resumed && typeof resumed.catch === 'function') {
            void resumed.catch(err => {
              if (cancelled || audioRef.current !== targetAudio) return;
              if (err?.name === 'NotAllowedError') {
                attachUnlockRetry(targetAudio);
              } else if (err?.name !== 'AbortError') {
                startChimeFallback();
              }
            });
          }
        } catch {
          startChimeFallback();
        }
      };
      globalThis.addEventListener('pointerdown', retryPlay, true);
      globalThis.addEventListener('keydown', retryPlay, true);
      unlockCleanupRef.current = () => {
        globalThis.removeEventListener('pointerdown', retryPlay, true);
        globalThis.removeEventListener('keydown', retryPlay, true);
      };
    };

    try {
      const audio = new AudioCtor(INCOMING_RINGTONE_URL);
      audio.loop = true;
      audio.preload = 'auto';
      audio.volume = 0.85;
      audioRef.current = audio;
      audio.addEventListener?.('error', () => {
        if (!cancelled && audioRef.current === audio) startChimeFallback();
      }, { once: true });
      const playback = audio.play();
      if (playback && typeof playback.catch === 'function') {
        void playback.catch(err => {
          if (cancelled || audioRef.current !== audio) return;
          if (err?.name === 'NotAllowedError') {
            attachUnlockRetry(audio);
          } else if (err?.name !== 'AbortError') {
            startChimeFallback();
          }
        });
      }
    } catch {
      startChimeFallback();
    }

    return () => {
      cancelled = true;
      stopRing();
    };
  }, [clearUnlockListeners, muted, ringKey, stopRing]);

  const mute = useCallback(() => {
    if (ringKey) setMutedKey(ringKey);
    stopRing();
  }, [ringKey, stopRing]);

  return { ringMuted: muted, muteRing: mute, stopRing };
}

function detachVoiceEnhancer(attempt, audio) {
  if (attempt?.outputAudio) {
    const out = attempt.outputAudio;
    attempt.outputAudio = null;
    try {
      out.context.removeEventListener('statechange', out.syncElementMute);
      out.source.disconnect();
      out.highpass.disconnect();
      out.presence.disconnect();
      out.compressor.disconnect();
      out.gain.disconnect();
      if (out.context.state !== 'closed') {
        void out.context.close().catch(() => {});
      }
    } catch {
      void 0;
    }
  }
  if (audio) {
    audio.muted = false;
  }
}

function attachVoiceEnhancer(attempt, stream, audio, boostLevel) {
  if (!audio) return;
  detachVoiceEnhancer(attempt, audio);
  audio.autoplay = true;
  audio.playsInline = true;
  audio.volume = 1;
  audio.srcObject = stream;
  const AudioCtx = globalThis.AudioContext || globalThis.webkitAudioContext;
  if (!AudioCtx) {
    audio.muted = false;
    return;
  }
  try {
    const context = new AudioCtx();
    const source = context.createMediaStreamSource(stream);
    const highpass = context.createBiquadFilter();
    highpass.type = 'highpass';
    highpass.frequency.value = 85;
    highpass.Q.value = 0.707;
    const presence = context.createBiquadFilter();
    presence.type = 'peaking';
    presence.frequency.value = 2400;
    presence.Q.value = 0.9;
    presence.gain.value = 1.8;
    const compressor = context.createDynamicsCompressor();
    compressor.threshold.value = -24;
    compressor.knee.value = 18;
    compressor.ratio.value = 3.2;
    compressor.attack.value = 0.004;
    compressor.release.value = 0.2;
    const gain = context.createGain();
    gain.gain.value = boostLevel * 1.15;
    source.connect(highpass);
    highpass.connect(presence);
    presence.connect(compressor);
    compressor.connect(gain);
    gain.connect(context.destination);
    const syncElementMute = () => {
      if (!audio || attempt.outputAudio?.context !== context) return;
      audio.muted = context.state === 'running';
      audio.volume = 1;
    };
    attempt.outputAudio = {
      context,
      source,
      highpass,
      presence,
      compressor,
      gain,
      syncElementMute,
    };
    context.addEventListener('statechange', syncElementMute);
    if (context.state === 'suspended') {
      void context.resume().then(syncElementMute).catch(syncElementMute);
    }
    syncElementMute();
  } catch {
    audio.muted = false;
  }
}

async function acquireVoiceStream() {
  let stream;
  try {
    stream = await navigator.mediaDevices.getUserMedia(VOICE_CAPTURE_CONSTRAINTS);
  } catch (failure) {
    if (failure?.name !== 'OverconstrainedError' && failure?.name !== 'TypeError') {
      throw failure;
    }
    stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false });
  }
  for (const track of stream.getAudioTracks()) {
    if ('contentHint' in track) {
      try {
        track.contentHint = 'speech';
      } catch {
        void 0;
      }
    }
  }
  return stream;
}

async function tuneVoiceSender(sender) {
  if (!sender?.getParameters || !sender?.setParameters) return;
  try {
    const parameters = sender.getParameters();
    if (!Array.isArray(parameters.encodings) || parameters.encodings.length === 0) {
      parameters.encodings = [{}];
    }
    parameters.encodings[0].maxBitrate = 48000;
    parameters.encodings[0].priority = 'high';
    parameters.encodings[0].networkPriority = 'high';
    await sender.setParameters(parameters);
  } catch {
    return;
  }
}

function stopMedia(attempt, audio) {
  attempt.controller.abort();
  clearTimeout(attempt.connectionTimer);
  clearTimeout(attempt.disconnectTimer);
  clearTimeout(attempt.setupTimer);
  clearTimeout(attempt.ringTimer);
  detachVoiceEnhancer(attempt, audio);
  attempt.peer?.close();
  attempt.stream?.getTracks().forEach(track => track.stop());
  if (audio) audio.srcObject = null;
}

function isPeerConnected(peer) {
  return Boolean(
    peer && (
      peer.connectionState === 'connected'
      || peer.iceConnectionState === 'connected'
      || peer.iceConnectionState === 'completed'
    ),
  );
}

export async function collectDescription(peer, type, signal, iceServers = []) {
  const hasIceServers = Array.isArray(iceServers) && iceServers.length > 0;
  const needsRelay = hasIceServers && iceServers.some(server =>
    [server.urls].flat().some(url => /^turns?:/i.test(url)),
  );
  const description = type === 'offer' ? await peer.createOffer() : await peer.createAnswer();
  await peer.setLocalDescription(description);
  if (peer.iceGatheringState !== 'complete') {
    await new Promise(resolve => {
      let settleTimer = null;
      let hasReflexiveOrRelay = false;
      let hasRelay = false;
      const finish = () => {
        clearTimeout(hardTimer);
        clearTimeout(settleTimer);
        peer.removeEventListener('icegatheringstatechange', checkGathering);
        peer.removeEventListener('icecandidate', onCandidate);
        signal.removeEventListener('abort', finish);
        resolve();
      };
      const checkGathering = () => {
        if (peer.iceGatheringState === 'complete') finish();
      };
      const onCandidate = event => {
        if (!event.candidate) {
          finish();
          return;
        }
        const candidateText = event.candidate.candidate || '';
        if (candidateText) {
          if (/\btyp\s+(srflx|prflx|relay)\b/i.test(candidateText)) {
            hasReflexiveOrRelay = true;
          }
          if (event.candidate.type === 'relay' || /\btyp\s+relay\b/i.test(candidateText)) {
            hasRelay = true;
          }
          if (needsRelay && !hasRelay) return;
          clearTimeout(settleTimer);
          const settleDelay = !hasIceServers ? 450 : hasReflexiveOrRelay ? 900 : 2400;
          settleTimer = setTimeout(finish, settleDelay);
        }
      };
      const hardTimer = setTimeout(finish, 6500);
      peer.addEventListener('icegatheringstatechange', checkGathering);
      peer.addEventListener('icecandidate', onCandidate);
      signal.addEventListener('abort', finish, { once: true });
      if (signal.aborted || peer.iceGatheringState === 'complete') finish();
    });
  }
  signal.throwIfAborted();
  const sdp = peer.localDescription?.sdp;
  if (!sdp?.includes('a=candidate:')) throw new Error('Không tìm được kết nối âm thanh. Hãy kiểm tra mạng và thử lại.');
  return enhanceOpusFmtp(sdp);
}

function voiceError(error) {
  if (['NotAllowedError', 'SecurityError'].includes(error?.name)) {
    return copyText('Hãy cho phép truy cập micro trong trình duyệt và thử lại.');
  }
  if (['NotFoundError', 'NotReadableError'].includes(error?.name)) {
    return copyText('Micro chưa sẵn sàng. Hãy kiểm tra thiết bị và thử lại.');
  }
  return errorMessage(error);
}

export function useSupportVoiceCall({
  client,
  chatId,
  side,
  assigned,
  chatClosed = false,
  visible,
  onActivity,
  onCallEnded,
}) {
  const path = chatId ? `/${side}/conversations/${chatId}/call` : '';
  const attemptRef = useRef(null);
  const audioRef = useRef(null);
  const changedAt = useRef(0);
  const previousCallStateRef = useRef('');
  const onCallEndedRef = useRef(onCallEnded);
  const speakerBoostRef = useRef(1);
  const [view, setView] = useState(null);
  const [phase, setPhase] = useState('idle');
  const [muted, setMuted] = useState(false);
  const [speakerBoost, setSpeakerBoost] = useState(1);
  const [qualityWarning, setQualityWarning] = useState('');
  const [elapsed, setElapsed] = useState(0);
  const [soundBlocked, setSoundBlocked] = useState(false);
  const [error, setError] = useState('');
  const [wakeTick, setWakeTick] = useState(0);

  useEffect(() => {
    onCallEndedRef.current = onCallEnded;
  }, [onCallEnded]);

  const supported = Boolean(globalThis.isSecureContext && globalThis.RTCPeerConnection
    && globalThis.navigator?.mediaDevices?.getUserMedia);
  const localActive = phase !== 'idle';
  const enabled = Boolean(chatId && ((visible && assigned) || localActive));
  const { connected: realtimeConnected } = useRealtimeChannel(client, {
    enabled,
    onEvent: event => {
      if (event?.kind === 'support_call' && (!event.chat_id || event.chat_id === chatId)) {
        setWakeTick(value => value + 1);
      }
    },
  });
  const call = view?.chatId === chatId ? view.call : null;
  const available = view?.chatId === chatId ? Boolean(view.available) : false;
  const incoming = Boolean(call?.state === 'ringing' && call.caller !== side);
  const remoteActive = Boolean(call?.state === 'accepted' && !localActive);
  const ringtone = useIncomingRingtone(incoming && !localActive ? `${chatId}:${call?.id}` : '');

  const sendAction = useCallback((targetChatId, id, action, options = {}) => {
    if (!targetChatId || !id) return Promise.resolve(null);
    const timeoutMs = options.timeoutMs ?? SIGNAL_REQUEST_TIMEOUT_MS;
    return callWithTimeout(options.signal, timeoutMs, timedSignal => (
      client.supportChat(`/${side}/conversations/${targetChatId}/call/${id}/actions`, {
        body: { action, ...options.body },
        signal: timedSignal,
      })
    ));
  }, [client, side]);

  const finish = useCallback((attempt, action) => {
    if (!attempt || attemptRef.current !== attempt) return;
    attemptRef.current = null;
    stopMedia(attempt, audioRef.current);
    setPhase('idle');
    setMuted(false);
    setQualityWarning('');
    setElapsed(0);
    setSoundBlocked(false);
    if (action && (attempt.published || attempt.signalingSent)) {
      changedAt.current = performance.now();
      void sendAction(attempt.chatId, attempt.id, action).then(result => {
        if (!attemptRef.current && result) setView({ ...result, chatId: attempt.chatId });
        onCallEndedRef.current?.();
      }).catch(() => {});
    }
  }, [sendAction]);

  const interrupt = useCallback((attempt, customMessage) => {
    if (attemptRef.current !== attempt) return;
    setError(copyText(customMessage || callResults.interrupted));
    finish(attempt, 'failed');
  }, [finish]);

  useEffect(() => {
    const key = call ? `${call.id}:${call.state}` : '';
    const previous = previousCallStateRef.current;
    previousCallStateRef.current = key;
    if (call?.state === 'ended' && previous && !previous.endsWith(':ended')) {
      onCallEndedRef.current?.();
    }
  }, [call]);

  useEffect(() => {
    onActivity?.(localActive);
  }, [localActive, onActivity]);

  useEffect(() => {
    const activeAttempt = attemptRef.current;
    if (activeAttempt && activeAttempt.chatId !== chatId) {
      attemptRef.current = null;
      stopMedia(activeAttempt, audioRef.current);
      if (activeAttempt.published || activeAttempt.signalingSent) {
        void sendAction(activeAttempt.chatId, activeAttempt.id, 'hangup').catch(() => {});
      }
      setPhase('idle');
      setMuted(false);
      setQualityWarning('');
      setElapsed(0);
      setSoundBlocked(false);
    }
    setError('');
  }, [chatId, sendAction]);

  useEffect(() => () => {
    const attempt = attemptRef.current;
    attemptRef.current = null;
    if (attempt) {
      stopMedia(attempt, audioRef.current);
      if (attempt.published || attempt.signalingSent) {
        void sendAction(attempt.chatId, attempt.id, 'hangup').catch(() => {});
      }
    }
    onActivity?.(false);
  }, [onActivity, sendAction]);

  useEffect(() => {
    if (!attemptRef.current || attemptRef.current.chatId !== chatId) return;
    if (chatClosed) {
      finish(attemptRef.current);
    } else if (!assigned) {
      interrupt(attemptRef.current);
    }
  }, [assigned, chatClosed, chatId, finish, interrupt]);

  useEffect(() => {
    if (!enabled || typeof document === 'undefined') return undefined;
    const refreshLiveness = () => {
      if (document.hidden) return;
      if (attemptRef.current?.published) {
        attemptRef.current.checkedAt = Math.max(attemptRef.current.checkedAt, performance.now() - 8000);
      }
      setWakeTick(value => value + 1);
    };
    document.addEventListener('visibilitychange', refreshLiveness);
    if (typeof window !== 'undefined') {
      window.addEventListener('online', refreshLiveness);
    }
    return () => {
      document.removeEventListener('visibilitychange', refreshLiveness);
      if (typeof window !== 'undefined') {
        window.removeEventListener('online', refreshLiveness);
      }
    };
  }, [enabled]);

  useEffect(() => {
    if (!localActive) return undefined;
    const timer = setInterval(() => {
      const attempt = attemptRef.current;
      if (!attempt?.published) return;
      const connected = isPeerConnected(attempt.peer);
      const maxSilenceMs = connected ? CONNECTED_SILENCE_LIMIT_MS : 14000;
      if (performance.now() - attempt.checkedAt > maxSilenceMs) interrupt(attempt);
    }, 2000);
    return () => clearInterval(timer);
  }, [localActive, interrupt]);

  useEffect(() => {
    if (!localActive || !chatId) return undefined;
    const targetChatId = chatId;
    const controller = new AbortController();
    let inFlight = false;
    const beat = async () => {
      const attempt = attemptRef.current;
      if (inFlight || !attempt || attempt.chatId !== targetChatId || !attempt.published || !attempt.remoteReady) {
        return;
      }
      if (performance.now() - attempt.lastHeartbeat < 2500) return;
      inFlight = true;
      try {
        const result = await sendAction(targetChatId, attempt.id, 'heartbeat', {
          signal: controller.signal,
          timeoutMs: POLL_REQUEST_TIMEOUT_MS,
        });
        if (controller.signal.aborted || attemptRef.current !== attempt) return;
        const now = performance.now();
        attempt.lastHeartbeat = now;
        attempt.checkedAt = now;
        if (result) setView({ ...result, chatId: targetChatId });
        if (result?.call?.state === 'ended') finish(attempt);
      } catch (failure) {
        if (controller.signal.aborted || attemptRef.current !== attempt) return;
        if ([401, 403, 404, 409].includes(failure?.status)) {
          interrupt(attempt);
        }
      } finally {
        inFlight = false;
      }
    };
    void beat();
    const timer = setInterval(beat, HEARTBEAT_INTERVAL_MS);
    return () => {
      controller.abort();
      clearInterval(timer);
    };
  }, [chatId, finish, interrupt, localActive, phase, sendAction, wakeTick]);

  useEffect(() => {
    if (phase !== 'connected') {
      setQualityWarning('');
      return undefined;
    }
    let cancelled = false;
    let previousPackets = null;
    let degradedCount = 0;
    const inspectQuality = async () => {
      const attempt = attemptRef.current;
      if (!attempt?.peer || cancelled) return;
      const localTrack = attempt.stream?.getAudioTracks()[0];
      if (!muted && (!localTrack || localTrack.readyState === 'ended' || localTrack.muted)) {
        setQualityWarning('Thiết bị micro đang không thu được tiếng. Hãy kiểm tra micro hoặc tai nghe.');
        return;
      }
      if (typeof attempt.peer.getStats !== 'function') return;
      try {
        const stats = await attempt.peer.getStats();
        if (cancelled || attemptRef.current !== attempt) return;
        let packetsReceived = 0;
        let packetsLost = 0;
        let jitter = 0;
        let roundTripTime = 0;
        stats.forEach(report => {
          if (report.type === 'inbound-rtp' && report.kind === 'audio') {
            packetsReceived += Number(report.packetsReceived || 0);
            packetsLost += Math.max(0, Number(report.packetsLost || 0));
            jitter = Math.max(jitter, Number(report.jitter || 0));
          } else if (report.type === 'candidate-pair' && report.state === 'succeeded' && report.nominated) {
            roundTripTime = Math.max(roundTripTime, Number(report.currentRoundTripTime || 0));
          }
        });
        let lossRatio = 0;
        if (previousPackets) {
          const deltaReceived = Math.max(0, packetsReceived - previousPackets.packetsReceived);
          const deltaLost = Math.max(0, packetsLost - previousPackets.packetsLost);
          const totalDelta = deltaReceived + deltaLost;
          if (totalDelta >= 20) {
            lossRatio = deltaLost / totalDelta;
          }
        }
        previousPackets = { packetsReceived, packetsLost };
        const severe = lossRatio >= 0.15 || roundTripTime >= 0.5;
        const degraded = severe || lossRatio >= 0.08 || jitter >= 0.09 || roundTripTime >= 0.35;
        degradedCount = degraded ? degradedCount + 1 : 0;
        if (severe || degradedCount >= 2) {
          setQualityWarning('Đường truyền mạng đang yếu, âm thanh có thể bị rè hoặc ngắt quãng.');
        } else {
          setQualityWarning('');
        }
      } catch {
        return;
      }
    };
    void inspectQuality();
    const timer = setInterval(inspectQuality, 3000);
    return () => {
      cancelled = true;
      clearInterval(timer);
    };
  }, [muted, phase]);

  useEffect(() => {
    if (phase !== 'connected' && phase !== 'reconnecting') return undefined;
    const update = () => {
      const started = attemptRef.current?.connectedAt;
      if (started !== undefined) setElapsed(Math.floor((performance.now() - started) / 1000));
    };
    update();
    const timer = setInterval(update, 1000);
    return () => clearInterval(timer);
  }, [phase]);

  useEffect(() => {
    if (!enabled || !path) return undefined;
    const targetChatId = chatId;
    const controller = new AbortController();
    let timer;
    const read = async () => {
      if (typeof document !== 'undefined' && document.hidden && !attemptRef.current) {
        timer = setTimeout(read, realtimeConnected ? 20000 : 3000);
        return;
      }
      const requestedAt = performance.now();
      try {
        let result = await callWithTimeout(controller.signal, POLL_REQUEST_TIMEOUT_MS, timedSignal => (
          client.supportChat(path, { signal: timedSignal })
        ));
        if (controller.signal.aborted || requestedAt < changedAt.current) return;
        const attempt = attemptRef.current;
        if (attempt && attempt.chatId === targetChatId) {
          const current = result.call;
          if (!attempt.published) {
            if (attempt.isInvitation && (!result.available || current?.id !== attempt.id || current.state !== 'ringing')) {
              finish(attempt);
            }
          } else {
            attempt.checkedAt = performance.now();
            if (!result.available || current?.id !== attempt.id || current.state === 'ended') {
              finish(attempt);
            } else if (current.state === 'accepted') {
              clearTimeout(attempt.ringTimer);
              if (!attempt.remoteReady) {
                if (!current.answer) {
                  interrupt(attempt);
                  return;
                }
                try {
                  await attempt.peer.setRemoteDescription({ type: 'answer', sdp: current.answer });
                  if (attemptRef.current !== attempt || controller.signal.aborted) return;
                  attempt.remoteReady = true;
                  setPhase(value => (value === 'connected' || isPeerConnected(attempt.peer) ? 'connected' : 'connecting'));
                  if (!isPeerConnected(attempt.peer)) {
                    clearTimeout(attempt.connectionTimer);
                    attempt.connectionTimer = setTimeout(() => {
                      if (!isPeerConnected(attempt.peer)) interrupt(attempt);
                    }, 17000);
                  }
                } catch {
                  interrupt(attempt);
                  return;
                }
              }
              if (attempt.remoteReady && performance.now() - attempt.lastHeartbeat >= 11000) {
                result = await sendAction(targetChatId, attempt.id, 'heartbeat', {
                  signal: controller.signal,
                  timeoutMs: POLL_REQUEST_TIMEOUT_MS,
                });
                if (controller.signal.aborted || attemptRef.current !== attempt) return;
                attempt.lastHeartbeat = performance.now();
                if (result?.call?.state === 'ended') finish(attempt);
              }
            }
          }
        }
        if (result) setView({ ...result, chatId: targetChatId });
      } catch (failure) {
        const attempt = attemptRef.current;
        if (controller.signal.aborted) return;
        if ([401, 403, 404, 409].includes(failure?.status)) {
          setView(null);
          if (attempt) interrupt(attempt);
          if ([401, 403, 404].includes(failure?.status)) return;
        } else if (attempt?.published) {
          const connected = isPeerConnected(attempt.peer);
          if (performance.now() - attempt.checkedAt > (connected ? 36000 : 12000)) {
            interrupt(attempt);
          }
        }
      } finally {
        const nextDelay = attemptRef.current
          ? (realtimeConnected ? 4500 : 900)
          : (realtimeConnected ? 12000 : 1800);
        if (!controller.signal.aborted) timer = setTimeout(read, nextDelay);
      }
    };
    void read();
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [chatId, client, enabled, finish, interrupt, path, realtimeConnected, sendAction, wakeTick]);

  const playRemote = useCallback(async () => {
    const out = attemptRef.current?.outputAudio;
    if (out && out.context.state === 'suspended') {
      void out.context.resume().then(out.syncElementMute).catch(out.syncElementMute);
    }
    try {
      await audioRef.current?.play();
      setSoundBlocked(false);
    } catch {
      setSoundBlocked(true);
    }
  }, []);

  const cycleSpeakerBoost = useCallback(() => {
    const currentIndex = SPEAKER_BOOST_STEPS.indexOf(speakerBoostRef.current);
    const nextBoost = SPEAKER_BOOST_STEPS[(currentIndex + 1) % SPEAKER_BOOST_STEPS.length];
    speakerBoostRef.current = nextBoost;
    setSpeakerBoost(nextBoost);
    const out = attemptRef.current?.outputAudio;
    if (out) {
      out.gain.gain.value = nextBoost * 1.15;
      if (out.context.state === 'suspended') {
        void out.context.resume().then(out.syncElementMute).catch(out.syncElementMute);
      }
    }
    if (audioRef.current?.srcObject) {
      void audioRef.current.play().then(() => setSoundBlocked(false)).catch(() => {});
    }
  }, []);

  const watchPeer = useCallback(attempt => {
    const markConnected = () => {
      attempt.connectedAt ??= performance.now();
      clearTimeout(attempt.connectionTimer);
      clearTimeout(attempt.disconnectTimer);
      clearTimeout(attempt.ringTimer);
      setPhase('connected');
    };
    const scheduleReconnect = () => {
      clearTimeout(attempt.disconnectTimer);
      setPhase('reconnecting');
      attempt.disconnectTimer = setTimeout(() => interrupt(attempt), DISCONNECT_RECOVERY_MS);
    };
    attempt.peer.addEventListener('track', event => {
      if (attemptRef.current !== attempt || event.track.kind !== 'audio' || !audioRef.current) return;
      const remoteStream = event.streams[0] ?? new MediaStream([event.track]);
      attachVoiceEnhancer(attempt, remoteStream, audioRef.current, speakerBoostRef.current);
      void playRemote();
    });
    attempt.peer.addEventListener('connectionstatechange', () => {
      if (attemptRef.current !== attempt) return;
      const state = attempt.peer.connectionState;
      if (state === 'connected') {
        markConnected();
      } else if (state === 'disconnected') {
        scheduleReconnect();
      } else if (state === 'failed' || state === 'closed') {
        interrupt(attempt);
      }
    });
    attempt.peer.addEventListener('iceconnectionstatechange', () => {
      if (attemptRef.current !== attempt) return;
      const iceState = attempt.peer.iceConnectionState;
      if (iceState === 'connected' || iceState === 'completed') {
        markConnected();
      } else if (iceState === 'disconnected' && attempt.peer.connectionState !== 'connected') {
        scheduleReconnect();
      } else if (iceState === 'failed') {
        interrupt(attempt);
      }
    });
  }, [interrupt, playRemote]);

  const connect = useCallback(async invitation => {
    if (!chatId || attemptRef.current || !supported || !available) return;
    ringtone.stopRing();
    setError('');
    setQualityWarning('');
    setPhase('preparing');
    const attempt = {
      id: invitation?.id ?? makeSupportUuid(),
      chatId,
      isInvitation: Boolean(invitation),
      controller: new AbortController(),
      published: false,
      signalingSent: false,
      remoteReady: Boolean(invitation),
      lastHeartbeat: 0,
      checkedAt: performance.now(),
    };
    attemptRef.current = attempt;
    const { signal } = attempt.controller;
    attempt.setupTimer = setTimeout(() => {
      interrupt(attempt, 'Không thể khởi tạo micro hoặc kết nối âm thanh kịp thời. Hãy kiểm tra quyền micro và thử lại.');
    }, SETUP_TIMEOUT_MS);

    try {
      const { ice_servers: iceServers } = await callWithTimeout(signal, SIGNAL_REQUEST_TIMEOUT_MS, timedSignal => (
        client.supportChat(`/${side}/conversations/${chatId}/call/ice`, { signal: timedSignal })
      ));
      signal.throwIfAborted();
      const stream = await acquireVoiceStream();
      if (signal.aborted || attemptRef.current !== attempt) {
        stream.getTracks().forEach(track => track.stop());
        return;
      }
      attempt.stream = stream;
      attempt.peer = new RTCPeerConnection({ iceServers });
      watchPeer(attempt);
      const senders = stream.getAudioTracks().map(track => attempt.peer.addTrack(track, stream));
      await Promise.all(senders.map(tuneVoiceSender));
      if (invitation) await attempt.peer.setRemoteDescription({ type: 'offer', sdp: invitation.offer });
      const sdp = await collectDescription(attempt.peer, invitation ? 'answer' : 'offer', signal, iceServers);
      attempt.signalingSent = true;
      const result = invitation
        ? await sendAction(chatId, attempt.id, 'accept', { body: { sdp }, signal })
        : await callWithTimeout(signal, SIGNAL_REQUEST_TIMEOUT_MS, timedSignal => (
            client.supportChat(`/${side}/conversations/${chatId}/call`, { body: { call_id: attempt.id, sdp }, signal: timedSignal })
          ));
      signal.throwIfAborted();
      clearTimeout(attempt.setupTimer);
      changedAt.current = performance.now();
      if (result) setView({ ...result, chatId });
      if (result?.call?.state === 'ended') {
        finish(attempt);
        return;
      }
      attempt.published = true;
      attempt.checkedAt = performance.now();
      setPhase(value => (value === 'connected' || isPeerConnected(attempt.peer) ? 'connected' : invitation ? 'connecting' : 'ringing'));
      if (invitation) {
        if (!isPeerConnected(attempt.peer)) {
          attempt.connectionTimer = setTimeout(() => {
            if (!isPeerConnected(attempt.peer)) interrupt(attempt);
          }, 17000);
        }
      } else {
        attempt.ringTimer = setTimeout(() => {
          if (attemptRef.current === attempt && !attempt.remoteReady) {
            setError(copyText(callResults.missed));
            finish(attempt, 'hangup');
          }
        }, RING_TIMEOUT_MS);
      }
    } catch (failure) {
      clearTimeout(attempt.setupTimer);
      if (attempt.signalingSent && (signal.aborted || !failure?.status || failure?.status >= 500)) {
        void sendAction(chatId, attempt.id, 'hangup').catch(() => {});
      }
      if (signal.aborted) return;
      setError(voiceError(failure));
      finish(attempt);
    }
  }, [available, chatId, client, finish, interrupt, ringtone, sendAction, side, supported, watchPeer]);

  const remoteAction = useCallback(async action => {
    if (!chatId || !call?.id) return;
    setError('');
    try {
      const result = await sendAction(chatId, call.id, action);
      changedAt.current = performance.now();
      if (result) setView({ ...result, chatId });
      onCallEndedRef.current?.();
    } catch (failure) {
      setError(voiceError(failure));
    }
  }, [call?.id, chatId, sendAction]);

  const toggleMicrophone = useCallback(() => {
    const track = attemptRef.current?.stream?.getAudioTracks()[0];
    if (!track) return;
    track.enabled = !track.enabled;
    setMuted(!track.enabled);
  }, []);

  const hangup = useCallback(() => {
    if (attemptRef.current) finish(attemptRef.current, 'hangup');
    else void remoteAction('hangup');
  }, [finish, remoteAction]);

  const duration = `${String(Math.floor(elapsed / 60)).padStart(2, '0')}:${String(elapsed % 60).padStart(2, '0')}`;
  const status = {
    preparing: 'Đang chuẩn bị micro…',
    ringing: 'Đang chờ bên kia nhận cuộc gọi…',
    connecting: 'Đang kết nối âm thanh…',
    connected: 'Đang gọi thoại',
    reconnecting: 'Đang kết nối lại âm thanh…',
  }[phase] ?? (incoming ? 'Có cuộc gọi đến' : remoteActive ? 'Cuộc gọi đang mở ở cửa sổ khác.'
    : call?.state === 'ended' ? callResults[call.reason] : call?.state === 'ringing' ? 'Đang có lời mời gọi.' : '');

  return {
    chatId,
    side,
    assigned,
    supported,
    available,
    call,
    phase,
    muted,
    speakerBoost,
    qualityWarning,
    elapsed,
    duration,
    status,
    soundBlocked,
    error,
    localActive,
    incoming,
    remoteActive,
    ringMuted: ringtone.ringMuted,
    muteRing: ringtone.muteRing,
    audioRef,
    connect,
    remoteAction,
    toggleMicrophone,
    cycleSpeakerBoost,
    hangup,
    playRemote,
  };
}

export function SupportVoiceCallControls({ voice }) {
  const {
    side,
    assigned,
    supported,
    available,
    call,
    phase,
    muted,
    speakerBoost = 1,
    qualityWarning = '',
    elapsed,
    duration,
    status,
    soundBlocked,
    error,
    localActive,
    incoming,
    remoteActive,
    ringMuted,
    muteRing,
    connect,
    remoteAction,
    toggleMicrophone,
    cycleSpeakerBoost,
    hangup,
    playRemote,
  } = voice;

  if (!assigned && !localActive && !error) return null;

  return <div className="support-voice-call">
    {status && <div className="support-voice-status">
      <p role="status">{copyText(status)}</p>
      {(phase === 'connected' || phase === 'reconnecting') && <time dateTime={`PT${elapsed}S`}>{duration}</time>}
    </div>}
    {qualityWarning && <p className="support-voice-hint">{copyText(qualityWarning)}</p>}
    {error && <p role="alert" className="support-voice-error">{error}</p>}
    {assigned && !supported && <p>{copyText('Hãy mở cổng qua HTTPS hoặc địa chỉ máy cục bộ để dùng micro.')}</p>}
    <div className="support-voice-actions">
      {assigned && supported && !localActive && available && (!call || call.state === 'ended')
        && <button type="button" className="support-chat-secondary" onClick={() => connect(null)}>
          <Phone size={16} aria-hidden="true" />{copyText('Gọi thoại')}
        </button>}
      {incoming && !localActive && <>
        <button type="button" className="support-chat-primary" disabled={!supported} onClick={() => connect(call)}>
          <Phone size={16} aria-hidden="true" />{copyText('Nhận cuộc gọi')}
        </button>
        <button type="button" className="support-chat-secondary" onClick={() => remoteAction('decline')}>
          {copyText('Từ chối cuộc gọi')}
        </button>
        {!ringMuted && <button type="button" className="support-chat-secondary" onClick={muteRing}>
          <BellOff size={15} aria-hidden="true" />{copyText('Tắt chuông')}
        </button>}
      </>}
      {(phase === 'connected' || phase === 'reconnecting' || phase === 'connecting')
        && <button type="button" className="support-chat-secondary" aria-pressed={muted} onClick={toggleMicrophone}>
          {muted ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
          {copyText(muted ? 'Bật micro' : 'Tắt micro')}
        </button>}
      {(phase === 'connected' || phase === 'reconnecting' || phase === 'connecting') && cycleSpeakerBoost
        && <button type="button" className="support-chat-secondary" aria-pressed={speakerBoost > 1} onClick={cycleSpeakerBoost}>
          <Volume2 size={16} aria-hidden="true" />
          {phrase('Âm lượng {0}%', Math.round(speakerBoost * 100))}
        </button>}
      {localActive && <button type="button" className="support-voice-end" onClick={hangup}>
        <PhoneOff size={16} aria-hidden="true" />{copyText(phase === 'preparing' || phase === 'ringing' ? 'Hủy cuộc gọi' : 'Kết thúc cuộc gọi')}
      </button>}
      {!localActive && (remoteActive || (call?.state === 'ringing' && call.caller === side))
        && <button type="button" className="support-voice-end" onClick={() => remoteAction('hangup')}>{copyText('Kết thúc cuộc gọi')}</button>}
      {localActive && soundBlocked && <button type="button" className="support-chat-secondary" onClick={playRemote}>
        {copyText('Bật âm thanh cuộc gọi')}
      </button>}
    </div>
  </div>;
}

export function SupportGlobalCallBar({ voice, unitLabel, incomingChat, onJumpToChat }) {
  const showActive = Boolean(voice?.localActive);
  const showIncoming = Boolean(!showActive && incomingChat);
  const delegatedRing = Boolean(showIncoming && voice?.incoming && voice?.chatId && incomingChat?.id === voice.chatId);
  const globalRing = useIncomingRingtone(showIncoming && !delegatedRing ? `global:${incomingChat.id}` : '');
  const ringMuted = delegatedRing ? Boolean(voice.ringMuted) : globalRing.ringMuted;
  const muteRing = delegatedRing ? voice.muteRing : globalRing.muteRing;

  if (!showActive && !showIncoming) return null;

  if (showActive) {
    return <section className="support-global-call-bar is-active" aria-label={copyText('Cuộc gọi hỗ trợ đang diễn ra')}>
      <div className="support-global-call-info">
        <PhoneCall size={18} aria-hidden="true" />
        <strong>{unitLabel ? phrase('{0} · {1}', copyText(voice.status || 'Đang gọi thoại'), unitLabel) : copyText(voice.status || 'Đang gọi thoại')}</strong>
        {(voice.phase === 'connected' || voice.phase === 'reconnecting') && (
          <time dateTime={`PT${voice.elapsed}S`}>{voice.duration}</time>
        )}
      </div>
      <div className="support-global-call-actions">
        {(voice.phase === 'connected' || voice.phase === 'reconnecting' || voice.phase === 'connecting') && (
          <button type="button" className="support-chat-secondary" aria-pressed={voice.muted} onClick={voice.toggleMicrophone}>
            {voice.muted ? <MicOff size={16} aria-hidden="true" /> : <Mic size={16} aria-hidden="true" />}
            {copyText(voice.muted ? 'Bật micro' : 'Tắt micro')}
          </button>
        )}
        {(voice.phase === 'connected' || voice.phase === 'reconnecting' || voice.phase === 'connecting') && voice.cycleSpeakerBoost && (
          <button type="button" className="support-chat-secondary" aria-pressed={voice.speakerBoost > 1} onClick={voice.cycleSpeakerBoost}>
            <Volume2 size={16} aria-hidden="true" />
            {phrase('Âm lượng {0}%', Math.round((voice.speakerBoost || 1) * 100))}
          </button>
        )}
        {onJumpToChat && (
          <button type="button" className="support-chat-secondary" onClick={() => onJumpToChat(voice.chatId)}>
            {copyText('Quay lại hội thoại')}
          </button>
        )}
        <button type="button" className="support-voice-end" onClick={voice.hangup}>
          <PhoneOff size={16} aria-hidden="true" />
          {copyText(voice.phase === 'preparing' || voice.phase === 'ringing' ? 'Hủy cuộc gọi' : 'Kết thúc cuộc gọi')}
        </button>
      </div>
    </section>;
  }

  return <section className="support-global-call-bar is-incoming" role="alert" aria-label={copyText('Thông báo cuộc gọi đến')}>
    <div className="support-global-call-info">
      <PhoneIncoming size={18} aria-hidden="true" />
      <strong>{phrase('Có cuộc gọi đến từ Căn hộ {0}', incomingChat.unit_number)}</strong>
      {incomingChat.resident_name && <span>{incomingChat.resident_name}</span>}
    </div>
    <div className="support-global-call-actions">
      {onJumpToChat && (
        <button type="button" className="support-chat-primary" onClick={() => onJumpToChat(incomingChat.id)}>
          <Phone size={16} aria-hidden="true" />{copyText('Mở để nghe máy')}
        </button>
      )}
      {!ringMuted && muteRing && (
        <button type="button" className="support-chat-secondary" onClick={muteRing}>
          <BellOff size={15} aria-hidden="true" />{copyText('Tắt chuông')}
        </button>
      )}
    </div>
  </section>;
}

export function SupportVoiceCall({ client, chatId, side, assigned, chatClosed = false, visible, onActivity, onCallEnded }) {
  const voice = useSupportVoiceCall({ client, chatId, side, assigned, chatClosed, visible, onActivity, onCallEnded });
  return <>
    <audio ref={voice.audioRef} autoPlay playsInline />
    <SupportVoiceCallControls voice={voice} />
  </>;
}
