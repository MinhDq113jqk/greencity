import { useEffect, useRef, useState } from 'react';

export function useRealtimeChannel(client, { enabled = true, onEvent } = {}) {
  const [status, setStatus] = useState('disconnected');
  const onEventRef = useRef(onEvent);

  useEffect(() => {
    onEventRef.current = onEvent;
  }, [onEvent]);

  useEffect(() => {
    if (!enabled || typeof client?.subscribeRealtimeEvents !== 'function') {
      setStatus('disconnected');
      return undefined;
    }
    return client.subscribeRealtimeEvents(message => {
      if (message?.type === 'status') {
        setStatus(message.status || 'disconnected');
      } else if (message?.type === 'event' && message.event) {
        onEventRef.current?.(message.event);
      }
    });
  }, [client, enabled]);

  return {
    status,
    connected: status === 'connected',
  };
}
