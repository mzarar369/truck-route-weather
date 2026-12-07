import { useEffect, useRef, useState } from 'react'
import { LEVELS, LEVEL_COLORS, fmtTime } from '../risk'

interface Props {
  start: string
  hours: number
  hour: number
  onChange: (h: number) => void
  showHeat: boolean
  onToggleHeat: (v: boolean) => void
  loading: boolean
  error: string | null
  cellMi?: number
}

export default function TimeSlider({
  start,
  hours,
  hour,
  onChange,
  showHeat,
  onToggleHeat,
  loading,
  error,
  cellMi,
}: Props) {
  const [playing, setPlaying] = useState(false)
  const hourRef = useRef(hour)
  hourRef.current = hour

  useEffect(() => {
    if (!playing) return
    const id = window.setInterval(() => {
      const next = hourRef.current + 1
      if (next >= hours) {
        setPlaying(false)
        return
      }
      onChange(next)
    }, 350)
    return () => window.clearInterval(id)
  }, [playing, hours, onChange])

  const at = new Date(new Date(start).getTime() + hour * 3600_000).toISOString()

  return (
    <div className="slider-panel">
      <div className="slider-top">
        <label className="check">
          <input type="checkbox" checked={showHeat} onChange={(e) => onToggleHeat(e.target.checked)} />
          <span>Weather heatmap</span>
        </label>
        <span className="slider-time">
          <b>+{hour}h</b> · {fmtTime(at)}
        </span>
        {loading && <span className="muted">loading forecast…</span>}
        {error && <span className="err">{error}</span>}
      </div>
      <div className="slider-row">
        <button
          type="button"
          className="play"
          onClick={() => {
            if (!playing && hour >= hours - 1) onChange(0)
            setPlaying((p) => !p)
          }}
          aria-label={playing ? 'Pause' : 'Play'}
          disabled={loading || !!error}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <input
          type="range"
          min={0}
          max={hours - 1}
          step={1}
          value={hour}
          onChange={(e) => onChange(Number(e.target.value))}
          aria-label="Forecast hour after departure"
        />
      </div>
      <div className="legend">
        {LEVELS.map((l, i) => (
          <span key={l}>
            <i style={{ background: LEVEL_COLORS[i] }} /> {l}
          </span>
        ))}
        {cellMi ? <span className="muted">grid ≈ {Math.round(cellMi)} mi</span> : null}
      </div>
    </div>
  )
}
