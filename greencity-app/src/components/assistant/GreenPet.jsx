import React, { useEffect, useState } from 'react';
import { ASSISTANT_ANIMATIONS, resolveMascotState } from './assistantMascot.js';

export { ASSISTANT_ANIMATIONS, resolveMascotState };

let animationsPreloaded = false;

function preloadAssistantAnimations() {
  if (animationsPreloaded || typeof Image === 'undefined') return;
  animationsPreloaded = true;
  for (const { src } of Object.values(ASSISTANT_ANIMATIONS)) {
    const img = new Image();
    img.src = src;
  }
}

export function GreenPet({
  state,
  thinking = false,
  listening = false,
  playWelcome = false,
  welcomeKey = 0,
  celebrateKey = 0,
  hoverSignal = 0,
  interactive = true,
  alt = '',
  className = '',
  onPointerEnter,
}) {
  const explicitState = state && Object.prototype.hasOwnProperty.call(ASSISTANT_ANIMATIONS, state) ? state : null;
  const [transient, setTransient] = useState(() => (playWelcome ? { kind: 'welcome', id: 0 } : null));
  const [wasThinking, setWasThinking] = useState(thinking);
  const [lastWelcome, setLastWelcome] = useState(welcomeKey);
  const [lastCelebrate, setLastCelebrate] = useState(celebrateKey);
  const [lastHover, setLastHover] = useState(hoverSignal);

  if (thinking !== wasThinking) {
    setWasThinking(thinking);
    if (thinking && (transient?.kind === 'welcome' || transient?.kind === 'hover')) {
      setTransient(null);
    }
  }
  if (welcomeKey !== lastWelcome) {
    setLastWelcome(welcomeKey);
    if (welcomeKey > 0) setTransient({ kind: 'welcome', id: welcomeKey });
  }
  if (celebrateKey !== lastCelebrate) {
    setLastCelebrate(celebrateKey);
    if (celebrateKey > 0) setTransient({ kind: 'success', id: celebrateKey });
  }
  if (hoverSignal !== lastHover) {
    setLastHover(hoverSignal);
    if (interactive && !explicitState && !thinking && !listening && !transient) {
      setTransient({ kind: 'hover', id: hoverSignal });
    }
  }

  useEffect(() => {
    preloadAssistantAnimations();
  }, []);

  useEffect(() => {
    if (!transient) return undefined;
    const duration = ASSISTANT_ANIMATIONS[transient.kind]?.duration || 0;
    if (!duration) return undefined;
    const timer = setTimeout(() => {
      setTransient(current => (current === transient ? null : current));
    }, duration);
    return () => clearTimeout(timer);
  }, [transient]);

  const activeState = resolveMascotState({
    state: explicitState,
    thinking,
    listening,
    transient: transient?.kind || null,
  });
  const animation = ASSISTANT_ANIMATIONS[activeState];

  const handlePointerEnter = event => {
    onPointerEnter?.(event);
    if (!interactive || explicitState) return;
    if (activeState === 'idle') {
      setTransient(current => ({ kind: 'hover', id: (current?.id || 0) + 1 }));
    }
  };

  return <img
    src={animation.src}
    alt={alt}
    width={362}
    height={362}
    draggable={false}
    decoding="async"
    aria-hidden={alt ? undefined : true}
    data-mascot-state={activeState}
    onPointerEnter={handlePointerEnter}
    className={`green-pet is-${activeState}${activeState === 'talk' ? ' is-thinking' : ''}${className ? ` ${className}` : ''}`}
  />;
}
