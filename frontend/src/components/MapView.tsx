import L from 'leaflet'
import { memo, useCallback, useEffect, useMemo, useRef } from 'react'
import { CircleMarker, MapContainer, Marker, Pane, Polyline, Popup, TileLayer, Tooltip, useMap } from 'react-leaflet'
import { LEVEL_COLORS, ROUTE_COLORS, driverText, fmtHours, fmtTime, truckPosition } from '../risk'
import type { Checkpoint, Heatmap, Plan, RouteOption } from '../types'
import HeatmapLayer from './HeatmapLayer'

export interface FocusTarget {
  routeId: number
  index: number
  nonce: number
}

interface Props {
  plan: Plan | null
  selectedId: number
  onSelect: (id: number) => void
  heatmap: Heatmap | null
  showHeat: boolean
  hour: number
  focus: FocusTarget | null
}

type MarkerRegistry = Map<string, L.CircleMarker>

// Icons are created once; recreating them on every render makes Leaflet swap DOM nodes.
const divIcon = (className: string, html: string, size: [number, number], anchor: [number, number]) =>
  L.divIcon({ className, html, iconSize: size, iconAnchor: anchor })
const ORIGIN_ICON = divIcon('pin origin', '<span>A</span>', [26, 26], [13, 13])
const DEST_ICON = divIcon('pin dest', '<span>B</span>', [26, 26], [13, 13])
const TRUCK_ICON = divIcon('pin truck', '<span>🚚</span>', [26, 26], [13, 13])
const BREAK_ICON = divIcon('stop-tag', '<span>30m</span>', [60, 18], [30, 26])
const REST_ICON = divIcon('stop-tag', '<span>10h rest</span>', [60, 18], [30, 26])
const routeTagIcon = (r: RouteOption) =>
  divIcon(
    'route-tag',
    `<span style="background:${ROUTE_COLORS[r.id]}">${r.label}${r.recommended ? ' ★' : ''}</span>`,
    [40, 22],
    [20, 11],
  )

function FitToPlan({ plan }: { plan: Plan | null }) {
  const map = useMap()
  useEffect(() => {
    if (!plan) return
    const pts = plan.routes.flatMap((r) => r.geometry)
    if (pts.length) map.fitBounds(L.latLngBounds(pts as L.LatLngTuple[]), { padding: [40, 40] })
  }, [plan, map])
  return null
}

