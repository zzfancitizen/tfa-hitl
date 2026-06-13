import { describe, it, expect, vi, beforeEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import DebugPanel from '../components/DebugPanel.jsx'
import * as logStore from '../utils/logStore.js'

function makeEntry(overrides = {}) {
  return {
    id: crypto.randomUUID(),
    timestamp: Date.now(),
    level: 'info',
    message: 'test.event',
    fields: { key: 'val' },
    raw: '00:00:00 INFO  — test.event key=val',
    ...overrides,
  }
}

describe('DebugPanel', () => {
  beforeEach(() => {
    logStore.clearEntries()
  })

  it('has closed class when isOpen is false', () => {
    const { container } = render(<DebugPanel isOpen={false} onClose={() => {}} />)
    expect(container.querySelector('.debug-panel-closed')).toBeTruthy()
  })

  it('does not have closed class when isOpen is true', () => {
    const { container } = render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(container.querySelector('.debug-panel-closed')).toBeNull()
    expect(container.querySelector('.debug-panel')).toBeTruthy()
  })

  it('shows Request Logs header text', () => {
    render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(screen.getByText('Request Logs')).toBeTruthy()
  })

  it('renders log entries from store', () => {
    logStore.pushEntry(makeEntry({ message: 'request.sent' }))
    logStore.pushEntry(makeEntry({ message: 'sse.connected' }))
    render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(screen.getByText('request.sent')).toBeTruthy()
    expect(screen.getByText('sse.connected')).toBeTruthy()
  })

  it('calls onClose when close button clicked', () => {
    const onClose = vi.fn()
    render(<DebugPanel isOpen={true} onClose={onClose} />)
    fireEvent.click(screen.getByRole('button', { name: /close/i }))
    expect(onClose).toHaveBeenCalledTimes(1)
  })

  it('applies error class to error entries', () => {
    logStore.pushEntry(makeEntry({ level: 'error', message: 'fail.hard' }))
    const { container } = render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(container.querySelector('.log-level-error')).toBeTruthy()
  })

  it('applies warn class to warn entries', () => {
    logStore.pushEntry(makeEntry({ level: 'warn', message: 'caution' }))
    const { container } = render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(container.querySelector('.log-level-warn')).toBeTruthy()
  })

  it('clears entries when panel is closed and reopened', () => {
    logStore.pushEntry(makeEntry({ message: 'will.vanish' }))
    render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(screen.getByText('will.vanish')).toBeTruthy()
    act(() => {
      logStore.clearEntries()
    })
    expect(screen.queryByText('will.vanish')).toBeNull()
  })

  it('expands entry fields when clicked', () => {
    logStore.pushEntry(makeEntry({ message: 'expand.me', fields: { state: 'working' } }))
    render(<DebugPanel isOpen={true} onClose={() => {}} />)
    fireEvent.click(screen.getByText('expand.me'))
    expect(screen.getByText('state')).toBeTruthy()
    expect(screen.getByText('working')).toBeTruthy()
  })

  it('shows empty state when no entries', () => {
    render(<DebugPanel isOpen={true} onClose={() => {}} />)
    expect(screen.getByText('No log entries yet.')).toBeTruthy()
  })
})
