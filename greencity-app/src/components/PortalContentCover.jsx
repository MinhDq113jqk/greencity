import React, { useEffect, useRef, useState } from 'react';
import { message as copyText } from '../preferences/messages.js';
import './PortalContentCover.css';

export function PortalContentCover({ client, row, unitId, thumbnail = false }) {
  const frame = useRef(null);
  const [visible, setVisible] = useState(false);
  const [state, setState] = useState({ url: '', error: false });
  useEffect(() => {
    if (typeof IntersectionObserver === 'undefined') {
      setVisible(true);
      return undefined;
    }
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        setVisible(true);
        observer.disconnect();
      }
    }, { rootMargin: '100px' });
    if (frame.current) observer.observe(frame.current);
    return () => observer.disconnect();
  }, []);

  useEffect(() => {
    if (!visible) return undefined;
    const controller = new AbortController();
    let url = '';
    setState({ url: '', error: false });
    client.downloadPortalContentImage(row.id, unitId, { signal: controller.signal }).then(({ blob }) => {
      if (controller.signal.aborted) return;
      url = URL.createObjectURL(blob);
      setState({ url, error: false });
    }).catch(() => {
      if (!controller.signal.aborted) setState({ url: '', error: true });
    });
    return () => {
      controller.abort();
      if (url) URL.revokeObjectURL(url);
    };
  }, [client, row.id, row.version, unitId, visible]);

  return <span ref={frame} className={thumbnail ? 'portal-content-cover is-thumbnail' : 'portal-content-cover'}>
    {state.url && <img src={state.url} alt={thumbnail ? '' : row.image_alt || row.title} decoding="async" />}
    {state.error && !thumbnail && <span>{copyText('Không tải được ảnh bìa.')}</span>}
  </span>;
}