function CheckpointPopup({ cp, label }: { cp: Checkpoint; label: string }) {
  const rows: [string, React.ReactNode][] = [
    ['Route', `${label} · mile ${Math.round(cp.mile)}`],
    ['ETA', fmtTime(cp.eta)],
    [
      'Wind',
      <>
        {cp.wind_mph.toFixed(0)} mph <small>(gusts {cp.gust_mph.toFixed(0)})</small>
      </>,
    ],
    ['Rain', `${cp.rain_in_hr.toFixed(2)} in/hr`],
    ['Snow', `${cp.snow_in_hr.toFixed(2)} in/hr`],
    ['Cause', driverText(cp)],
  ]
  return (
    <div className="cp-popup">
      <div className="cp-popup-head" style={{ background: LEVEL_COLORS[cp.level] }}>
        {cp.level_name}
      </div>
      <table>
        <tbody>
          {rows.map(([k, v]) => (
            <tr key={k}>
              <th>{k}</th>
              <td>{v}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {cp.load_rule && <p className="cp-rule">Load rule: {cp.load_rule}</p>}
    </div>
  )
}

function FocusCheckpoint({ focus, markers }: { focus: FocusTarget | null; markers: MarkerRegistry }) {
  const map = useMap()
  useEffect(() => {
    if (!focus) return
    const m = markers.get(`${focus.routeId}-${focus.index}`)
    if (!m) return
    map.flyTo(m.getLatLng(), Math.max(map.getZoom(), 8), { duration: 0.6 })
    const t = window.setTimeout(() => m.openPopup(), 650)
    return () => window.clearTimeout(t)
  }, [focus, map, markers])
  return null
}

interface LayersProps {
  plan: Plan
  selectedId: number
  onSelect: (id: number) => void
  markers: MarkerRegistry
}

/**
 * Everything that depends only on the plan and the selected route. Memoised so dragging the
 * forecast slider (which changes `hour` many times a second) never re-renders these layers.
 */
const RouteLayers = memo(function RouteLayers({ plan, selectedId, onSelect, markers }: LayersProps) {
  // Selected route last so it draws on top.
  const ordered = useMemo(
    () => [...plan.routes].sort((a, b) => Number(a.id === selectedId) - Number(b.id === selectedId)),
    [plan, selectedId],
  )
  const tagIcons = useMemo(() => plan.routes.map(routeTagIcon), [plan])
  const selected = plan.routes.find((r) => r.id === selectedId)

  const registerMarker = useCallback(
    (key: string) => (m: L.CircleMarker | null) => {
      if (m) markers.set(key, m)
      else markers.delete(key)
    },
    [markers],
  )

  return (
    <>
      <Pane name="routes" style={{ zIndex: 410 }}>
        {ordered.map((r) => {
          const sel = r.id === selectedId
          return (
            <Polyline
              key={`line-${r.id}`}
              positions={r.geometry}
              pathOptions={{
                color: ROUTE_COLORS[r.id],
                weight: sel ? 6 : 4,
                opacity: sel ? 0.95 : 0.45,
                dashArray: sel ? undefined : '8 8',
              }}
              eventHandlers={{ click: () => onSelect(r.id) }}
            >
              <Tooltip sticky pane="tooltipPane">
                Route {r.label}: {Math.round(r.summary.distance_mi)} mi · {fmtHours(r.summary.drive_hours)} driving ·
                Severe {Math.round(r.summary.severe_miles)} mi · High {Math.round(r.summary.high_miles)} mi
              </Tooltip>
            </Polyline>
          )
        })}
      </Pane>

      <Pane name="checkpoints" style={{ zIndex: 420 }}>
        {ordered.map((r) => {
          const sel = r.id === selectedId
          return r.checkpoints.map((cp) => (
            <CircleMarker
              key={`cp-${r.id}-${cp.index}`}
              ref={registerMarker(`${r.id}-${cp.index}`)}
              center={[cp.lat, cp.lon]}
              radius={sel ? 7 : 4}
              pathOptions={{
                color: '#fff',
                weight: sel ? 2 : 1,
                fillColor: LEVEL_COLORS[cp.level],
                fillOpacity: sel ? 1 : 0.7,
              }}
              eventHandlers={{ click: () => onSelect(r.id) }}
            >
              <Popup pane="popupPane">
                <CheckpointPopup cp={cp} label={r.label} />
              </Popup>
            </CircleMarker>
          ))
        })}
      </Pane>

      <Marker position={[plan.origin.lat, plan.origin.lon]} icon={ORIGIN_ICON}>
        <Tooltip>Origin: {plan.origin.label}</Tooltip>
      </Marker>
      <Marker position={[plan.destination.lat, plan.destination.lon]} icon={DEST_ICON}>
        <Tooltip>Destination: {plan.destination.label}</Tooltip>
      </Marker>

      {plan.routes.map((r, i) => (
        <Marker
          key={`tag-${r.id}`}
          position={r.geometry[Math.floor(r.geometry.length / 2)]}
          icon={tagIcons[i]}
          eventHandlers={{ click: () => onSelect(r.id) }}
        >
          <Tooltip direction="top">
            Route {r.label} · {Math.round(r.summary.distance_mi)} mi · arrive {fmtTime(r.summary.arrival)} · max{' '}
            {r.summary.max_level_name}
          </Tooltip>
        </Marker>
      ))}

      {selected?.summary.stops.map((s) => (
        <Marker
          key={`stop-${s.type}-${s.mile}`}
          position={[s.lat, s.lon]}
          icon={s.type === 'rest' ? REST_ICON : BREAK_ICON}
        >
          <Tooltip>
            {s.type === 'rest' ? '10-hour rest' : '30-minute break'} at mile {Math.round(s.mile)}, from{' '}
            {fmtTime(s.start)}
          </Tooltip>
        </Marker>
      ))}
    </>
  )
})

function TruckMarker({ plan, selectedId, hour }: { plan: Plan; selectedId: number; hour: number }) {
  const selected = plan.routes.find((r) => r.id === selectedId)
  const pos = selected ? truckPosition(selected.checkpoints, plan.departure, hour) : null
  if (!pos) return null
  return (
    <Marker position={[pos.lat, pos.lon]} icon={TRUCK_ICON} zIndexOffset={1000}>
      <Tooltip>
        {pos.done ? 'Arrived' : `Truck at mile ${Math.round(pos.mile)}`} at +{hour}h
      </Tooltip>
    </Marker>
  )
}

export default function MapView({ plan, selectedId, onSelect, heatmap, showHeat, hour, focus }: Props) {
  const markers = useRef<MarkerRegistry>(new Map()).current

  return (
    <MapContainer
      center={[39.5, -98.35]}
      zoom={4}
      className="map"
      preferCanvas
      zoomControl
      // Gentler mouse-wheel zoom: Leaflet's default jumps a whole level per wheel notch.
      zoomSnap={0.25}
      zoomDelta={0.5}
      wheelPxPerZoomLevel={180}
      wheelDebounceTime={60}
    >
      <TileLayer
        attribution='&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a> contributors'
        url="https://tile.openstreetmap.org/{z}/{x}/{y}.png"
        maxZoom={18}
      />
      <FitToPlan plan={plan} />
      {heatmap && showHeat && <HeatmapLayer data={heatmap} hour={hour} />}
      {plan && <RouteLayers plan={plan} selectedId={selectedId} onSelect={onSelect} markers={markers} />}
      {plan && <TruckMarker plan={plan} selectedId={selectedId} hour={hour} />}
      <FocusCheckpoint focus={focus} markers={markers} />
    </MapContainer>
  )
}
