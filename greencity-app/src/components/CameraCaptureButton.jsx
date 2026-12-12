import React, { useRef } from 'react';
import { Camera } from 'lucide-react';
import { message as copyText } from '../preferences/messages.js';

export function CameraCaptureButton({
  onCapture,
  disabled = false,
  accept = 'image/jpeg,image/png',
  label = 'Chụp ảnh trực tiếp',
  ariaLabel,
  compact = false,
  className = 'button-secondary field-camera-button',
}) {
  const inputRef = useRef(null);

  return <>
    <input
      ref={inputRef}
      type="file"
      accept={accept}
      capture="environment"
      hidden
      disabled={disabled}
      onChange={event => {
        const file = event.target.files?.[0] || null;
        if (file) onCapture?.(file);
        event.target.value = '';
      }}
    />
    <button
      type="button"
      className={className}
      disabled={disabled}
      aria-label={copyText(ariaLabel || label)}
      title={copyText(label)}
      onClick={() => inputRef.current?.click()}
    >
      <Camera size={compact ? 18 : 16} aria-hidden="true" />
      {!compact && <span>{copyText(label)}</span>}
    </button>
  </>;
}
