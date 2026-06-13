import { describe, it, expect } from 'vitest'
import { render, screen, fireEvent } from '@testing-library/react'
import ThinkingSteps from '../components/ThinkingSteps.jsx'

describe('ThinkingSteps', () => {
  it('returns null when steps array is empty', () => {
    const { container } = render(<ThinkingSteps steps={[]} isThinking={false} />)
    expect(container.firstChild).toBeNull()
  })

  it('renders steps with text content', () => {
    const steps = [
      { id: '1', text: 'Analyzing your request...' },
      { id: '2', text: 'Loading skill: propose-amount-increase' },
    ]
    render(<ThinkingSteps steps={steps} isThinking={true} />)

    expect(screen.getByText('Analyzing your request...')).toBeInTheDocument()
    expect(screen.getByText('Loading skill: propose-amount-increase')).toBeInTheDocument()
  })

  it('shows active state on last step when isThinking is true', () => {
    const steps = [
      { id: '1', text: 'Analyzing...' },
      { id: '2', text: 'Processing...' },
    ]
    const { container } = render(<ThinkingSteps steps={steps} isThinking={true} />)

    const cardSteps = container.querySelectorAll('.status-card-step')
    const lastStep = cardSteps[cardSteps.length - 1]
    expect(lastStep).toHaveClass('active')
  })

  it('does not show active state when isThinking is false', () => {
    const steps = [
      { id: '1', text: 'Done step' },
    ]
    const { container } = render(<ThinkingSteps steps={steps} isThinking={false} />)

    const cardSteps = container.querySelectorAll('.status-card-step')
    expect(cardSteps[0]).not.toHaveClass('active')
  })

  it('shows only last step when collapsed (not thinking)', () => {
    const steps = [
      { id: '1', text: 'Step 1' },
      { id: '2', text: 'Step 2' },
    ]
    render(<ThinkingSteps steps={steps} isThinking={false} />)

    expect(screen.getByText('Step 2')).toBeInTheDocument()
    expect(screen.queryByText('Step 1')).not.toBeInTheDocument()
  })

  it('shows all steps when expanded (isThinking)', () => {
    const steps = [
      { id: '1', text: 'Step 1' },
      { id: '2', text: 'Step 2' },
    ]
    render(<ThinkingSteps steps={steps} isThinking={true} />)

    expect(screen.getByText('Step 1')).toBeInTheDocument()
    expect(screen.getByText('Step 2')).toBeInTheDocument()
  })

  it('has expand/collapse toggle button', () => {
    const steps = [
      { id: '1', text: 'Step 1' },
      { id: '2', text: 'Step 2' },
      { id: '3', text: 'Step 3' },
    ]
    render(<ThinkingSteps steps={steps} isThinking={false} />)

    const toggle = screen.getByRole('button', { name: /expand/i })
    expect(toggle).toBeInTheDocument()

    fireEvent.click(toggle)
    expect(screen.getByText('Step 1')).toBeInTheDocument()
    expect(screen.getByText('Step 2')).toBeInTheDocument()
    expect(screen.getByText('Step 3')).toBeInTheDocument()
  })
})
