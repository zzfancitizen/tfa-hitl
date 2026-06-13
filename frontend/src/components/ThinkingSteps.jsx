import { useState } from 'react'

export default function ThinkingSteps({ steps, isThinking }) {
  const [manualExpand, setManualExpand] = useState(null)

  if (!steps || steps.length === 0) return null

  const isExpanded = manualExpand !== null ? manualExpand : isThinking

  function toggleExpand() {
    setManualExpand((prev) => (prev !== null ? !prev : !isThinking))
  }

  const lastStep = steps[steps.length - 1]

  return (
    <div className="status-card">
      {isThinking && (
        <div className="status-card-progress">
          <div className="status-card-progress-bar">
            <div className="status-card-progress-shimmer" />
          </div>
        </div>
      )}
      <div className="status-card-content">
        {isExpanded ? (
          <div className="status-card-steps">
            {steps.map((step, index) => {
              const isLast = index === steps.length - 1
              const isActive = isLast && isThinking
              return (
                <div
                  key={step.id}
                  className={`status-card-step ${isActive ? 'active' : ''}`}
                >
                  {isActive && <span className="dot-animation"><span /><span /><span /></span>}
                  {!isActive && <span className="step-check">✓</span>}
                  <span className="step-text">{step.text}</span>
                </div>
              )
            })}
          </div>
        ) : (
          <div className={`status-card-step ${isThinking ? 'active' : ''}`}>
            {isThinking && <span className="dot-animation"><span /><span /><span /></span>}
            {!isThinking && <span className="step-check">✓</span>}
            <span className="step-text">{lastStep.text}</span>
          </div>
        )}
      </div>
      <button className="status-card-toggle" onClick={toggleExpand} aria-label={isExpanded ? 'Collapse' : 'Expand'}>
        <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#556b82" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round">
          {isExpanded ? (
            <polyline points="4 10 8 6 12 10" />
          ) : (
            <polyline points="4 6 8 10 12 6" />
          )}
        </svg>
      </button>
    </div>
  )
}
