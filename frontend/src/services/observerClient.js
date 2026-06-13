import { getRoutePrefix } from './a2aClient.js'
import { createLogger } from '../utils/logger.js'

const log = createLogger('observer')

export function connectObserver(onEvent, onError) {
  const prefix = getRoutePrefix()
  const url = `${prefix}/observer/events`
  log.info('observer.connecting', { url })

  const source = new EventSource(url)

  source.addEventListener('observer', (e) => {
    try {
      const data = JSON.parse(e.data)
      log.debug('observer.event', { type: data.event_type, sender: data.sender })
      onEvent(data)
    } catch (err) {
      log.warn('observer.parse_error', { error: err.message })
    }
  })

  source.onerror = (err) => {
    log.warn('observer.error', { readyState: source.readyState })
    onError?.(err)
  }

  source.onopen = () => {
    log.info('observer.connected')
  }

  return {
    disconnect() {
      log.info('observer.disconnecting')
      source.close()
    },
    get readyState() {
      return source.readyState
    },
  }
}
