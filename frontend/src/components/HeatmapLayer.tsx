import L from 'leaflet'
import { useEffect, useMemo, useRef } from 'react'
import { useMap } from 'react-leaflet'
import { HEAT_LUT, heatLutIndex } from '../risk'
import type { Heatmap } from '../types'

interface Props {
  data: Heatmap
  hour: number
}

/**
 * Paints the risk grid for one hour into a tiny canvas (one pixel per grid cell) and stretches it
 * over the corridor as an image overlay. The browser's bilinear scaling turns the cells into a
 * smooth gradient. Every hour's pixels are prepared once, so moving the slider only swaps pixels.
 */
export default function HeatmapLayer({ data, hour }: Props) {
  const map = useMap()
  const overlayRef = useRef<L.ImageOverlay | null>(null)
  const canvas = useMemo(() => {
    const c = document.createElement('canvas')
    c.width = data.nx
    c.height = data.ny
    return c
  }, [data.nx, data.ny])

  // Precompute an RGBA frame per hour.
  const frames = useMemo(() => {
    const out: ImageData[] = []
    for (let h = 0; h < data.hours; h++) {
      const img = new ImageData(data.nx, data.ny)
      data.cells.forEach(([r, c], k) => {
        const src = heatLutIndex(data.scores[k][h]) * 4
        img.data.set(HEAT_LUT.subarray(src, src + 4), (r * data.nx + c) * 4)
      })
      out.push(img)
    }
    return out
  }, [data])

  // One overlay per heatmap response (its bounds come with the data).
  useEffect(() => {
    const overlay = L.imageOverlay('', data.bounds as L.LatLngBoundsExpression, {
      interactive: false,
      className: 'heat-overlay',
      zIndex: 300,
    }).addTo(map)
    overlayRef.current = overlay
    return () => {
      overlay.remove()
      overlayRef.current = null
    }
  }, [map, data])

  // Slider moves: swap in the precomputed frame. `frames` changes with `data`, so this also
  // runs right after a new overlay is created.
  useEffect(() => {
    const frame = frames[Math.max(0, Math.min(frames.length - 1, hour))]
    const overlay = overlayRef.current
    if (!frame || !overlay) return
    canvas.getContext('2d')!.putImageData(frame, 0, 0)
    overlay.setUrl(canvas.toDataURL())
  }, [frames, hour, canvas])

  return null
}
