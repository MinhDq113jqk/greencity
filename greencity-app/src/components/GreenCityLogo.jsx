import { message as copyText } from "../preferences/messages.js";
import React from 'react';

export const GreenCityLogo = ({ collapsed = false, className = "" }) => {
  return (
    <div className={`gc-logo flex items-center gap-3 select-none ${className}`}>
      {/* Brand Icon: Smart Urban Building + Radiant Eco Leaf */}
      <div className="gc-logo-mark relative w-10 h-10 rounded-xl bg-gradient-to-br from-emerald-500 via-teal-500 to-sky-600 flex items-center justify-center shadow-lg shadow-teal-500/30 text-white flex-shrink-0 ring-1 ring-white/25">
        <svg
          viewBox="0 0 24 24"
          fill="none"
          stroke="currentColor"
          strokeWidth="2"
          strokeLinecap="round"
          strokeLinejoin="round"
          className="w-6 h-6"
          aria-hidden="true"
        >
          {/* Smart Modern Urban Towers */}
          <path d="M4 21V5a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v16" stroke="currentColor" strokeWidth="1.8" />
          <path d="M12 11h6a2 2 0 0 1 2 2v8" stroke="currentColor" strokeWidth="1.8" />
          {/* Illuminated Tech Grid Windows */}
          <line x1="8" y1="7" x2="8.01" y2="7" stroke="#fef08a" strokeWidth="2.5" />
          <line x1="8" y1="11" x2="8.01" y2="11" stroke="#a7f3d0" strokeWidth="2.5" />
          <line x1="8" y1="15" x2="8.01" y2="15" stroke="#bae6fd" strokeWidth="2.5" />
          <line x1="16" y1="15" x2="16.01" y2="15" stroke="#fef08a" strokeWidth="2.5" />
          {/* Radiant Leaf Accent - Eco Architecture */}
          <path
            d="M17.5 2.8c0 4.2-4.2 5.2-4.2 5.2s1-3.2 4.2-5.2z"
            fill="#99f6e4"
            stroke="#34d399"
            strokeWidth="1.2"
          />
        </svg>
        <div className="gc-logo-dot absolute -bottom-0.5 -right-0.5 w-3 h-3 bg-emerald-400 rounded-full border-2 border-white ring-1 ring-teal-500/40"></div>
      </div>

      {!collapsed && (
        <div className="flex flex-col">
          <div className="flex items-center gap-1.5">
            <span className="gc-logo-wordmark font-bold text-lg tracking-tight text-slate-900 leading-none">
              Green<span className="gc-logo-accent text-teal-600">City</span>
            </span>
          </div>
          <span className="gc-logo-subtitle text-[11px] text-slate-500 font-medium tracking-normal mt-0.5 leading-tight">{copyText("Quản trị Vận hành Đô thị ")}</span>
        </div>
      )}
    </div>
  );
};
