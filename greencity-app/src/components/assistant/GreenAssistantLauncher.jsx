import React, { useEffect, useState } from 'react';
import { phrase } from '../../preferences/messages.js';
import {
  ASSISTANT_STORAGE_KEY,
  assistantAccountClearSignalKey,
  clearAssistantHistory,
  loadAssistantHistory,
  persistAssistantHistory,
} from '../../data/assistantStore';
import { LazySection, lazyNamed } from '../LazySection';
import { GreenPet } from './GreenPet';
import './green-assistant.css';

const LazyGreenAssistant = lazyNamed(() => import('./GreenAssistant'), 'GreenAssistant');

export function GreenAssistantLauncher(props) {
  const {
    accountId,
    launcherLabel = 'Mở GreenAssistant',
    historyKey = ASSISTANT_STORAGE_KEY,
    initialState = null,
    defaultOpen = false,
    isOpen,
    onOpenChange,
  } = props;

  const [activated, setActivated] = useState(Boolean(defaultOpen || isOpen));
  const [hoverSignal, setHoverSignal] = useState(0);

  useEffect(() => {
    if (activated || initialState || typeof window === 'undefined') return undefined;
    try {
      const existing = loadAssistantHistory(window.localStorage, historyKey);
      persistAssistantHistory(window.localStorage, existing, historyKey);
    } catch {
      // Storage errors are surfaced inside GreenAssistant once opened.
    }
    const onStorage = event => {
      if (accountId && event.key === assistantAccountClearSignalKey(accountId)) {
        try {
          clearAssistantHistory(window.localStorage, historyKey);
        } catch {
          // Ignore storage removal errors in detached launcher shell.
        }
      }
    };
    window.addEventListener('storage', onStorage);
    return () => window.removeEventListener('storage', onStorage);
  }, [activated, accountId, historyKey, initialState]);

  const shellButton = (
    <div className="green-assistant">
      <button
        type="button"
        className="assistant-launcher"
        onClick={() => {
          setActivated(true);
          onOpenChange?.(true);
        }}
        onPointerEnter={() => setHoverSignal(value => value + 1)}
        aria-label={phrase(`${launcherLabel}{0}`, '')}
        aria-expanded={false}
        aria-controls="green-assistant-panel"
      >
        <span className="assistant-launcher-label" aria-hidden="true">GreenAssistant</span>
        <GreenPet playWelcome hoverSignal={hoverSignal} />
      </button>
    </div>
  );

  if (!activated) {
    return shellButton;
  }

  const loadingDialog = (
    <div className="green-assistant is-open">
      <section
        id="green-assistant-panel"
        className="assistant-panel"
        role="dialog"
        aria-modal="false"
        aria-labelledby="assistant-title"
      >
        <header className="assistant-header">
          <div className="assistant-heading">
            <h2 id="assistant-title">GreenAssistant</h2>
          </div>
        </header>
      </section>
    </div>
  );

  return (
    <LazySection resetKey={historyKey} fallback={isOpen === false ? shellButton : loadingDialog} silentOnError>
      <LazyGreenAssistant {...props} defaultOpen />
    </LazySection>
  );
}
