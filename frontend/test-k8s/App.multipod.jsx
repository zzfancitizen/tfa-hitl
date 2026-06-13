import React from 'react'
import App from '../src/App.jsx'
import PodSwitcher from './PodSwitcher.jsx'

export default function AppMultipod() {
  return (
    <>
      <PodSwitcher
        onPodChange={(pod) => {
          console.log(`[multipod] Switched to ${pod.label} (prefix: "${pod.prefix || 'none'}", port: ${pod.port})`)
        }}
      />
      <App />
    </>
  )
}
