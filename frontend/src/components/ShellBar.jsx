export default function ShellBar({ env, onEnvSwitch }) {
  return (
    <div className="shell-bar">
      <div className="shell-bar-left">
        <button className="shell-bar-icon-btn" aria-label="Menu">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round">
            <line x1="2" y1="4" x2="14" y2="4" />
            <line x1="2" y1="8" x2="14" y2="8" />
            <line x1="2" y1="12" x2="14" y2="12" />
          </svg>
        </button>
        <div className="shell-bar-branding">
          <div className="shell-bar-logo">
            <svg width="42" height="20" viewBox="0 0 42 20" fill="none">
              <rect width="42" height="20" rx="2" fill="#0070f2" />
              <text x="6" y="14.5" fontFamily="72, sans-serif" fontWeight="700" fontSize="10" fill="white">SAP</text>
            </svg>
          </div>
          <span className="shell-bar-product-name">S/4HANA Cloud</span>
        </div>
        <div className="shell-bar-separator" />
        <span className="shell-bar-breadcrumb">My Home</span>
      </div>
      <div className="shell-bar-right">
        <div className="shell-bar-search">
          <span className="shell-bar-search-placeholder">Search</span>
          <button className="shell-bar-search-icon" aria-label="Search">
            <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#556b82" strokeWidth="1.5">
              <circle cx="7" cy="7" r="5" />
              <line x1="10.5" y1="10.5" x2="14" y2="14" />
            </svg>
          </button>
        </div>
        <div className="env-switch">
          <button
            className={`env-switch-option ${env === 'local' ? 'active' : ''}`}
            onClick={() => onEnvSwitch('local')}
          >
            Local
          </button>
          <button
            className={`env-switch-option ${env === 'remote' ? 'active' : ''}`}
            onClick={() => onEnvSwitch('remote')}
          >
            Remote
          </button>
        </div>
        <button className="shell-bar-icon-btn joule-shell-icon" aria-label="Joule">
          <svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 56 56" fill="none">
            <mask id="mask0_shell" maskUnits="userSpaceOnUse" x="1" y="0" width="54" height="53" style={{ maskType: 'alpha' }}>
              <path d="M41.1472 0H14.8528C13.3482 0 11.9431 0.751953 11.1085 2.00385L1.76606 16.0176C0.707739 17.6051 0.765539 19.6874 1.91029 21.2137L24.4 51.2C26.2 53.6 29.8 53.6 31.6 51.2L54.0897 21.2137C55.2345 19.6874 55.2923 17.6051 54.2339 16.0176L44.8915 2.00385C44.0569 0.751955 42.6518 0 41.1472 0Z" fill="white" />
              <path d="M41.1472 0H14.8528C13.3482 0 11.9431 0.751953 11.1085 2.00385L1.76606 16.0176C0.707739 17.6051 0.765539 19.6874 1.91029 21.2137L24.4 51.2C26.2 53.6 29.8 53.6 31.6 51.2L54.0897 21.2137C55.2345 19.6874 55.2923 17.6051 54.2339 16.0176L44.8915 2.00385C44.0569 0.751955 42.6518 0 41.1472 0Z" fill="black" fillOpacity="0.2" />
            </mask>
            <g mask="url(#mask0_shell)">
              <path d="M38.3719 18.6666H17.6313L28.0013 56L38.3719 18.6666Z" fill="url(#paint0_shell)" />
              <path d="M0 18.6666L28 56L17.63 18.6666H0Z" fill="url(#paint1_shell)" />
              <path d="M56 18.6666L28 56L38.37 18.6666H56Z" fill="url(#paint2_shell)" />
              <path d="M12.4434 0L17.6287 18.6667H38.3694L43.5545 0H12.4434Z" fill="url(#paint3_shell)" />
              <path d="M0 18.6667H17.63L12.4444 0L0 18.6667Z" fill="url(#paint4_shell)" />
              <path d="M56 18.6667H38.37L43.5556 0L56 18.6667Z" fill="url(#paint5_shell)" />
              <path d="M39.8651 10.4953C39.6922 9.80339 39.0705 9.31799 38.3573 9.31799C37.6441 9.31799 37.0224 9.80339 36.8494 10.4953L36.6522 11.2841C35.9562 14.0684 33.7821 16.2424 30.9978 16.9385L30.209 17.1357C29.5171 17.3087 29.0317 17.9303 29.0317 18.6435C29.0317 19.3567 29.5171 19.9784 30.209 20.1514L30.9978 20.3486C33.7821 21.0447 35.9562 23.2187 36.6522 26.003L36.8494 26.7918C37.0224 27.4837 37.6441 27.9691 38.3573 27.9691C39.0705 27.9691 39.6922 27.4837 39.8651 26.7918L40.0623 26.003C40.7584 23.2187 42.9324 21.0447 45.7168 20.3486L46.5056 20.1514C47.1975 19.9784 47.6828 19.3567 47.6828 18.6435C47.6828 17.9303 47.1975 17.3087 46.5056 17.1357L45.7168 16.9385C42.9324 16.2424 40.7584 14.0684 40.0623 11.2841L39.8651 10.4953Z" fill="white" />
            </g>
            <defs>
              <linearGradient id="paint0_shell" x1="22.1213" y1="43.4622" x2="45.5883" y2="28.8703" gradientUnits="userSpaceOnUse">
                <stop offset="0.0785293" stopColor="#4013E3" />
                <stop offset="1" stopColor="#F090EB" />
              </linearGradient>
              <linearGradient id="paint1_shell" x1="22.4622" y1="29.4933" x2="9.83111" y2="35.4044" gradientUnits="userSpaceOnUse">
                <stop stopColor="#5739F5" />
                <stop offset="1" stopColor="#2815A6" />
              </linearGradient>
              <linearGradient id="paint2_shell" x1="39.3244" y1="16.2711" x2="48.7822" y2="37.3333" gradientUnits="userSpaceOnUse">
                <stop stopColor="#F3B2E9" />
                <stop offset="1" stopColor="#4013E3" />
              </linearGradient>
              <linearGradient id="paint3_shell" x1="39.3234" y1="24.36" x2="14.5278" y2="6.90667" gradientUnits="userSpaceOnUse">
                <stop stopColor="#F3B2E9" />
                <stop offset="0.995192" stopColor="#4013E3" />
              </linearGradient>
              <linearGradient id="paint4_shell" x1="16.6133" y1="16.1778" x2="-1.15111" y2="10.7022" gradientUnits="userSpaceOnUse">
                <stop stopColor="#5739F5" />
                <stop offset="1" stopColor="#2815A6" />
              </linearGradient>
              <linearGradient id="paint5_shell" x1="63.9333" y1="3.79556" x2="43.142" y2="24.1936" gradientUnits="userSpaceOnUse">
                <stop stopColor="#735AF6" />
                <stop offset="1" stopColor="#F090EB" />
              </linearGradient>
            </defs>
          </svg>
        </button>
        <button className="shell-bar-icon-btn" aria-label="Notifications">
          <svg width="16" height="16" viewBox="0 0 16 16" fill="none" stroke="#1d2d3e" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round">
            <path d="M12 5.5a4 4 0 0 0-8 0c0 4.5-2 6-2 6h12s-2-1.5-2-6" />
            <path d="M9.15 13a1.5 1.5 0 0 1-2.3 0" />
          </svg>
        </button>
        <div className="shell-bar-avatar">AZ</div>
      </div>
    </div>
  )
}
