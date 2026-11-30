import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import './index.css'
import './preferences/display.css'
import { initializePreferences, PreferencesProvider } from './preferences/Preferences.jsx'

const preferences = initializePreferences()

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <PreferencesProvider initial={preferences}><App /></PreferencesProvider>
  </React.StrictMode>,
)
