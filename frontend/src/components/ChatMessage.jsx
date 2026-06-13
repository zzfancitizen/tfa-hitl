import { useState } from 'react'
import Markdown from 'react-markdown'
import remarkGfm from 'remark-gfm'
import remarkMath from 'remark-math'
import rehypeKatex from 'rehype-katex'
import 'katex/dist/katex.min.css'
import ThinkingSteps from './ThinkingSteps.jsx'
import { splitMessageParts } from '../utils/svgSanitizer.js'
import ErrorCard from './ErrorCard.jsx'

function CopyButton({ text }) {
  const [copied, setCopied] = useState(false)

  const handleClick = () => {
    navigator.clipboard.writeText(text).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1500)
    })
  }

  return (
    <button
      className={`copy-button ${copied ? 'copied' : ''}`}
      aria-label="Copy to clipboard"
      onClick={handleClick}
    >
      {copied ? (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M20 6 9 17l-5-5" />
        </svg>
      ) : (
        <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <rect x="9" y="2" width="6" height="4" rx="1" />
          <path d="M4 6h16v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6Z" />
          <path d="M8 2h8a1 1 0 0 1 1 1v1H7V3a1 1 0 0 1 1-1Z" />
        </svg>
      )}
    </button>
  )
}

function AgentContent({ text }) {
  const parts = splitMessageParts(text)
  return parts.map((part, i) =>
    part.type === 'svg' ? (
      <div
        key={i}
        className="svg-chart-container"
        dangerouslySetInnerHTML={{ __html: part.content }}
      />
    ) : (
      <Markdown key={i} remarkPlugins={[remarkGfm, remarkMath]} rehypePlugins={[rehypeKatex]}>{part.content}</Markdown>
    )
  )
}

function formatTimestamp(isoString) {
  const date = new Date(isoString)
  return date.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
}

export default function ChatMessage({ role, text, state, thinkingSteps, timestamp, sender, externalContextId }) {
  const isUser = role === 'user'
  const isExternalRequest = role === 'external-request'
  const isExternalResponse = role === 'external-response'
  const isExternal = isExternalRequest || isExternalResponse
  const isAgent = !isUser && !isExternal

  let roleClass = 'agent'
  if (isUser) roleClass = 'user'
  else if (isExternalResponse) roleClass = 'external external-response'
  else if (isExternalRequest) roleClass = 'external'

  let label = isUser ? 'You' : 'Agent'
  if (isExternalRequest) label = sender || 'External Agent'
  if (isExternalResponse) label = `Response to ${sender || 'External Agent'}`

  let stateClass = ''
  if (state === 'input-required') stateClass = 'state-input-required'
  else if (state === 'failed') stateClass = 'state-failed'

  return (
    <div className={`chat-message ${roleClass} ${stateClass}`}>
      <div className="message-label">{label}</div>
      {timestamp && (
        <div className="message-timestamp">{formatTimestamp(timestamp)}</div>
      )}
      {isAgent && thinkingSteps && thinkingSteps.length > 0 && (
        <ThinkingSteps steps={thinkingSteps} isThinking={false} />
      )}
      <div className="message-bubble">
        {isUser ? (
          <p>{text}</p>
        ) : (
          <AgentContent text={text} />
        )}
      </div>
      {(isAgent || isExternalResponse) && <CopyButton text={text} />}
      {isExternal && externalContextId && (
        <div className="external-context-badge">
          ctx: {externalContextId.slice(0, 12)}
        </div>
      )}
      {state === 'input-required' && (
        <div className="state-badge input-required-badge">Needs your input</div>
      )}
      {state === 'failed' && <ErrorCard />}
    </div>
  )
}
