import { describe, expect, it } from 'vitest'
import { addLassoPoint, isUsable, toImagePoint } from './mask'

describe('mask geometry', () => {
  it('maps display coordinates to image pixels and clamps', () => {
    const rect = { left: 10, top: 20, width: 336, height: 224 } as DOMRect
    expect(toImagePoint(10 + 168, 20 + 112, rect, 1344, 896)).toEqual([672, 448])
    expect(toImagePoint(0, 1000, rect, 1344, 896)).toEqual([0, 896])
  })
  it('drops taps and degenerate lassos', () => {
    expect(isUsable({ type: 'rect', from: [5, 5], to: [7, 40] })).toBe(false)
    expect(isUsable({ type: 'rect', from: [5, 5], to: [40, 40] })).toBe(true)
    expect(isUsable({ type: 'lasso', points: [[0, 0], [50, 50]] })).toBe(false)
    expect(isUsable({ type: 'lasso', points: [[0, 0], [50, 0], [50, 50]] })).toBe(true)
  })
  it('thins lasso points', () => {
    expect(addLassoPoint([[0, 0]], [1, 1])).toEqual([[0, 0]])
    expect(addLassoPoint([[0, 0]], [5, 0])).toEqual([[0, 0], [5, 0]])
  })
})
