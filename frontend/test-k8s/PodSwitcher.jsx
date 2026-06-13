import React, { useState } from 'react'
import { setRoutePrefix, fetchAgentCard } from '../src/services/a2aClient.js'

const POD_OPTIONS = [
  { label: 'Auto (LB :5000)', prefix: '', port: 5000 },
  { label: 'Pod 1 (:5001)', prefix: '/pod1', port: 5001 },
  { label: 'Pod 2 (:5002)', prefix: '/pod2', port: 5002 },
  { label: 'Pod 3 (:5003)', prefix: '/pod3', port: 5003 },
]

export default function PodSwitcher({ onPodChange }) {
  const [selected, setSelected] = useState(0)
  const [status, setStatus] = useState(null)

  async function handleChange(e) {
    const idx = parseInt(e.target.value, 10)
    const pod = POD_OPTIONS[idx]

    setSelected(idx)
    setRoutePrefix(pod.prefix)
    setStatus('connecting...')

    try {
      await fetchAgentCard()
      setStatus('connected')
      if (onPodChange) onPodChange(pod)
    } catch {
      setStatus('unreachable')
    }

    setTimeout(() => setStatus(null), 2000)
  }

  return (
    <div style={styles.container}>
      <label style={styles.label}>Target:</label>
      <select value={selected} onChange={handleChange} style={styles.select}>
        {POD_OPTIONS.map((opt, i) => (
          <option key={i} value={i}>{opt.label}</option>
        ))}
      </select>
      {status && (
        <span style={{
          ...styles.status,
          color: status === 'connected' ? '#4caf50' : status === 'unreachable' ? '#f44336' : '#ff9800',
        }}>
          {status}
        </span>
      )}
    </div>
  )
}

const styles = {
  container: {
    display: 'flex',
    alignItems: 'center',
    gap: '8px',
    padding: '4px 12px',
    background: '#1a1a2e',
    borderBottom: '1px solid #333',
    fontSize: '12px',
  },
  label: {
    color: '#aaa',
    fontWeight: 500,
  },
  select: {
    background: '#2a2a3e',
    color: '#eee',
    border: '1px solid #444',
    borderRadius: '4px',
    padding: '2px 6px',
    fontSize: '12px',
  },
  status: {
    fontSize: '11px',
    fontWeight: 500,
  },
}
