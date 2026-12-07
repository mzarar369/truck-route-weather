import type { Checkpoint } from './types'

export const LEVELS = ['Low', 'Moderate', 'High', 'Severe', 'No Travel'] as const

// One colour per level; the heatmap blends between them for fractional scores.
export const LEVEL_COLORS = ['#2f9e5b', '#e9c229', '#f08a24', '#d7322b', '#6d1b8f']
const RGB = LEVEL_COLORS.map((h) => [1, 3, 5].map((i) => parseInt(h.slice(i, i + 2), 16)))

export const ROUTE_COLORS = ['#2563eb', '#0f766e', '#7c3aed', '#be185d']

/** Colour for a continuous risk score in 0..4 (level = floor(score)). */
export function scoreRgb(score: number): [number, number, number] {
  const s = Math.max(0, Math.min(4, score))
  const i = Math.min(3, Math.floor(s))
  const t = s - i
  const a = RGB[i]
  const b = RGB[i + 1]
  return [0, 1, 2].map((k) => Math.round(a[k] + (b[k] - a[k]) * t)) as [number, number, number]
}

/** Heatmap opacity: calm weather fades out so roads and labels stay readable. */
export function scoreAlpha(score: number): number {
  if (score < 0.5) return 0.18 + score * 0.3
  return Math.min(0.78, 0.33 + score * 0.12)
}

/**
 * Precomputed RGBA for 256 evenly spaced scores in 0..4, so painting a heatmap frame is one table
 * lookup per cell instead of a colour blend and a fresh array.
 */
export const HEAT_LUT_SIZE = 256
export const HEAT_LUT: Uint8ClampedArray = (() => {
  const lut = new Uint8ClampedArray(HEAT_LUT_SIZE * 4)
  for (let i = 0; i < HEAT_LUT_SIZE; i++) {
    const score = (i / (HEAT_LUT_SIZE - 1)) * 4
    const [r, g, b] = scoreRgb(score)
    lut.set([r, g, b, Math.round(scoreAlpha(score) * 255)], i * 4)
  }
  return lut
})()

export const heatLutIndex = (score: number) =>
  Math.max(0, Math.min(HEAT_LUT_SIZE - 1, Math.round((score / 4) * (HEAT_LUT_SIZE - 1))))

export const driverText = (cp: Checkpoint) =>
  cp.driver === 'none' ? 'calm' : `${cp.driver}${cp.load_rule ? ' + load' : ''}`

export const fmtHours = (h: number) => {
  const hh = Math.floor(h)
  const mm = Math.round((h - hh) * 60)
  return mm === 60 ? `${hh + 1}h 00m` : `${hh}h ${String(mm).padStart(2, '0')}m`
}

export const fmtTime = (iso: string, withDay = true) =>
  new Date(iso).toLocaleString(undefined, {
    weekday: withDay ? 'short' : undefined,
    hour: 'numeric',
    minute: '2-digit',
    month: withDay ? 'short' : undefined,
    day: withDay ? 'numeric' : undefined,
  })

/** Where the truck is `hoursAfterDeparture` into the trip, interpolated between checkpoints. */
export function truckPosition(cps: Checkpoint[], departure: string, hoursAfterDeparture: number) {
  if (!cps.length) return null
  const t = new Date(departure).getTime() + hoursAfterDeparture * 3600_000
  const times = cps.map((c) => new Date(c.eta).getTime())
  if (t <= times[0]) return { lat: cps[0].lat, lon: cps[0].lon, mile: 0, done: false }
  if (t >= times[times.length - 1]) {
    const last = cps[cps.length - 1]
    return { lat: last.lat, lon: last.lon, mile: last.mile, done: true }
  }
  // Binary search for the first checkpoint reached after t: O(log n).
  let lo = 1
  let hi = times.length - 1
  while (lo < hi) {
    const mid = (lo + hi) >> 1
    if (times[mid] < t) lo = mid + 1
    else hi = mid
  }
  const i = lo
  const f = (t - times[i - 1]) / (times[i] - times[i - 1] || 1)
  const a = cps[i - 1]
  const b = cps[i]
  return {
    lat: a.lat + (b.lat - a.lat) * f,
    lon: a.lon + (b.lon - a.lon) * f,
    mile: a.mile + (b.mile - a.mile) * f,
    done: false,
  }
}
