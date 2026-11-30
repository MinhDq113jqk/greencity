import { message as copyText } from "../preferences/messages.js";
import React from 'react';
import { CheckCircle2, AlertCircle, Info, X } from 'lucide-react';

export const Toast = ({ message, type = 'success', onClose }) => {
  if (!message) return null;

  const bgStyles = {
    success: 'bg-gradient-to-r from-emerald-700 to-teal-700 text-white border-emerald-500/50 shadow-teal-900/30',
    info: 'bg-gradient-to-r from-sky-700 to-indigo-700 text-white border-sky-400/40 shadow-sky-900/30',
    warning: 'bg-gradient-to-r from-amber-700 to-orange-700 text-white border-amber-400/40 shadow-amber-900/30',
    error: 'bg-gradient-to-r from-rose-700 to-red-700 text-white border-rose-400/40 shadow-rose-900/30',
  };

  const icons = {
    success: <CheckCircle2 size={18} className="text-emerald-200 flex-shrink-0" aria-hidden="true" />,
    info: <Info size={18} className="text-sky-200 flex-shrink-0" aria-hidden="true" />,
    warning: <AlertCircle size={18} className="text-amber-200 flex-shrink-0" aria-hidden="true" />,
    error: <AlertCircle size={18} className="text-rose-200 flex-shrink-0" aria-hidden="true" />,
  };

  const variant = bgStyles[type] ? type : 'success';

  return (
    <div className="app-toast" role="status" aria-live="polite" aria-atomic="true">
      <div className={`flex items-center gap-3 px-4 py-3 rounded-2xl shadow-xl border text-xs font-semibold ${bgStyles[variant]}`}>
        {icons[variant]}
        <span>{copyText(message)}</span>
        <button
          aria-label={copyText("Đóng thông báo")}
          onClick={onClose}
          className="ml-2 p-1 rounded-lg hover:bg-white/20 transition-colors text-white/85 hover:text-white"
        >
          <X size={14} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
};
