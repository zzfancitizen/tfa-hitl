export default function ErrorCard({ badgeCount }) {
  return (
    <div className="error-card">
      {badgeCount && <div className="error-card-badge">{badgeCount}</div>}
      <div className="error-card-illustration">
        <svg width="120" height="100" viewBox="0 0 120 100" fill="none">
          <circle cx="60" cy="55" r="40" fill="#e8f0fe" opacity="0.6" />
          <rect x="30" y="35" width="60" height="40" rx="4" fill="#a0b4d0" />
          <rect x="33" y="38" width="54" height="30" rx="2" fill="#c8d8ec" />
          <rect x="50" y="75" width="20" height="3" rx="1.5" fill="#a0b4d0" />
          <rect x="44" y="78" width="32" height="2" rx="1" fill="#b8c8dc" />
          <circle cx="75" cy="58" r="12" fill="#ff5252" opacity="0.9" />
          <line x1="70" y1="53" x2="80" y2="63" stroke="white" strokeWidth="2.5" strokeLinecap="round" />
          <line x1="80" y1="53" x2="70" y2="63" stroke="white" strokeWidth="2.5" strokeLinecap="round" />
          <rect x="20" y="42" width="12" height="16" rx="2" fill="#b8c8dc" opacity="0.5" />
          <rect x="22" y="44" width="8" height="8" rx="1" fill="#a0b4d0" opacity="0.4" />
          <rect x="88" y="42" width="12" height="16" rx="2" fill="#b8c8dc" opacity="0.5" />
          <rect x="90" y="44" width="8" height="8" rx="1" fill="#a0b4d0" opacity="0.4" />
        </svg>
      </div>
      <div className="error-card-title">Processing Error</div>
      <div className="error-card-subtitle">An error has occurred</div>
    </div>
  )
}
