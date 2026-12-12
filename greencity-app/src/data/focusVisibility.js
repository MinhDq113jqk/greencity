const KNOWN_OVERLAY_SELECTOR = '.green-assistant, .form-action-bar, .app-toast, .parcel-detail, .refund-summary';
const KEYBOARD_NAV_KEYS = new Set([
  'Tab', 'ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight',
  'Home', 'End', 'PageUp', 'PageDown', 'Enter', 'Escape', ' ',
]);

export function rectsIntersect(first, second) {
  if (!first || !second) return false;
  if (first.width <= 0 || first.height <= 0 || second.width <= 0 || second.height <= 0) return false;
  return first.right > second.left
    && first.left < second.right
    && first.bottom > second.top
    && first.top < second.bottom;
}

export function computeFocusScrollDelta({ targetRect, overlayRect, viewportHeight, margin = 16 }) {
  if (!rectsIntersect(targetRect, overlayRect)) return 0;
  const overlayCenterY = (overlayRect.top + overlayRect.bottom) / 2;
  if (overlayCenterY >= viewportHeight / 2) {
    return Math.ceil(targetRect.bottom - overlayRect.top + margin);
  }
  return -Math.ceil(overlayRect.bottom - targetRect.top + margin);
}

function isVisibleOverlay(element, target) {
  if (!element || element === target) return false;
  if (element.contains(target) || target.contains(element)) return false;
  const style = globalThis.getComputedStyle?.(element);
  if (!style) return false;
  if (style.display === 'none' || style.visibility === 'hidden' || style.pointerEvents === 'none') return false;
  if (style.position !== 'fixed' && style.position !== 'sticky') return false;
  const rect = element.getBoundingClientRect();
  return rect.width > 0 && rect.height > 0;
}

function findFixedOrStickyAncestor(node, stopNode) {
  let cursor = node;
  while (cursor && cursor !== stopNode && cursor.nodeType === 1) {
    const position = globalThis.getComputedStyle?.(cursor)?.position;
    if (position === 'fixed' || position === 'sticky') return cursor;
    cursor = cursor.parentElement;
  }
  return null;
}

export function collectBlockingOverlays(target, rootDocument = globalThis.document) {
  if (!target || !rootDocument) return [];
  const activeDialog = target.closest?.('dialog[open]') || null;
  const scopeRoot = activeDialog || rootDocument;
  const candidates = new Set();

  for (const node of scopeRoot.querySelectorAll?.(KNOWN_OVERLAY_SELECTOR) || []) {
    if (isVisibleOverlay(node, target)) candidates.add(node);
  }

  const targetRect = target.getBoundingClientRect?.();
  if (targetRect && targetRect.width > 0 && targetRect.height > 0 && typeof rootDocument.elementsFromPoint === 'function') {
    const viewW = globalThis.innerWidth || 0;
    const viewH = globalThis.innerHeight || 0;
    const samplePoints = [
      [targetRect.left + Math.min(8, targetRect.width / 2), targetRect.top + Math.min(8, targetRect.height / 2)],
      [targetRect.left + targetRect.width / 2, targetRect.top + targetRect.height / 2],
      [targetRect.right - Math.min(8, targetRect.width / 2), targetRect.bottom - Math.min(8, targetRect.height / 2)],
      [targetRect.left + Math.min(8, targetRect.width / 2), targetRect.bottom - Math.min(8, targetRect.height / 2)],
      [targetRect.right - Math.min(8, targetRect.width / 2), targetRect.top + Math.min(8, targetRect.height / 2)],
    ];
    for (const [x, y] of samplePoints) {
      if (x < 0 || y < 0 || x >= viewW || y >= viewH) continue;
      for (const hit of rootDocument.elementsFromPoint(x, y)) {
        if (hit === target || target.contains(hit)) break;
        const overlay = findFixedOrStickyAncestor(hit, activeDialog || rootDocument.body);
        if (overlay && (!activeDialog || activeDialog.contains(overlay)) && isVisibleOverlay(overlay, target)) {
          candidates.add(overlay);
        }
      }
    }
  }

  return [...candidates];
}

