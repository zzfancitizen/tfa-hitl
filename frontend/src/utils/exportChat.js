function collectStylesheetRules() {
  const rules = []
  for (const sheet of document.styleSheets) {
    try {
      for (const rule of sheet.cssRules) {
        rules.push(rule.cssText)
      }
    } catch {
      // cross-origin stylesheet — skip silently
    }
  }
  return rules.join('\n')
}

function cleanClone(clone) {
  for (const btn of clone.querySelectorAll('.copy-button')) {
    btn.remove()
  }
  for (const el of clone.querySelectorAll('.thinking-steps-list.collapsed')) {
    el.classList.remove('collapsed')
  }
  for (const el of clone.querySelectorAll('.thinking-steps-chevron')) {
    el.textContent = '\u25BC'
  }
}

function buildHtmlDocument(innerHtml, css, agentName) {
  const timestamp = new Date().toLocaleString()
  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>${agentName} — Chat Export</title>
<style>
${css}
</style>
<style>
  /* Export overrides */
  body {
    height: auto;
    overflow: auto;
    background: #fafafa;
  }
  #root, .app-shell, .app {
    height: auto;
    overflow: visible;
  }
  .export-wrapper {
    max-width: 820px;
    margin: 0 auto;
    background: #ffffff;
    padding: 24px;
    min-height: 100vh;
  }
  .export-header {
    text-align: center;
    padding: 16px 0 24px;
    border-bottom: 1px solid #dedede;
    margin-bottom: 24px;
  }
  .export-header h1 {
    font-size: 18px;
    font-weight: 600;
    color: #171717;
    margin-bottom: 4px;
  }
  .export-header p {
    font-size: 12px;
    color: #707070;
  }
  .messages-container {
    overflow: visible;
    flex: none;
    height: auto;
  }
  .thinking-steps-list {
    max-height: none !important;
    opacity: 1 !important;
  }
  @media print {
    body { background: white; }
    .export-wrapper { box-shadow: none; padding: 12px; }
  }
</style>
</head>
<body>
<div class="export-wrapper">
  <div class="export-header">
    <h1>${agentName}</h1>
    <p>Exported ${timestamp}</p>
  </div>
  <div class="messages-container">
    ${innerHtml}
  </div>
</div>
</body>
</html>`
}

function triggerDownload(html) {
  const now = new Date()
  const pad = (n) => String(n).padStart(2, '0')
  const filename = `chat-export-${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}-${pad(now.getHours())}${pad(now.getMinutes())}${pad(now.getSeconds())}.html`

  const blob = new Blob([html], { type: 'text/html;charset=utf-8' })
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  document.body.removeChild(a)
  URL.revokeObjectURL(url)
}

export function exportChatToHtml(messagesContainerEl, agentName = 'Treasury Agent') {
  const clone = messagesContainerEl.cloneNode(true)
  cleanClone(clone)

  const css = collectStylesheetRules()
  const html = buildHtmlDocument(clone.innerHTML, css, agentName)
  triggerDownload(html)
}
