import { message as copyText } from "../preferences/messages.js";
import React from 'react';

export const GreenCityMark = ({ className = "w-8 h-8", size }) => (
  <svg
    viewBox="0 0 256 256"
    width={size}
    height={size}
    fill="none"
    className={className}
    aria-hidden="true"
  >
    {/* Terraced Canopy — Concept C: eco-towers, morning sun & concentric canal horizon */}
    <path fill="#12B877" d="M 33 120 A 44 44 0 0 1 77 76 A 6 6 0 0 1 83 82 V 176.43 A 418 418 0 0 0 33 184.94 Z" />
    <path fill="#0B5D56" d="M 103 36 A 6 6 0 0 1 109 30 A 44 44 0 0 1 153 74 V 174.75 A 418 418 0 0 0 103 174.75 Z" />
    <path fill="#12B877" d="M 173 114 A 6 6 0 0 1 179 108 A 44 44 0 0 1 223 152 V 184.94 A 418 418 0 0 0 173 176.43 Z" />
    <circle fill="#EB8C00" cx="198" cy="64" r="19" />
    <path fill="#0284C7" d="M 24.47 205.63 A 400 400 0 0 1 231.53 205.63 A 13 13 0 0 1 224.8 230.74 A 374 374 0 0 0 31.2 230.74 A 13 13 0 0 1 24.47 205.63 Z" />
  </svg>
);

export const GreenCityLogo = ({ collapsed = false, className = "" }) => {
  return (
    <div className={`gc-logo flex items-center gap-3 select-none ${className}`}>
      <div className="gc-logo-mark relative w-10 h-10 rounded-xl bg-white flex items-center justify-center shadow-md shadow-teal-950/15 flex-shrink-0 ring-1 ring-teal-700/15">
        <GreenCityMark className="w-8 h-8" />
      </div>

      {!collapsed && (
        <div className="flex flex-col">
          <div className="flex items-center gap-1.5">
            <span className="gc-logo-wordmark font-extrabold text-lg tracking-tight text-[#0B5D56] leading-none">
              Green<span className="gc-logo-accent text-[#0284C7]">City</span>
            </span>
          </div>
          <span className="gc-logo-subtitle text-[11px] text-slate-500 font-medium tracking-normal mt-0.5 leading-tight">{copyText("Quản trị Vận hành Đô thị ")}</span>
        </div>
      )}
    </div>
  );
};