export function findScrollContainer(target, rootDocument = globalThis.document) {
  const activeDialog = target?.closest?.('dialog[open]') || null;
  let cursor = target?.parentElement || null;
  while (cursor && cursor !== rootDocument?.body) {
    const style = globalThis.getComputedStyle?.(cursor);
    if (style && ['auto', 'scroll', 'overlay'].includes(style.overflowY) && cursor.scrollHeight > cursor.clientHeight + 1) {
      return cursor;
    }
    if (cursor === activeDialog) return activeDialog;
    cursor = cursor.parentElement;
  }
  return activeDialog || rootDocument?.scrollingElement || rootDocument?.documentElement || null;
}

export function ensureFocusedElementVisible(target, rootDocument = globalThis.document) {
  if (!target || target.nodeType !== 1 || !rootDocument) return 0;
  const targetRect = target.getBoundingClientRect?.();
  if (!targetRect || targetRect.width <= 0 || targetRect.height <= 0) return 0;
  const scrollContainer = findScrollContainer(target, rootDocument);
  if (!scrollContainer) return 0;

  const isDocumentScroll = scrollContainer === rootDocument.scrollingElement || scrollContainer === rootDocument.documentElement;
  const containerRect = isDocumentScroll
    ? { top: 0, bottom: globalThis.innerHeight || 0, height: globalThis.innerHeight || 0 }
    : scrollContainer.getBoundingClientRect();
  const viewportHeight = containerRect.height || globalThis.innerHeight || 0;

  let scrollDown = 0;
  let scrollUp = 0;
  for (const overlay of collectBlockingOverlays(target, rootDocument)) {
    const overlayRect = overlay.getBoundingClientRect();
    const delta = computeFocusScrollDelta({ targetRect, overlayRect, viewportHeight });
    if (delta > scrollDown) scrollDown = delta;
    if (delta < scrollUp) scrollUp = delta;
  }

  const applied = scrollDown > 0 ? scrollDown : scrollUp;
  if (applied === 0) return 0;
  if (isDocumentScroll && typeof globalThis.scrollBy === 'function') {
    globalThis.scrollBy(0, applied);
  } else {
    scrollContainer.scrollTop += applied;
  }
  return applied;
}

export function installFocusVisibilityGuard(rootDocument = globalThis.document) {
  if (!rootDocument || typeof rootDocument.addEventListener !== 'function') return () => {};
  let keyboardActive = false;
  let scheduledFrame = 0;

  const onKeyDown = event => {
    if (KEYBOARD_NAV_KEYS.has(event.key)) keyboardActive = true;
  };
  const onPointerDown = () => {
    keyboardActive = false;
  };
  const onFocusIn = event => {
    const target = event.target;
    if (!target || target.nodeType !== 1) return;
    let matchesFocusVisible = false;
    try {
      matchesFocusVisible = target.matches(':focus-visible');
    } catch {
      matchesFocusVisible = false;
    }
    if (!keyboardActive && !matchesFocusVisible) return;
    if (scheduledFrame && typeof globalThis.cancelAnimationFrame === 'function') {
      globalThis.cancelAnimationFrame(scheduledFrame);
    }
    const run = () => {
      scheduledFrame = 0;
      if (rootDocument.activeElement === target) ensureFocusedElementVisible(target, rootDocument);
    };
    if (typeof globalThis.requestAnimationFrame === 'function') {
      scheduledFrame = globalThis.requestAnimationFrame(run);
    } else {
      run();
    }
  };

  rootDocument.addEventListener('keydown', onKeyDown, true);
  rootDocument.addEventListener('pointerdown', onPointerDown, true);
  rootDocument.addEventListener('focusin', onFocusIn, true);
  return () => {
    if (scheduledFrame && typeof globalThis.cancelAnimationFrame === 'function') {
      globalThis.cancelAnimationFrame(scheduledFrame);
    }
    rootDocument.removeEventListener('keydown', onKeyDown, true);
    rootDocument.removeEventListener('pointerdown', onPointerDown, true);
    rootDocument.removeEventListener('focusin', onFocusIn, true);
  };
}
