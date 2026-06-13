import { describe, it, expect } from 'vitest'
import { filterThinkingStep } from '../utils/stepFilter.js'

describe('filterThinkingStep', () => {
  it('keeps user-friendly messages', () => {
    expect(filterThinkingStep('Analyzing your treasury request...')).toBe(
      'Analyzing your treasury request...'
    )
  })

  it('keeps humanized tool names', () => {
    expect(filterThinkingStep('Preparing dispatch plan')).toBe(
      'Preparing dispatch plan'
    )
  })

  it('filters out raw JSON objects', () => {
    expect(
      filterThinkingStep('{"context_id": "abc-123", "status": "working"}')
    ).toBeNull()
  })

  it('filters out text that is mostly JSON', () => {
    expect(
      filterThinkingStep(
        'Result: {"deals": [{"id": 1}, {"id": 2}], "count": 2}'
      )
    ).toBeNull()
  })

  it('filters out bare UUID strings', () => {
    expect(
      filterThinkingStep('a184297c-76aa-4d3f-8935-67d4bd70f077')
    ).toBeNull()
  })

  it('filters out empty or whitespace-only text', () => {
    expect(filterThinkingStep('')).toBeNull()
    expect(filterThinkingStep('   ')).toBeNull()
  })

  it('keeps text with context IDs embedded in a readable sentence', () => {
    expect(
      filterThinkingStep('Dispatching to proposal agent for analysis')
    ).toBe('Dispatching to proposal agent for analysis')
  })

  it('filters duplicate consecutive steps', () => {
    expect(
      filterThinkingStep('Fetching deal data', 'Fetching deal data')
    ).toBeNull()
  })

  it('keeps non-duplicate consecutive steps', () => {
    expect(
      filterThinkingStep('Fetching instrument details', 'Fetching deal data')
    ).toBe('Fetching instrument details')
  })

  it('filters out text starting with raw technical prefixes', () => {
    expect(filterThinkingStep('context_id=abc-123 task=running')).toBeNull()
  })

  it('filters out heartbeat keepalive messages', () => {
    expect(filterThinkingStep('Still processing your request...')).toBeNull()
  })

  it('filters out heartbeat messages regardless of case', () => {
    expect(filterThinkingStep('still processing your request...')).toBeNull()
    expect(filterThinkingStep('STILL PROCESSING YOUR REQUEST...')).toBeNull()
  })
})
