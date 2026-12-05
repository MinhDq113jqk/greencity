import React, { useEffect, useState } from 'react';
import { errorMessage, message as copyText } from '../preferences/messages.js';

export function RequestPhoto({ load, label, description, autoOpen = false }) {
  const [attempt, setAttempt] = useState(autoOpen ? 1 : 0);
  const [state, setState] = useState({});
  useEffect(() => {
    if (!attempt) return undefined;
    const controller = new AbortController();
    let previewUrl;
    setState({ loading: true });
    load(controller.signal).then(({ blob }) => {
      if (controller.signal.aborted) return;
      previewUrl = URL.createObjectURL(blob);
      setState({ previewUrl });
    }).catch(error => { if (!controller.signal.aborted) setState({ error }); });
    return () => {
      controller.abort();
      if (previewUrl) URL.revokeObjectURL(previewUrl);
    };
  }, [load, attempt]);

  return <div className="resident-result-photo">
    {state.previewUrl ? <img src={state.previewUrl} alt={copyText(description)} />
      : <button type="button" className="button-secondary" disabled={state.loading}
        onClick={() => setAttempt(value => value + 1)}>{copyText(state.loading ? 'Đang tải ảnh…' : label)}</button>}
    {state.error && <p role="alert">{errorMessage(state.error)}</p>}
  </div>;
}
