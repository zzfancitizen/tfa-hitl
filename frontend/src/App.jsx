import React, { useState, useEffect, useRef } from 'react'
import {
  sendMessage,
  sendStreamingMessage,
  fetchAgentCard,
  extractResponse,
  setRoutePrefix,
} from './services/a2aClient.js'
import { generateId } from './utils/ids.js'
import { filterThinkingStep } from './utils/stepFilter.js'
import { createLogger, truncate } from './utils/logger.js'
import { exportChatToHtml } from './utils/exportChat.js'
import { parseEnvelope } from './utils/parseEnvelope.js'
import {
  isNotificationSupported,
  getPermissionState,
  requestPermission,
  showTaskNotification,
} from './services/notificationService.js'
import ChatMessage from './components/ChatMessage.jsx'
import ChatInput from './components/ChatInput.jsx'
import StatusIndicator from './components/StatusIndicator.jsx'
import ThinkingSteps from './components/ThinkingSteps.jsx'
import DebugPanel from './components/DebugPanel.jsx'
import WelcomeBanner from './components/WelcomeBanner.jsx'
import ShellBar from './components/ShellBar.jsx'
import { connectObserver } from './services/observerClient.js'

export default function App() {
  const [messages, setMessages] = useState([])
  const [contextId, setContextId] = useState(null)
  const [taskId, setTaskId] = useState(null)
  const [loading, setLoading] = useState(false)
  const [agentState, setAgentState] = useState(null)
  const [agentName, setAgentName] = useState(null)
  const [connected, setConnected] = useState(false)
  const [connectionError, setConnectionError] = useState(null)
  const [liveThinkingSteps, setLiveThinkingSteps] = useState([])
  const [debugPanelOpen, setDebugPanelOpen] = useState(true)
  const [env, setEnv] = useState('local')
  const [notifPermission, setNotifPermission] = useState(getPermissionState())
  const [observerEnabled, setObserverEnabled] = useState(
    () => localStorage.getItem('observer-enabled') === 'true'
  )
  const messagesEndRef = useRef(null)
  const messagesContainerRef = useRef(null)
  const observerRef = useRef(null)
  const log = createLogger('app')

  async function handleNotificationToggle() {
    const result = await requestPermission()
    setNotifPermission(result)
  }

  function handleEnvSwitch(newEnv) {
    setEnv(newEnv)
    setRoutePrefix(newEnv === 'remote' ? '/remote' : '')
    setConnected(false)
    setConnectionError(null)
    setMessages([])
    setContextId(null)
    setTaskId(null)
    setAgentState(null)
    setLiveThinkingSteps([])
  }

  useEffect(() => {
    setRoutePrefix(env === 'remote' ? '/remote' : '')
    fetchAgentCard()
      .then((card) => {
        setAgentName(card.name || 'Agent')
        setConnected(true)
        log.info('connection.ok', { name: card.name, env })
      })
      .catch(() => {
        const target = env === 'remote' ? 'remote service' : 'localhost:5000'
        setConnectionError(`Cannot reach A2A service at ${target}`)
        setConnected(false)
        log.error('connection.failed', { error: 'Cannot reach A2A service', env })
      })
  }, [env])

  useEffect(() => {
    const container = messagesContainerRef.current
    if (container) {
      requestAnimationFrame(() => {
        container.scrollTop = container.scrollHeight
      })
    }
  }, [messages, liveThinkingSteps])

  function handleObserverToggle() {
    setObserverEnabled((prev) => {
      const next = !prev
      localStorage.setItem('observer-enabled', String(next))
      return next
    })
  }

  useEffect(() => {
    if (!observerEnabled || !connected) {
      if (observerRef.current) {
        observerRef.current.disconnect()
        observerRef.current = null
      }
      return
    }
    const handle = connectObserver((event) => {
      const sender = event.sender || 'External Agent'
      const msg = {
        id: generateId(),
        role: event.event_type === 'external-request' ? 'external-request' : 'external-response',
        text: event.text,
        sender,
        externalContextId: event.context_id,
        state: event.event_type === 'external-response' ? 'completed' : null,
        timestamp: event.timestamp || new Date().toISOString(),
      }
      setMessages((prev) => [...prev, msg])
    })
    observerRef.current = handle
    return () => {
      handle.disconnect()
      observerRef.current = null
    }
  }, [observerEnabled, connected, env])

  async function handleSend(text) {
    const userMsg = { id: generateId(), role: 'user', text, state: null, timestamp: new Date().toISOString() }
    setMessages((prev) => [...prev, userMsg])
    setLoading(true)
    setAgentState('working')
    setLiveThinkingSteps([])
    log.info('request.sent', { text: truncate(text, 200) })

    const thinkingSteps = []
    let artifactText = ''

    try {
      let finalEvent = null

      for await (const event of sendStreamingMessage(text, contextId, taskId)) {
        setContextId(event.contextId ?? contextId)
        setTaskId(event.taskId ?? taskId)
        setAgentState(event.state)

        if (event.isArtifact && event.text) {
          artifactText += (artifactText ? '\n' : '') + event.text
        } else if (!event.isFinal && event.text) {
          const lastText = thinkingSteps.length > 0
            ? thinkingSteps[thinkingSteps.length - 1].text
            : undefined
          const filtered = filterThinkingStep(event.text, lastText)
          if (filtered) {
            const step = { id: generateId(), text: filtered }
            thinkingSteps.push(step)
            setLiveThinkingSteps([...thinkingSteps])
          }
        }

        if (event.isFinal) {
          finalEvent = event
          showTaskNotification(event.state, event.text)
        }
      }

      if (finalEvent) {
        const responseText = finalEvent.text || artifactText || 'No response content.'
        const envelope = parseEnvelope(responseText)
        const agentMsg = {
          id: generateId(),
          role: 'agent',
          text: envelope.message,
          state: finalEvent.state,
          thinkingSteps: thinkingSteps.length > 0 ? [...thinkingSteps] : undefined,
          timestamp: new Date().toISOString(),
        }
        setMessages((prev) => [...prev, agentMsg])
        log.info('request.completed', { state: finalEvent.state, textLength: responseText.length })
      } else if (artifactText) {
        const agentMsg = {
          id: generateId(),
          role: 'agent',
          text: artifactText,
          state: 'completed',
          thinkingSteps: thinkingSteps.length > 0 ? [...thinkingSteps] : undefined,
          timestamp: new Date().toISOString(),
        }
        setMessages((prev) => [...prev, agentMsg])
      } else {
        throw new Error('No final event received from stream')
      }
    } catch (err) {
      log.warn('request.failed', { error: err.message, fallback: 'non-streaming' })
      try {
        const raw = await sendMessage(text, contextId, taskId)
        const parsed = extractResponse(raw)

        setContextId(parsed.contextId ?? contextId)
        setTaskId(parsed.taskId ?? taskId)
        setAgentState(parsed.state)

        const agentMsg = {
          id: generateId(),
          role: 'agent',
          text: parsed.text,
          state: parsed.state,
          timestamp: new Date().toISOString(),
        }
        setMessages((prev) => [...prev, agentMsg])
      } catch (fallbackErr) {
        setAgentState('failed')
        log.error('request.failed', { error: fallbackErr.message })
        const errorMsg = {
          id: generateId(),
          role: 'agent',
          text: `**Connection error:** ${fallbackErr.message}`,
          state: 'failed',
          timestamp: new Date().toISOString(),
        }
        setMessages((prev) => [...prev, errorMsg])
      }
    } finally {
      setLoading(false)
      setLiveThinkingSteps([])
    }
  }

  function handleNewConversation() {
    setMessages([])
    setContextId(null)
    setTaskId(null)
    setAgentState(null)
    setLiveThinkingSteps([])
  }

  function handleExport() {
    if (messagesContainerRef.current) {
      exportChatToHtml(messagesContainerRef.current, agentName || 'Treasury Agent')
    }
  }

  function formatDateSeparator(isoString) {
    const date = new Date(isoString)
    const today = new Date()
    const isToday = date.toDateString() === today.toDateString()
    const label = isToday ? 'Today' : date.toLocaleDateString([], { month: 'short', day: 'numeric' })
    const time = date.toLocaleTimeString([], { hour: 'numeric', minute: '2-digit' })
    return { label, time }
  }

  const panelTitle = messages.length > 0 ? 'New Conversation' : 'Joule'

  return (
    <div className="app-shell">
      <div className="app">
        <ShellBar env={env} onEnvSwitch={handleEnvSwitch} />

        <div className="panel">
          <header className="panel-header">
            <div className="panel-header-left">
              <button className="panel-icon-btn" aria-label="Menu" onClick={handleNewConversation}>
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#1d2d3e" strokeWidth="1.2" strokeLinecap="round">
                  <rect x="2" y="3" width="12" height="10" rx="1" />
                  <line x1="6" y1="3" x2="6" y2="13" />
                </svg>
              </button>
              <span className="panel-title">{panelTitle}</span>
            </div>
            <div className="panel-header-right">
              {isNotificationSupported() && (
                <button
                  className={`panel-icon-btn ${notifPermission === 'granted' ? 'active' : ''}`}
                  aria-label="Toggle notifications"
                  onClick={handleNotificationToggle}
                  title={notifPermission === 'granted' ? 'Notifications enabled' : 'Enable notifications'}
                >
                  <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
                    <path d="M12 5.5a4 4 0 0 0-8 0c0 4.5-2 6-2 6h12s-2-1.5-2-6" />
                    <path d="M9.15 13a1.5 1.5 0 0 1-2.3 0" />
                  </svg>
                </button>
              )}
              <button
                className={`panel-icon-btn ${observerEnabled ? 'active' : ''}`}
                aria-label="Toggle A2A Observer"
                onClick={handleObserverToggle}
                title={observerEnabled ? 'Observer mode on' : 'Observer mode off'}
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M1 8s3-5.5 7-5.5S15 8 15 8s-3 5.5-7 5.5S1 8 1 8z" />
                  <circle cx="8" cy="8" r="2" />
                </svg>
              </button>
              <button
                className="panel-icon-btn"
                aria-label="Export"
                onClick={handleExport}
                disabled={messages.length === 0}
              >
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
                  <path d="M2 10v3a1 1 0 0 0 1 1h10a1 1 0 0 0 1-1v-3" />
                  <polyline points="8 2 8 10" />
                  <polyline points="5 7 8 10 11 7" />
                </svg>
              </button>
              <button className="panel-icon-btn" aria-label="Fullscreen">
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
                  <polyline points="2 6 2 2 6 2" />
                  <polyline points="14 10 14 14 10 14" />
                  <polyline points="14 6 14 2 10 2" />
                  <polyline points="2 10 2 14 6 14" />
                </svg>
              </button>
              <button className="panel-icon-btn" aria-label="Close">
                <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
                  <line x1="4" y1="4" x2="12" y2="12" />
                  <line x1="12" y1="4" x2="4" y2="12" />
                </svg>
              </button>
            </div>
          </header>

          {connectionError && (
            <div className="connection-error">{connectionError}</div>
          )}

          <main className="messages-container" ref={messagesContainerRef}>
            {messages.length === 0 && !loading && (
              <WelcomeBanner />
            )}
            <div className="messages-content">
              {messages.map((msg, idx) => (
                <React.Fragment key={msg.id}>
                  {idx === 0 && msg.timestamp && (
                    <div className="date-separator">
                      <span className="date-separator-text">
                        <strong>{formatDateSeparator(msg.timestamp).label}</strong>
                        {' '}{formatDateSeparator(msg.timestamp).time}
                      </span>
                    </div>
                  )}
                  <ChatMessage
                    role={msg.role}
                    text={msg.text}
                    state={msg.state}
                    thinkingSteps={msg.thinkingSteps}
                    timestamp={msg.timestamp}
                    sender={msg.sender}
                    externalContextId={msg.externalContextId}
                  />
                </React.Fragment>
              ))}
              {loading && liveThinkingSteps.length > 0 && (
                <ThinkingSteps steps={liveThinkingSteps} isThinking={true} />
              )}
              <div ref={messagesEndRef} />
            </div>
          </main>

          <footer className="app-footer">
            <StatusIndicator state={loading ? 'working' : agentState} />
            <ChatInput
              onSend={handleSend}
              disabled={loading || !!connectionError}
              placeholder={agentState === 'input-required'
                ? 'Agent needs more info — respond here...'
                : undefined}
            />
          </footer>
        </div>
      </div>
      <DebugPanel isOpen={debugPanelOpen} onClose={() => setDebugPanelOpen(false)} />
    </div>
  )
}
