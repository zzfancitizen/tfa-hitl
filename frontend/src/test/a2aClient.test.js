import { describe, it, expect, vi, beforeEach } from 'vitest'
import { extractResponse } from '../services/a2aClient.js'

describe('extractResponse', () => {
  it('returns error for JSON-RPC error response', () => {
    const result = extractResponse({
      error: { code: -32600, message: 'Invalid request' },
    })
    expect(result.state).toBe('failed')
    expect(result.text).toBe('Invalid request')
    expect(result.taskId).toBeNull()
  })

  it('returns error for empty result', () => {
    const result = extractResponse({ result: null })
    expect(result.state).toBe('failed')
    expect(result.text).toBe('Empty response from server')
  })

  it('extracts text from message-kind response', () => {
    const result = extractResponse({
      result: {
        kind: 'message',
        parts: [
          { kind: 'text', text: 'Hello world' },
        ],
      },
    })
    expect(result.state).toBe('completed')
    expect(result.text).toBe('Hello world')
  })

  it('extracts completed task with artifacts', () => {
    const result = extractResponse({
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: { state: 'completed' },
        artifacts: [
          { parts: [{ kind: 'text', text: 'Final answer' }] },
        ],
      },
    })
    expect(result.taskId).toBe('task-1')
    expect(result.contextId).toBe('ctx-1')
    expect(result.state).toBe('completed')
    expect(result.text).toBe('Final answer')
    expect(result.isInputRequired).toBe(false)
  })

  it('extracts input-required task with status message', () => {
    const result = extractResponse({
      result: {
        id: 'task-2',
        contextId: 'ctx-2',
        status: {
          state: 'input-required',
          message: {
            parts: [{ kind: 'text', text: 'Please provide more details' }],
          },
        },
        artifacts: [],
      },
    })
    expect(result.state).toBe('input-required')
    expect(result.text).toBe('Please provide more details')
    expect(result.isInputRequired).toBe(true)
  })

  it('handles failed task', () => {
    const result = extractResponse({
      result: {
        id: 'task-3',
        contextId: 'ctx-3',
        status: { state: 'failed' },
        artifacts: [],
      },
    })
    expect(result.state).toBe('failed')
    expect(result.text).toBe('Agent encountered an error.')
  })
})

describe('sendMessage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('sends correct JSON-RPC payload', async () => {
    const { sendMessage } = await import('../services/a2aClient.js')

    const mockResponse = {
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: { state: 'completed' },
        artifacts: [{ parts: [{ kind: 'text', text: 'ok' }] }],
      },
    }

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(mockResponse),
    }))

    await sendMessage('hello')

    const call = fetch.mock.calls[0]
    expect(call[0]).toBe('/a2a')
    expect(call[1].method).toBe('POST')
    const body = JSON.parse(call[1].body)
    expect(body.jsonrpc).toBe('2.0')
    expect(body.method).toBe('message/send')
    expect(body.params.message.role).toBe('user')
    expect(body.params.message.parts[0].text).toBe('hello')
  })

  it('includes contextId and taskId when provided', async () => {
    const { sendMessage } = await import('../services/a2aClient.js')

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve({ result: {} }),
    }))

    await sendMessage('follow-up', 'ctx-1', 'task-1')

    const body = JSON.parse(fetch.mock.calls[0][1].body)
    expect(body.params.message.contextId).toBe('ctx-1')
    expect(body.params.message.taskId).toBe('task-1')
  })

  it('throws on non-ok response', async () => {
    const { sendMessage } = await import('../services/a2aClient.js')

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      statusText: 'Internal Server Error',
    }))

    await expect(sendMessage('test')).rejects.toThrow('HTTP 500')
  })
})

describe('fetchAgentCard', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('fetches from agent-card.json', async () => {
    const { fetchAgentCard } = await import('../services/a2aClient.js')

    const card = { name: 'Test Agent' }
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      json: () => Promise.resolve(card),
    }))

    const result = await fetchAgentCard()
    expect(result.name).toBe('Test Agent')
    expect(fetch).toHaveBeenCalledWith('/.well-known/agent-card.json')
  })

  it('falls back to agent.json', async () => {
    const { fetchAgentCard } = await import('../services/a2aClient.js')

    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce({ ok: false })
      .mockResolvedValueOnce({
        ok: true,
        json: () => Promise.resolve({ name: 'Fallback Agent' }),
      })
    )

    const result = await fetchAgentCard()
    expect(result.name).toBe('Fallback Agent')
  })
})

