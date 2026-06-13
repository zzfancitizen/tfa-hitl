import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, act } from '@testing-library/react'
import ChatMessage from '../components/ChatMessage.jsx'

describe('ChatMessage', () => {
  it('renders user message as plain text', () => {
    render(<ChatMessage role="user" text="Hello agent" state={null} />)
    expect(screen.getByText('Hello agent')).toBeInTheDocument()
    expect(screen.getByText('You')).toBeInTheDocument()
  })

  it('renders LaTeX math expressions via KaTeX', () => {
    const { container } = render(
      <ChatMessage role="agent" text="Energy formula: $E=mc^2$" state="completed" />
    )
    expect(container.querySelector('.katex')).toBeInTheDocument()
  })

  it('renders block LaTeX math expressions via KaTeX', () => {
    const { container } = render(
      <ChatMessage role="agent" text={'$$\\sum_{i=1}^n x_i$$'} state="completed" />
    )
    expect(container.querySelector('.katex')).toBeInTheDocument()
  })

  it('renders agent message with markdown', () => {
    render(<ChatMessage role="agent" text="**bold text**" state="completed" />)
    const bold = document.querySelector('strong')
    expect(bold).toBeInTheDocument()
    expect(bold.textContent).toBe('bold text')
  })

  it('shows input-required badge', () => {
    render(<ChatMessage role="agent" text="Need info" state="input-required" />)
    expect(screen.getByText('Needs your input')).toBeInTheDocument()
  })

  it('shows error card for failed state', () => {
    render(<ChatMessage role="agent" text="Error occurred" state="failed" />)
    expect(screen.getByText('Processing Error')).toBeInTheDocument()
  })

  it('applies state-input-required class', () => {
    const { container } = render(<ChatMessage role="agent" text="test" state="input-required" />)
    expect(container.querySelector('.state-input-required')).toBeInTheDocument()
  })

  it('applies state-failed class', () => {
    const { container } = render(<ChatMessage role="agent" text="test" state="failed" />)
    expect(container.querySelector('.state-failed')).toBeInTheDocument()
  })

  it('renders thinking steps when provided', () => {
    const thinkingSteps = [
      { id: '1', text: 'Analyzing request...' },
      { id: '2', text: 'Dispatching to proposal_agent...' },
    ]
    render(
      <ChatMessage
        role="agent"
        text="Final answer"
        state="completed"
        thinkingSteps={thinkingSteps}
      />
    )

    expect(screen.getByText('Dispatching to proposal_agent...')).toBeInTheDocument()
    expect(screen.getByText('Final answer')).toBeInTheDocument()
  })

  it('does not render thinking steps for user messages', () => {
    const thinkingSteps = [{ id: '1', text: 'Step' }]
    const { container } = render(
      <ChatMessage role="user" text="Hi" state={null} thinkingSteps={thinkingSteps} />
    )
    expect(container.querySelector('.thinking-steps')).toBeNull()
  })

  describe('timestamp', () => {
    it('renders formatted timestamp below the sender label', () => {
      const ts = '2026-03-13T10:05:30.000Z'
      const { container } = render(
        <ChatMessage role="user" text="Hi" state={null} timestamp={ts} />
      )
      const timestampEl = container.querySelector('.message-timestamp')
      expect(timestampEl).toBeInTheDocument()
      expect(timestampEl.textContent).toMatch(/\d{1,2}:\d{2}:\d{2}/)
    })

    it('renders timestamp for agent messages', () => {
      const ts = '2026-03-13T14:30:00.000Z'
      const { container } = render(
        <ChatMessage role="agent" text="Hello" state="completed" timestamp={ts} />
      )
      const timestampEl = container.querySelector('.message-timestamp')
      expect(timestampEl).toBeInTheDocument()
      expect(timestampEl.textContent).toMatch(/\d{1,2}:\d{2}:\d{2}/)
    })

    it('does not render timestamp element when timestamp prop is absent', () => {
      const { container } = render(
        <ChatMessage role="user" text="Hi" state={null} />
      )
      expect(container.querySelector('.message-timestamp')).toBeNull()
    })

    it('positions timestamp after the sender label', () => {
      const ts = '2026-03-13T10:05:30.000Z'
      const { container } = render(
        <ChatMessage role="user" text="Hi" state={null} timestamp={ts} />
      )
      const label = container.querySelector('.message-label')
      const timestampEl = container.querySelector('.message-timestamp')
      expect(label).toBeInTheDocument()
      expect(timestampEl).toBeInTheDocument()
      expect(label.compareDocumentPosition(timestampEl) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy()
    })
  })

  describe('copy button', () => {
    beforeEach(() => {
      Object.assign(navigator, {
        clipboard: { writeText: vi.fn().mockResolvedValue(undefined) },
      })
    })

    afterEach(() => {
      vi.restoreAllMocks()
    })

    it('renders copy button for agent messages', () => {
      const { container } = render(
        <ChatMessage role="agent" text="Agent reply" state="completed" />
      )
      expect(container.querySelector('.copy-button')).toBeInTheDocument()
    })

    it('does not render copy button for user messages', () => {
      const { container } = render(
        <ChatMessage role="user" text="User msg" state={null} />
      )
      expect(container.querySelector('.copy-button')).toBeNull()
    })

    it('calls navigator.clipboard.writeText with message text on click', async () => {
      const { container } = render(
        <ChatMessage role="agent" text="Copy me" state="completed" />
      )
      const btn = container.querySelector('.copy-button')
      await act(async () => {
        fireEvent.click(btn)
      })
      expect(navigator.clipboard.writeText).toHaveBeenCalledWith('Copy me')
    })

    it('adds copied class after click', async () => {
      const { container } = render(
        <ChatMessage role="agent" text="Copy me" state="completed" />
      )
      const btn = container.querySelector('.copy-button')
      await act(async () => {
        fireEvent.click(btn)
      })
      expect(btn.classList.contains('copied')).toBe(true)
    })

    it('removes copied class after timeout', async () => {
      vi.useFakeTimers()
      const { container } = render(
        <ChatMessage role="agent" text="Copy me" state="completed" />
      )
      const btn = container.querySelector('.copy-button')
      await act(async () => {
        fireEvent.click(btn)
      })
      expect(btn.classList.contains('copied')).toBe(true)
      act(() => {
        vi.advanceTimersByTime(1500)
      })
      expect(btn.classList.contains('copied')).toBe(false)
      vi.useRealTimers()
    })
  })
})
