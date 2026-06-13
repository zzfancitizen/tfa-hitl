export default function StatusIndicator({ state }) {
  if (!state || state === 'completed') return null

  const config = {
    working: { icon: '●', text: 'Agent is thinking...', className: 'status-working' },
    submitted: { icon: '●', text: 'Request submitted...', className: 'status-working' },
    'input-required': {
      icon: '◆',
      text: 'Agent needs more information',
      className: 'status-input-required',
    },
    failed: { icon: '✕', text: 'An error occurred', className: 'status-failed' },
  }

  const { icon, text, className } = config[state] || {
    icon: '●',
    text: state,
    className: 'status-working',
  }

  return (
    <div className={`status-indicator ${className}`}>
      <span className="status-icon">{icon}</span>
      <span className="status-text">{text}</span>
    </div>
  )
}
