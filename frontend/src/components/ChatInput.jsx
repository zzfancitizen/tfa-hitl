import { useState, useRef, useEffect } from 'react'

export default function ChatInput({ onSend, disabled, placeholder }) {
  const [text, setText] = useState('')
  const textareaRef = useRef(null)

  useEffect(() => {
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto'
      textareaRef.current.style.height =
        Math.min(textareaRef.current.scrollHeight, 120) + 'px'
    }
  }, [text])

  function handleSubmit() {
    const trimmed = text.trim()
    if (!trimmed || disabled) return
    onSend(trimmed)
    setText('')
  }

  function handleKeyDown(e) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      handleSubmit()
    }
  }

  const hasText = text.trim().length > 0

  return (
    <div className="chat-input-wrapper">
      <div className="chat-input-container">
        <div className="chat-input-text-area">
          <textarea
            ref={textareaRef}
            className="chat-input"
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={handleKeyDown}
            placeholder={placeholder || 'Message Joule or use @ to loop in an assistant'}
            disabled={disabled}
            rows={1}
          />
        </div>
        <div className="chat-input-actions">
          <div className="chat-input-actions-left">
            <button className="input-action-btn" aria-label="Add" disabled={disabled}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#5d36ff" strokeWidth="1.5" strokeLinecap="round">
                <line x1="8" y1="3" x2="8" y2="13" />
                <line x1="3" y1="8" x2="13" y2="8" />
              </svg>
            </button>
            <button className="input-action-btn" aria-label="Customize" disabled={disabled}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#5d36ff" strokeWidth="1.5" strokeLinecap="round">
                <line x1="2" y1="4" x2="14" y2="4" />
                <line x1="2" y1="8" x2="14" y2="8" />
                <line x1="2" y1="12" x2="14" y2="12" />
                <circle cx="5" cy="4" r="1.5" fill="#5d36ff" stroke="none" />
                <circle cx="10" cy="8" r="1.5" fill="#5d36ff" stroke="none" />
                <circle cx="7" cy="12" r="1.5" fill="#5d36ff" stroke="none" />
              </svg>
            </button>
            <button className="input-action-btn" aria-label="Mention" disabled={disabled}>
              <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#5d36ff" strokeWidth="1.5" strokeLinecap="round">
                <circle cx="8" cy="8" r="3" />
                <path d="M11 8a3 3 0 0 1-3 3 5 5 0 1 0 5-5v5" />
              </svg>
            </button>
          </div>
          <button
            className={`send-button ${hasText && !disabled ? 'active' : ''}`}
            onClick={handleSubmit}
            disabled={disabled || !hasText}
            aria-label="Send"
          >
            <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M22 2L11 13" />
              <path d="M22 2L15 22L11 13L2 9L22 2Z" />
            </svg>
          </button>
        </div>
      </div>
      <div className="chat-disclaimer">Joule uses AI, verify results.</div>
    </div>
  )
}
