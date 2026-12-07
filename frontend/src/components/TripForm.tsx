import { useEffect, useId, useState } from 'react'
import { fetchSuggestions } from '../api'
import type { Place, PlanInput } from '../types'

interface Props {
  loading: boolean
  onSubmit: (input: PlanInput) => void
}

/** "2026-12-08T09:00" in the browser's local zone, for <input type="datetime-local">. */
function localInputValue(d: Date) {
  const pad = (n: number) => String(n).padStart(2, '0')
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`
}

function nextHour() {
  const d = new Date()
  d.setMinutes(0, 0, 0)
  d.setHours(d.getHours() + 1)
  return d
}

function PlaceInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  const id = useId()
  const [options, setOptions] = useState<Place[]>([])

  useEffect(() => {
    if (value.trim().length < 3) {
      setOptions([])
      return
    }
    const ctrl = new AbortController()
    const t = setTimeout(() => {
      fetchSuggestions(value, ctrl.signal)
        .then(setOptions)
        .catch(() => {})
    }, 250)
    return () => {
      clearTimeout(t)
      ctrl.abort()
    }
  }, [value])

  return (
    <label className="field">
      <span>{label}</span>
      <input
        list={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder="City, address or lat,lon"
        required
        autoComplete="off"
      />
      <datalist id={id}>
        {options.map((o) => (
          <option key={`${o.lat},${o.lon}`} value={o.label} />
        ))}
      </datalist>
    </label>
  )
}

export default function TripForm({ loading, onSubmit }: Props) {
  const [origin, setOrigin] = useState('Denver, CO')
  const [destination, setDestination] = useState('Chicago, IL')
  const [departure, setDeparture] = useState(localInputValue(nextHour()))
  const [load, setLoad] = useState('38000')
  const [sampleMiles, setSampleMiles] = useState<10 | 25 | 50>(25)
  const [hos, setHos] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const submit = (e: React.FormEvent) => {
    e.preventDefault()
    const dep = new Date(departure)
    const lb = Number(load)
    if (Number.isNaN(dep.getTime())) return setError('Pick a departure date and time')
    if (!Number.isFinite(lb) || lb < 0 || lb > 120000) return setError('Load must be between 0 and 120,000 lb')
    setError(null)
    onSubmit({
      origin: origin.trim(),
      destination: destination.trim(),
      departure: dep.toISOString(),
      load_lb: lb,
      interval_mi: sampleMiles,
      hos,
    })
  }

  const swap = () => {
    setOrigin(destination)
    setDestination(origin)
  }

  return (
    <form className="trip-form" onSubmit={submit}>
      <PlaceInput label="Origin" value={origin} onChange={setOrigin} />
      <button type="button" className="swap" onClick={swap} aria-label="Swap origin and destination">
        ⇅
      </button>
      <PlaceInput label="Destination" value={destination} onChange={setDestination} />
      <div className="row">
        <label className="field">
          <span>Departure</span>
          <input type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} required />
        </label>
        <label className="field narrow">
          <span>Load (lb)</span>
          <input
            type="number"
            min={0}
            max={120000}
            step={500}
            value={load}
            onChange={(e) => setLoad(e.target.value)}
            required
          />
        </label>
      </div>
      <div className="row">
        <fieldset className="field">
          <span>Weather every</span>
          <div className="seg">
            {([10, 25, 50] as const).map((m) => (
              <button
                type="button"
                key={m}
                className={sampleMiles === m ? 'on' : ''}
                onClick={() => setSampleMiles(m)}
                aria-pressed={sampleMiles === m}
              >
                {m} mi
              </button>
            ))}
          </div>
        </fieldset>
        <label className="check" title="30-min break after 8 h of driving, 10-h rest after 11 h">
          <input type="checkbox" checked={hos} onChange={(e) => setHos(e.target.checked)} />
          <span>HOS breaks</span>
        </label>
      </div>
      {error && <p className="form-error">{error}</p>}
      <button className="primary" type="submit" disabled={loading}>
        {loading ? 'Checking routes and weather…' : 'Find safest route'}
      </button>
    </form>
  )
}
