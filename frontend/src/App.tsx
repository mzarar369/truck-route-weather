import { useCallback, useEffect, useRef, useState } from 'react'
import { fetchHeatmap, fetchPlan } from './api'
import CheckpointTable from './components/CheckpointTable'
import MapView, { type FocusTarget } from './components/MapView'
import RouteCards from './components/RouteCards'
import TimeSlider from './components/TimeSlider'
import TripForm from './components/TripForm'
import type { Checkpoint, Heatmap, Plan, PlanInput } from './types'

export default function App() {
  const [plan, setPlan] = useState<Plan | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [selectedId, setSelectedId] = useState(0)
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null)
  const [heatLoading, setHeatLoading] = useState(false)
  const [heatError, setHeatError] = useState<string | null>(null)
  const [showHeat, setShowHeat] = useState(true)
  const [hour, setHour] = useState(0)
  const [focus, setFocus] = useState<FocusTarget | null>(null)
  const ctrl = useRef<AbortController | null>(null)

  const run = useCallback(async (input: PlanInput) => {
    ctrl.current?.abort()
    const c = new AbortController()
    ctrl.current = c
    setLoading(true)
    setError(null)
    setHeatmap(null)
    setHeatError(null)
    setHour(0)
    try {
      const p = await fetchPlan(input, c.signal)
      setPlan(p)
      setSelectedId(p.recommended_id)
      setLoading(false)
      // The heatmap needs ~10x more weather points, so it loads after the routes are on screen.
      setHeatLoading(true)
      try {
        setHeatmap(await fetchHeatmap(p.plan_id, c.signal))
      } catch (e) {
        if ((e as Error).name !== 'AbortError') setHeatError((e as Error).message)
      } finally {
        setHeatLoading(false)
      }
    } catch (e) {
      if ((e as Error).name !== 'AbortError') {
        setError((e as Error).message)
        setLoading(false)
      }
    }
  }, [])

  useEffect(() => () => ctrl.current?.abort(), [])

  const selected = plan?.routes.find((r) => r.id === selectedId)
  const onFocus = useCallback(
    (cp: Checkpoint) => setFocus({ routeId: selectedId, index: cp.index, nonce: Date.now() }),
    [selectedId],
  )

  return (
    <div className="app">
      <aside className="panel">
        <header>
          <h1>Weather-Aware Truck Routing</h1>
          <p className="sub">Compares three routes by the weather the truck will actually drive into.</p>
        </header>
        <TripForm loading={loading} onSubmit={run} />
        {error && <div className="alert">{error}</div>}
        {plan && <RouteCards plan={plan} selectedId={selectedId} onSelect={setSelectedId} />}
        {selected && (
          <section>
            <h2>
              Route {selected.label} checkpoints <small>every {plan!.interval_mi} mi, weather at ETA</small>
            </h2>
            <CheckpointTable checkpoints={selected.checkpoints} onFocus={onFocus} />
          </section>
        )}
        {!plan && !loading && (
          <div className="empty">
            <p>
              Enter a trip and press <b>Find safest route</b>. The app samples the forecast along each route at the time
              the truck reaches each checkpoint, rates it with the wind, rain, snow and load rules, and picks the route
              with the fewest Severe, then High miles.
            </p>
          </div>
        )}
        <footer>Routing: OSRM · Weather: Open-Meteo · Geocoding: Photon/OSM</footer>
      </aside>
      <main className="map-wrap">
        <MapView
          plan={plan}
          selectedId={selectedId}
          onSelect={setSelectedId}
          heatmap={heatmap}
          showHeat={showHeat}
          hour={hour}
          focus={focus}
        />
        {plan && (
          <TimeSlider
            start={plan.departure}
            hours={heatmap?.hours ?? 49}
            hour={hour}
            onChange={setHour}
            showHeat={showHeat}
            onToggleHeat={setShowHeat}
            loading={heatLoading}
            error={heatError}
            cellMi={heatmap?.cell_mi}
          />
        )}
        {loading && <div className="map-loading">Checking routes and forecast…</div>}
      </main>
    </div>
  )
}
