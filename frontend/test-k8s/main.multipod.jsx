import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import AppMultipod from './App.multipod.jsx'
import '../src/App.css'

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <AppMultipod />
  </StrictMode>,
)
