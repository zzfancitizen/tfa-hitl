import { describe, it, expect } from 'vitest'
import { sanitizeSvg, splitMessageParts } from '../utils/svgSanitizer.js'

describe('sanitizeSvg', () => {
  it('preserves valid SVG markup', () => {
    const svg = '<svg xmlns="http://www.w3.org/2000/svg" width="100" height="100"><rect x="10" y="10" width="80" height="80" fill="blue"/></svg>'
    expect(sanitizeSvg(svg)).toBe(svg)
  })

  it('removes script tags', () => {
    const svg = '<svg><script>alert("xss")</script><rect fill="red"/></svg>'
    const result = sanitizeSvg(svg)
    expect(result).not.toContain('<script')
    expect(result).not.toContain('alert')
    expect(result).toContain('<rect')
  })

  it('removes on* event handler attributes', () => {
    const svg = '<svg><rect onclick="alert(1)" onmouseover="hack()" fill="red"/></svg>'
    const result = sanitizeSvg(svg)
    expect(result).not.toContain('onclick')
    expect(result).not.toContain('onmouseover')
    expect(result).toContain('fill="red"')
  })

  it('removes javascript: URLs in href', () => {
    const svg = '<svg><a href="javascript:alert(1)"><text>click</text></a></svg>'
    const result = sanitizeSvg(svg)
    expect(result).not.toContain('javascript:')
  })

  it('removes javascript: URLs in xlink:href', () => {
    const svg = '<svg><a xlink:href="javascript:void(0)"><text>x</text></a></svg>'
    const result = sanitizeSvg(svg)
    expect(result).not.toContain('javascript:')
  })

  it('returns empty string for empty input', () => {
    expect(sanitizeSvg('')).toBe('')
  })
})

describe('splitMessageParts', () => {
  it('returns single markdown part for plain text', () => {
    const parts = splitMessageParts('Hello **world**')
    expect(parts).toEqual([{ type: 'markdown', content: 'Hello **world**' }])
  })

  it('extracts a single SVG from text', () => {
    const svg = '<svg width="100" height="100"><rect fill="blue"/></svg>'
    const text = `Here is a chart:\n${svg}\nMore text after.`
    const parts = splitMessageParts(text)
    expect(parts).toHaveLength(3)
    expect(parts[0]).toEqual({ type: 'markdown', content: 'Here is a chart:' })
    expect(parts[1].type).toBe('svg')
    expect(parts[1].content).toContain('<svg')
    expect(parts[2]).toEqual({ type: 'markdown', content: 'More text after.' })
  })

  it('handles text that is only SVG', () => {
    const svg = '<svg><rect/></svg>'
    const parts = splitMessageParts(svg)
    expect(parts).toHaveLength(1)
    expect(parts[0].type).toBe('svg')
  })

  it('handles multiple SVGs in text', () => {
    const text = 'Chart 1:\n<svg><rect/></svg>\nChart 2:\n<svg><circle/></svg>'
    const parts = splitMessageParts(text)
    expect(parts).toHaveLength(4)
    expect(parts[0].type).toBe('markdown')
    expect(parts[1].type).toBe('svg')
    expect(parts[2].type).toBe('markdown')
    expect(parts[3].type).toBe('svg')
  })

  it('returns single markdown part when no SVG present', () => {
    const text = '# Title\n\nSome paragraph with **bold**.'
    const parts = splitMessageParts(text)
    expect(parts).toHaveLength(1)
    expect(parts[0].type).toBe('markdown')
  })

  it('trims empty parts', () => {
    const text = '<svg><rect/></svg>'
    const parts = splitMessageParts(text)
    expect(parts.every((p) => p.content.trim() !== '')).toBe(true)
  })

  it('sanitizes SVG parts automatically', () => {
    const text = 'Chart:\n<svg><script>alert(1)</script><rect/></svg>'
    const parts = splitMessageParts(text)
    const svgPart = parts.find((p) => p.type === 'svg')
    expect(svgPart.content).not.toContain('<script')
  })
})
