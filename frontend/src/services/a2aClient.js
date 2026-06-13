import { generateId } from '../utils/ids.js'
import { createLogger, truncate } from '../utils/logger.js'

const log = createLogger('a2a')
let rpcIdCounter = 0

let _prefix = ''

export function setRoutePrefix(prefix) {
  _prefix = prefix
  log.info('routePrefix.changed', { prefix: _prefix || '(local)' })
}

export function getRoutePrefix() {
  return _prefix
}

export async function sendMessage(text, contextId, taskId) {
  rpcIdCounter += 1

  const message = {
    role: 'user',
    parts: [{ kind: 'text', text }],
    messageId: generateId(),
  }

  if (contextId) {
    message.contextId = contextId
  }
  if (taskId) {
    message.taskId = taskId
  }

  const body = {
    jsonrpc: '2.0',
    id: rpcIdCounter,
    method: 'message/send',
    params: { message },
  }

  const response = await fetch(`${_prefix}/a2a`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-A2A-Source': 'ui' },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`)
  }

  return response.json()
}

export async function fetchAgentCard() {
  const response = await fetch(`${_prefix}/.well-known/agent-card.json`)
  if (!response.ok) {
    const fallback = await fetch(`${_prefix}/.well-known/agent.json`)
    if (!fallback.ok) {
      throw new Error('Failed to fetch agent card')
    }
    return fallback.json()
  }
  return response.json()
}

function extractTextParts(parts) {
  if (!Array.isArray(parts)) return ''
  return parts
    .filter((p) => p.kind === 'text')
    .map((p) => p.text)
    .join('\n')
}

export function extractResponse(jsonRpcResponse) {
  if (jsonRpcResponse.error) {
    return {
      taskId: null,
      contextId: null,
      state: 'failed',
      text: jsonRpcResponse.error.message || 'Unknown JSON-RPC error',
      isInputRequired: false,
    }
  }

  const result = jsonRpcResponse.result
  if (!result) {
    return {
      taskId: null,
      contextId: null,
      state: 'failed',
      text: 'Empty response from server',
      isInputRequired: false,
    }
  }

  // Result can be a Task or a Message
  if (result.kind === 'message') {
    return {
      taskId: null,
      contextId: null,
      state: 'completed',
      text: extractTextParts(result.parts),
      isInputRequired: false,
    }
  }

  // Task response
  const taskId = result.id || null
  const contextId = result.contextId || null
  const state = result.status?.state || 'unknown'
  const isInputRequired = state === 'input-required'

  // Extract text: artifacts for completed, status.message for working/input-required
  let text = ''

  if (result.artifacts && result.artifacts.length > 0) {
    text = result.artifacts
      .flatMap((a) => a.parts || [])
      .filter((p) => p.kind === 'text')
      .map((p) => p.text)
      .join('\n')
  }

  if (!text && result.status?.message?.parts) {
    text = extractTextParts(result.status.message.parts)
  }

  if (!text) {
    text = state === 'failed' ? 'Agent encountered an error.' : 'No response content.'
  }

  return { taskId, contextId, state, text, isInputRequired }
}

const FINAL_STATES = new Set(['completed', 'input-required', 'failed', 'canceled'])

export function parseStreamEvent(jsonRpcEvent) {
  const result = jsonRpcEvent.result
  if (!result) {
    return { taskId: null, contextId: null, state: 'failed', text: 'Empty event', isFinal: true }
  }

  const kind = result.kind || null
  const taskId = result.id || result.task_id || null
  const contextId = result.contextId || result.context_id || null

  let state = 'unknown'
  let isFinal = false
  let text = ''

  if (kind === 'artifact-update') {
    // TaskArtifactUpdateEvent — singular artifact with parts
    if (result.artifact && result.artifact.parts) {
      text = extractTextParts(result.artifact.parts)
    }
    return { taskId, contextId, state: 'working', text, isFinal: false, isArtifact: true }
  }

  if (kind === 'status-update') {
    state = result.status?.state || 'unknown'
    isFinal = result.final === true || FINAL_STATES.has(state)
    if (result.status?.message?.parts) {
      text = extractTextParts(result.status.message.parts)
    }
    if (!text) {
      text = state === 'failed' ? 'Agent encountered an error.' : ''
    }
    return { taskId, contextId, state, text, isFinal, isArtifact: false }
  }

  // Legacy Task-style response (non-streaming or older A2A versions)
  state = result.status?.state || 'unknown'
  isFinal = FINAL_STATES.has(state)

  if (result.artifacts && result.artifacts.length > 0) {
    text = result.artifacts
      .flatMap((a) => a.parts || [])
      .filter((p) => p.kind === 'text')
      .map((p) => p.text)
      .join('\n')
  }

  if (!text && result.status?.message?.parts) {
    text = extractTextParts(result.status.message.parts)
  }

  if (!text) {
    text = state === 'failed' ? 'Agent encountered an error.' : ''
  }

  return { taskId, contextId, state, text, isFinal }
}

export async function* sendStreamingMessage(text, contextId, taskId) {
  rpcIdCounter += 1
  log.info('request.sent', { text: truncate(text, 200), contextId, taskId })

  const message = {
    role: 'user',
    parts: [{ kind: 'text', text }],
    messageId: generateId(),
  }

  if (contextId) {
    message.contextId = contextId
  }
  if (taskId) {
    message.taskId = taskId
  }

  const body = {
    jsonrpc: '2.0',
    id: rpcIdCounter,
    method: 'message/stream',
    params: { message },
  }

  const response = await fetch(`${_prefix}/a2a`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json', 'X-A2A-Source': 'ui' },
    body: JSON.stringify(body),
  })

  if (!response.ok) {
    throw new Error(`HTTP ${response.status}: ${response.statusText}`)
  }

  log.info('sse.connected', { contextId, taskId })

  const reader = response.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''

  try {
    while (true) {
      const { done, value } = await reader.read()
      if (done) break

      buffer += decoder.decode(value, { stream: true })
      const lines = buffer.split('\n')
      buffer = lines.pop() || ''

      for (const line of lines) {
        const trimmed = line.trim()
        if (!trimmed || trimmed.startsWith(':')) continue

        if (trimmed.startsWith('data: ')) {
          const json = trimmed.slice(6).trim()
          if (!json || json === '[DONE]') continue
          try {
            const parsed = JSON.parse(json)
            const event = parseStreamEvent(parsed)
            log.debug('sse.event', { state: event.state, taskId: event.taskId, isArtifact: event.isArtifact, textLength: event.text?.length })
            yield event
          } catch (e) {
            log.warn('sse.error', { error: e.message, data: truncate(json, 100) })
          }
        }
      }
    }

    // Process any remaining buffer content
    if (buffer.trim()) {
      const trimmed = buffer.trim()
      if (trimmed.startsWith('data: ')) {
        const json = trimmed.slice(6).trim()
        if (json && json !== '[DONE]') {
          try {
            const parsed = JSON.parse(json)
            const event = parseStreamEvent(parsed)
            log.debug('sse.event', { state: event.state, taskId: event.taskId, isArtifact: event.isArtifact, textLength: event.text?.length })
            yield event
          } catch (e) {
            log.warn('sse.error', { error: e.message, data: truncate(json, 100) })
          }
        }
      }
    }
  } finally {
    log.info('sse.closed', { contextId, taskId })
    reader.releaseLock()
  }
}
