const RECONNECT_DELAYS_MS = [1000, 2000, 5000, 10000];

export function parseSseBuffer(buffer, onFrame) {
  const normalized = String(buffer || '').replace(/\r\n/g, '\n');
  let remainder = normalized;
  while (true) {
    const boundary = remainder.indexOf('\n\n');
    if (boundary === -1) break;
    const rawBlock = remainder.slice(0, boundary);
    remainder = remainder.slice(boundary + 2);
    if (!rawBlock.trim()) continue;
    let eventName = 'message';
    const dataLines = [];
    for (const line of rawBlock.split('\n')) {
      if (!line || line.startsWith(':')) continue;
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim() || 'message';
      } else if (line.startsWith('data:')) {
        dataLines.push(line.slice(5).trimStart());
      }
    }
    if (!dataLines.length) continue;
    const rawData = dataLines.join('\n');
    let parsed = rawData;
    try {
      parsed = JSON.parse(rawData);
    } catch {
      parsed = rawData;
    }
    onFrame({ event: eventName, data: parsed });
  }
  return remainder;
}

export function createRealtimeHub({ getUrl, getToken, getRevision, fetchImpl }) {
  const listeners = new Set();
  let status = 'disconnected';
  let activeController = null;
  let reconnectTimer = null;
  let attempt = 0;
  let browserListenersBound = false;

  const emit = message => {
    for (const listener of Array.from(listeners)) {
      try {
        listener(message);
      } catch {
        void 0;
      }
    }
  };

  const setStatus = next => {
    if (status === next) return;
    status = next;
    emit({ type: 'status', status: next });
  };

  const reconnectNow = () => {
    if (!listeners.size || !getToken() || activeController) return;
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    attempt = 0;
    void connect();
  };

  const onBrowserOnline = () => {
    reconnectNow();
  };

  const onVisibilityChange = () => {
    if (typeof document !== 'undefined' && !document.hidden) {
      reconnectNow();
    }
  };

  const bindBrowserEvents = () => {
    if (browserListenersBound) return;
    browserListenersBound = true;
    if (typeof window !== 'undefined' && typeof window.addEventListener === 'function') {
      window.addEventListener('online', onBrowserOnline);
    }
    if (typeof document !== 'undefined' && typeof document.addEventListener === 'function') {
      document.addEventListener('visibilitychange', onVisibilityChange);
    }
  };

  const unbindBrowserEvents = () => {
    if (!browserListenersBound) return;
    browserListenersBound = false;
    if (typeof window !== 'undefined' && typeof window.removeEventListener === 'function') {
      window.removeEventListener('online', onBrowserOnline);
    }
    if (typeof document !== 'undefined' && typeof document.removeEventListener === 'function') {
      document.removeEventListener('visibilitychange', onVisibilityChange);
    }
  };

  const stop = () => {
    if (reconnectTimer) {
      clearTimeout(reconnectTimer);
      reconnectTimer = null;
    }
    if (activeController) {
      activeController.abort();
      activeController = null;
    }
    attempt = 0;
    setStatus('disconnected');
  };

  const scheduleReconnect = expectedRevision => {
    if (!listeners.size || !getToken() || getRevision() !== expectedRevision) {
      setStatus('disconnected');
      return;
    }
    const delay = RECONNECT_DELAYS_MS[Math.min(attempt, RECONNECT_DELAYS_MS.length - 1)];
    attempt += 1;
    setStatus('disconnected');
    reconnectTimer = setTimeout(() => {
      reconnectTimer = null;
      void connect();
    }, delay);
  };

  const connect = async () => {
    if (activeController || !listeners.size) return;
    const token = getToken();
    const revision = getRevision();
    if (!token) {
      setStatus('disconnected');
      return;
    }
    const controller = new AbortController();
    activeController = controller;
    setStatus('connecting');
    let fatal = false;
    try {
      const response = await fetchImpl(getUrl(), {
        method: 'GET',
        headers: {
          Accept: 'text/event-stream',
          Authorization: `Bearer ${token}`,
        },
        signal: controller.signal,
      });
      if (controller.signal.aborted || getRevision() !== revision) return;
      if (!response.ok) {
        if ([401, 403, 404].includes(response.status)) fatal = true;
        return;
      }
      const reader = response.body?.getReader?.();
      if (!reader) {
        fatal = true;
        return;
      }
      const decoder = new TextDecoder();
      let buffer = '';
      while (!controller.signal.aborted && getRevision() === revision) {
        const { done, value } = await reader.read();
        if (done) break;
        if (value) {
          buffer += decoder.decode(value, { stream: true });
          buffer = parseSseBuffer(buffer, frame => {
            if (frame.event === 'ready') {
              attempt = 0;
              setStatus('connected');
            } else if (frame.event === 'update' && frame.data && typeof frame.data === 'object') {
              attempt = 0;
              setStatus('connected');
              emit({ type: 'event', event: frame.data });
            }
          });
        }
      }
    } catch (failure) {
      if (failure?.name === 'AbortError') return;
    } finally {
      if (activeController === controller) {
        activeController = null;
      }
      if (!controller.signal.aborted && !fatal && listeners.size > 0 && getRevision() === revision && getToken()) {
        scheduleReconnect(revision);
      } else if (!activeController) {
        setStatus('disconnected');
      }
    }
  };

  return {
    subscribe(listener) {
      if (typeof listener !== 'function') return () => {};
      listeners.add(listener);
      bindBrowserEvents();
      listener({ type: 'status', status });
      if (!activeController && !reconnectTimer && getToken()) {
        void connect();
      }
      return () => {
        listeners.delete(listener);
        if (listeners.size === 0) {
          unbindBrowserEvents();
          stop();
        }
      };
    },
    resetSession() {
      stop();
      if (listeners.size > 0 && getToken()) {
        void connect();
      }
    },
    getStatus: () => status,
  };
}
