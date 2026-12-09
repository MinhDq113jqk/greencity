import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'
import './preferences/display.css'
import { initializePreferences, PreferencesProvider } from './preferences/Preferences.jsx'
import { installFocusVisibilityGuard } from './data/focusVisibility.js'

const preferences = initializePreferences()
installFocusVisibilityGuard()

if (import.meta.env.PROD && typeof window !== 'undefined' && 'serviceWorker' in navigator) {
  window.addEventListener('load', () => {
    void navigator.serviceWorker.register('/sw.js', { scope: '/' }).catch(() => {})
  })
}

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <PreferencesProvider initial={preferences}><App /></PreferencesProvider>
  </React.StrictMode>,
)