describe('parseStreamEvent', () => {
  it('parses a working status event', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: {
          state: 'working',
          message: {
            parts: [{ kind: 'text', text: 'Analyzing your request...' }],
          },
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('working')
    expect(parsed.text).toBe('Analyzing your request...')
    expect(parsed.taskId).toBe('task-1')
    expect(parsed.isFinal).toBe(false)
  })

  it('parses a completed status event with artifacts', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: { state: 'completed' },
        artifacts: [
          { parts: [{ kind: 'text', text: 'Final result' }] },
        ],
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('completed')
    expect(parsed.text).toBe('Final result')
    expect(parsed.isFinal).toBe(true)
  })

  it('marks input-required as final', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: {
          state: 'input-required',
          message: {
            parts: [{ kind: 'text', text: 'Need more info' }],
          },
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('input-required')
    expect(parsed.isFinal).toBe(true)
  })

  it('marks failed as final', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        id: 'task-1',
        contextId: 'ctx-1',
        status: { state: 'failed' },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('failed')
    expect(parsed.isFinal).toBe(true)
  })
})

describe('parseStreamEvent — A2A streaming event types', () => {
  it('parses a status-update working event', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        kind: 'status-update',
        task_id: 'task-1',
        context_id: 'ctx-1',
        final: false,
        status: {
          state: 'working',
          message: {
            role: 'agent',
            parts: [{ kind: 'text', text: 'Analyzing your request...' }],
          },
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('working')
    expect(parsed.text).toBe('Analyzing your request...')
    expect(parsed.taskId).toBe('task-1')
    expect(parsed.contextId).toBe('ctx-1')
    expect(parsed.isFinal).toBe(false)
  })

  it('parses a status-update completed event (final=true)', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        kind: 'status-update',
        task_id: 'task-1',
        context_id: 'ctx-1',
        final: true,
        status: {
          state: 'completed',
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('completed')
    expect(parsed.isFinal).toBe(true)
  })

  it('parses an artifact-update event with isArtifact flag', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        kind: 'artifact-update',
        task_id: 'task-1',
        context_id: 'ctx-1',
        artifact: {
          parts: [{ kind: 'text', text: 'Here is the proposal table...' }],
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.taskId).toBe('task-1')
    expect(parsed.contextId).toBe('ctx-1')
    expect(parsed.text).toBe('Here is the proposal table...')
    expect(parsed.isFinal).toBe(false)
    expect(parsed.isArtifact).toBe(true)
  })

  it('parses status-update input-required as final', async () => {
    const { parseStreamEvent } = await import('../services/a2aClient.js')

    const event = {
      result: {
        kind: 'status-update',
        task_id: 'task-2',
        context_id: 'ctx-2',
        final: true,
        status: {
          state: 'input-required',
          message: {
            role: 'agent',
            parts: [{ kind: 'text', text: 'Which instrument?' }],
          },
        },
      },
    }

    const parsed = parseStreamEvent(event)
    expect(parsed.state).toBe('input-required')
    expect(parsed.text).toBe('Which instrument?')
    expect(parsed.isFinal).toBe(true)
  })
})

describe('sendStreamingMessage', () => {
  beforeEach(() => {
    vi.restoreAllMocks()
  })

  it('sends correct JSON-RPC payload with message/stream method', async () => {
    const { sendStreamingMessage } = await import('../services/a2aClient.js')

    const encoder = new TextEncoder()
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode('data: {"result":{"id":"t1","contextId":"c1","status":{"state":"completed"},"artifacts":[{"parts":[{"kind":"text","text":"done"}]}]}}\n\n'))
        controller.close()
      },
    })

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      body: stream,
    }))

    const events = []
    for await (const event of sendStreamingMessage('hello')) {
      events.push(event)
    }

    const call = fetch.mock.calls[0]
    expect(call[0]).toBe('/a2a')
    const body = JSON.parse(call[1].body)
    expect(body.method).toBe('message/stream')
  })

  it('yields parsed events from SSE stream', async () => {
    const { sendStreamingMessage } = await import('../services/a2aClient.js')

    const encoder = new TextEncoder()
    const stream = new ReadableStream({
      start(controller) {
        controller.enqueue(encoder.encode(
          'data: {"result":{"id":"t1","contextId":"c1","status":{"state":"working","message":{"parts":[{"kind":"text","text":"Thinking..."}]}}}}\n\n' +
          'data: {"result":{"id":"t1","contextId":"c1","status":{"state":"completed"},"artifacts":[{"parts":[{"kind":"text","text":"Done!"}]}]}}\n\n'
        ))
        controller.close()
      },
    })

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: true,
      body: stream,
    }))

    const events = []
    for await (const event of sendStreamingMessage('hello')) {
      events.push(event)
    }

    expect(events).toHaveLength(2)
    expect(events[0].state).toBe('working')
    expect(events[0].text).toBe('Thinking...')
    expect(events[0].isFinal).toBe(false)
    expect(events[1].state).toBe('completed')
    expect(events[1].text).toBe('Done!')
    expect(events[1].isFinal).toBe(true)
  })

  it('throws on non-ok response', async () => {
    const { sendStreamingMessage } = await import('../services/a2aClient.js')

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({
      ok: false,
      status: 500,
      statusText: 'Internal Server Error',
    }))

    const gen = sendStreamingMessage('test')
    await expect(gen.next()).rejects.toThrow('HTTP 500')
  })
})
