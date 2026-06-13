import { useState, useEffect, useRef, useSyncExternalStore } from 'react'
import { getEntries, subscribe, clearEntries } from '../utils/logStore.js'

const LEVEL_ICONS = { debug: '\u25B8', info: '\u25B8', warn: '\u25B8', error: '\u25B8' }
const LEVEL_ICONS_EXPANDED = { debug: '\u25BE', info: '\u25BE', warn: '\u25BE', error: '\u25BE' }

function formatTime(timestamp) {
  return new Date(timestamp).toTimeString().slice(0, 8)
}

export default function DebugPanel({ isOpen, onClose }) {
  const entries = useSyncExternalStore(subscribe, getEntries)
  const [expandedIds, setExpandedIds] = useState(new Set())
  const entriesEndRef = useRef(null)

  useEffect(() => {
    if (typeof entriesEndRef.current?.scrollIntoView === 'function') {
      entriesEndRef.current.scrollIntoView({ behavior: 'smooth' })
    }
  }, [entries])

  function toggleExpand(id) {
    setExpandedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) {
        next.delete(id)
      } else {
        next.add(id)
      }
      return next
    })
  }

  function handleClear() {
    clearEntries()
    setExpandedIds(new Set())
  }

  return (
    <div className={`debug-panel ${isOpen ? '' : 'debug-panel-closed'}`}>
      <div className="debug-panel-header">
        <h2>Request Logs</h2>
        <button className="debug-panel-close-btn" onClick={onClose} aria-label="Close">
          <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round">
            <line x1="18" y1="6" x2="6" y2="18" />
            <line x1="6" y1="6" x2="18" y2="18" />
          </svg>
        </button>
      </div>
      <div className="debug-panel-entries">
        {entries.length === 0 && (
          <div className="debug-panel-empty">No log entries yet.</div>
        )}
        {entries.map((entry) => {
          const isExpanded = expandedIds.has(entry.id)
          const icons = isExpanded ? LEVEL_ICONS_EXPANDED : LEVEL_ICONS
          return (
            <div key={entry.id}>
              <div
                className={`log-entry log-level-${entry.level}`}
                onClick={() => toggleExpand(entry.id)}
              >
                <span className="log-entry-icon">{icons[entry.level] || '\u25B8'}</span>
                <span className="log-entry-message">{entry.message}</span>
              </div>
              {isExpanded && entry.fields && Object.keys(entry.fields).length > 0 && (
                <div className="log-entry-fields">
                  {Object.entries(entry.fields).map(([k, v]) => (
                    <div key={k}>
                      <span className="log-entry-field-key">{k}</span>
                      {' = '}
                      <span className="log-entry-field-value">{String(v)}</span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )
        })}
        <div ref={entriesEndRef} />
      </div>
    </div>
  )
}
