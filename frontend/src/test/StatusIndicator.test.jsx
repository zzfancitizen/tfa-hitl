import { describe, it, expect } from 'vitest'
import { render, screen } from '@testing-library/react'
import StatusIndicator from '../components/StatusIndicator.jsx'

describe('StatusIndicator', () => {
  it('returns null when state is null', () => {
    const { container } = render(<StatusIndicator state={null} />)
    expect(container.firstChild).toBeNull()
  })

  it('returns null when state is completed', () => {
    const { container } = render(<StatusIndicator state="completed" />)
    expect(container.firstChild).toBeNull()
  })

  it('renders working state', () => {
    render(<StatusIndicator state="working" />)
    expect(screen.getByText('Agent is thinking...')).toBeInTheDocument()
  })

  it('renders submitted state', () => {
    render(<StatusIndicator state="submitted" />)
    expect(screen.getByText('Request submitted...')).toBeInTheDocument()
  })

  it('renders input-required state', () => {
    render(<StatusIndicator state="input-required" />)
    expect(screen.getByText('Agent needs more information')).toBeInTheDocument()
  })

  it('renders failed state', () => {
    render(<StatusIndicator state="failed" />)
    expect(screen.getByText('An error occurred')).toBeInTheDocument()
  })

  it('renders unknown state with fallback', () => {
    render(<StatusIndicator state="some-unknown-state" />)
    expect(screen.getByText('some-unknown-state')).toBeInTheDocument()
  })
})
