const MAX_BODY_LENGTH = 200

const STATE_TITLES = {
  completed: 'Task completed',
  failed: 'Task failed',
  'input-required': 'Agent needs input',
}

export function isNotificationSupported() {
  return typeof Notification !== 'undefined' && Notification !== null
}

export function getPermissionState() {
  if (!isNotificationSupported()) return 'default'
  return Notification.permission
}

export async function requestPermission() {
  if (!isNotificationSupported()) return 'default'
  return Notification.requestPermission()
}

export function showTaskNotification(state, text) {
  if (!isNotificationSupported()) return
  if (Notification.permission !== 'granted') return
  if (!document.hidden) return

  const title = STATE_TITLES[state] || `Task ${state}`
  const body = text && text.length > MAX_BODY_LENGTH
    ? text.slice(0, MAX_BODY_LENGTH - 1) + '\u2026'
    : text || ''

  const notification = new Notification(title, { body })
  notification.onclick = () => {
    window.focus()
  }
}
