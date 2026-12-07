import { LEVELS, LEVEL_COLORS, ROUTE_COLORS, fmtHours, fmtTime } from '../risk'
import type { Plan } from '../types'

interface Props {
  plan: Plan
  selectedId: number
  onSelect: (id: number) => void
}

export function RiskBar({ miles, total }: { miles: Record<string, number>; total: number }) {
  return (
    <div className="riskbar" role="img" aria-label={LEVELS.map((l) => `${l} ${Math.round(miles[l])} mi`).join(', ')}>
      {LEVELS.map((l, i) =>
        miles[l] > 0 ? (
          <span key={l} style={{ width: `${(miles[l] / total) * 100}%`, background: LEVEL_COLORS[i] }} />
        ) : null,
      )}
    </div>
  )
}

export default function RouteCards({ plan, selectedId, onSelect }: Props) {
  const routes = [...plan.routes].sort((a, b) => a.rank - b.rank)
  return (
    <div className="routes">
      <p className="recommendation">
        <strong>Recommended.</strong> {plan.recommendation}
      </p>
      {routes.map((r) => {
        const s = r.summary
        const stops = s.stops.filter((x) => x.type === 'rest').length
        return (
          <button
            key={r.id}
            className={`route-card${r.id === selectedId ? ' selected' : ''}${r.recommended ? ' best' : ''}`}
            onClick={() => onSelect(r.id)}
            style={{ borderLeftColor: ROUTE_COLORS[r.id] }}
          >
            <div className="rc-head">
              <span className="rc-label" style={{ background: ROUTE_COLORS[r.id] }}>
                {r.label}
              </span>
              <span className="rc-name" title={r.name}>
                via {r.name}
              </span>
              {r.recommended && <span className="badge">Best</span>}
            </div>
            <div className="rc-stats">
              <span>
                <b>{Math.round(s.distance_mi)}</b> mi
              </span>
              <span title="Driving time">
                <b>{fmtHours(s.drive_hours)}</b> driving
              </span>
              <span title="Includes hours-of-service breaks">
                arrive <b>{fmtTime(s.arrival)}</b>
              </span>
            </div>
            <RiskBar miles={s.miles_by_level} total={s.distance_mi} />
            <div className="rc-risk">
              <span>
                Severe <b>{Math.round(s.severe_miles)}</b> mi
              </span>
              <span>
                High <b>{Math.round(s.high_miles)}</b> mi
              </span>
              <span>
                Avg risk <b>{s.avg_risk.toFixed(2)}</b>
              </span>
              {s.no_travel_miles > 0 && (
                <span className="nt">
                  No Travel <b>{Math.round(s.no_travel_miles)}</b> mi
                </span>
              )}
            </div>
            {plan.hos && s.trip_hours > s.drive_hours && (
              <div className="rc-foot">
                Trip {fmtHours(s.trip_hours)} with {stops ? `${stops} overnight rest${stops > 1 ? 's' : ''} and ` : ''}
                breaks
              </div>
            )}
          </button>
        )
      })}
    </div>
  )
}
