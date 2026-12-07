import { describe, expect, it } from 'vitest'
import { LEVEL_COLORS, fmtHours, scoreRgb, truckPosition } from './risk'
import type { Checkpoint } from './types'

const hex = (rgb: number[]) => '#' + rgb.map((v) => v.toString(16).padStart(2, '0')).join('')

describe('scoreRgb', () => {
  it('hits the level colours at whole scores and clamps', () => {
    LEVEL_COLORS.forEach((c, i) => expect(hex(scoreRgb(i))).toBe(c))
    expect(hex(scoreRgb(-1))).toBe(LEVEL_COLORS[0])
    expect(hex(scoreRgb(9))).toBe(LEVEL_COLORS[4])
  })
})

describe('fmtHours', () => {
  it('formats hours and minutes', () => {
    expect(fmtHours(2.5)).toBe('2h 30m')
    expect(fmtHours(0.999)).toBe('1h 00m')
  })
})

describe('truckPosition', () => {
  const dep = '2026-01-01T00:00:00Z'
  const cp = (mile: number, h: number, lon: number) =>
    ({ index: mile, mile, lat: 0, lon, eta: new Date(Date.parse(dep) + h * 3600_000).toISOString() }) as Checkpoint
  const cps = [cp(0, 0, 0), cp(50, 1, 1), cp(100, 2, 2)]
  it('interpolates between checkpoint ETAs', () => {
    expect(truckPosition(cps, dep, 1.5)?.mile).toBeCloseTo(75)
    expect(truckPosition(cps, dep, 0)?.mile).toBe(0)
    expect(truckPosition(cps, dep, 5)).toMatchObject({ mile: 100, done: true })
  })
})

describe('HEAT_LUT', () => {
  it('matches scoreRgb at the level boundaries', async () => {
    const { HEAT_LUT, heatLutIndex } = await import('./risk')
    for (const s of [0, 1, 2, 3, 4]) {
      const i = heatLutIndex(s) * 4
      expect(Array.from(HEAT_LUT.slice(i, i + 3))).toEqual(
        scoreRgb(Math.round((heatLutIndex(s) / 255) * 4 * 1000) / 1000),
      )
    }
    expect(heatLutIndex(-3)).toBe(0)
    expect(heatLutIndex(99)).toBe(255)
  })
})

describe('truckPosition binary search', () => {
  it('agrees with a linear scan on many checkpoints', () => {
    const dep = '2026-01-01T00:00:00Z'
    const cps = Array.from({ length: 200 }, (_, i) => ({
      index: i,
      mile: i * 10,
      lat: 0,
      lon: i,
      eta: new Date(Date.parse(dep) + i * 600_000).toISOString(),
    })) as Checkpoint[]
    for (let h = 0; h < 34; h += 0.37) {
      const pos = truckPosition(cps, dep, h)!
      const expected = Math.min(h * 60, 1990)
      expect(pos.mile).toBeCloseTo(expected, 6)
    }
  })
})
