import React from 'react'
import ReactDOM from 'react-dom/client'
import App from './App.jsx'
import { takeInviteFromUrl } from './invite.js'
import './index.css'

takeInviteFromUrl()

ReactDOM.createRoot(document.getElementById('root')).render(
  <React.StrictMode>
    <App />
  </React.StrictMode>,
)
