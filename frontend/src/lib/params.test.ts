import { describe, expect, it } from 'vitest'
import { cleanParams, displayValue } from './params'

describe('cleanParams', () => {
  it('drops empty values but keeps zero', () => {
    expect(cleanParams({ ar: '', stylize: 0, chaos: undefined, tile: false, version: '7' })).toEqual({
      stylize: 0,
      version: '7',
    })
  })

  it('maps personalize keywords', () => {
    expect(cleanParams({ personalize: 'ja' })).toEqual({ personalize: true })
    expect(cleanParams({ personalize: ' abc123 ' })).toEqual({ personalize: 'abc123' })
    expect(cleanParams({ personalize: '  ' })).toEqual({})
  })

  it('round-trips personalize for display', () => {
    expect(displayValue({ personalize: true }, 'personalize')).toBe('ja')
    expect(displayValue({}, 'ar')).toBe('')
  })
})
