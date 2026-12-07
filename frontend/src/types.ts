export type LevelName = 'Low' | 'Moderate' | 'High' | 'Severe' | 'No Travel'

export interface Place {
  lat: number
  lon: number
  label: string
}

export interface Checkpoint {
  index: number
  mile: number
  lat: number
  lon: number
  span_mi: number
  drive_s: number
  eta: string
  wind_mph: number
  gust_mph: number
  rain_in_hr: number
  snow_in_hr: number
  level: number
  level_name: LevelName
  score: number
  driver: 'wind' | 'rain' | 'snow' | 'none'
  load_rule: string | null
  levels: { wind: number; rain: number; snow: number }
}

export interface Stop {
  type: 'break' | 'rest'
  mile: number
  lat: number
  lon: number
  start: string
  duration_h: number
}

export interface RouteSummary {
  distance_mi: number
  drive_hours: number
  trip_hours: number
  arrival: string
  miles_by_level: Record<LevelName, number>
  no_travel_miles: number
  severe_miles: number
  high_miles: number
  avg_risk: number
  max_level: number
  max_level_name: LevelName
  worst_checkpoint: number
  stops: Stop[]
}

export interface RouteOption {
  id: number
  label: string
  name: string
  source: 'osrm' | 'via-point'
  geometry: [number, number][]
  checkpoints: Checkpoint[]
  summary: RouteSummary
  rank: number
  recommended: boolean
}

export interface Plan {
  plan_id: string
  origin: Place
  destination: Place
  departure: string
  load_lb: number
  interval_mi: 10 | 25 | 50
  hos: boolean
  routes: RouteOption[]
  recommended_id: number
  recommendation: string
  generated_at: string
}

export interface Heatmap {
  start: string
  forecast_start: string
  hours: number
  bounds: [[number, number], [number, number]]
  nx: number
  ny: number
  cell_mi: number
  cells: [number, number][]
  scores: number[][]
}

export interface PlanInput {
  origin: string
  destination: string
  departure: string // ISO with offset
  load_lb: number
  interval_mi: 10 | 25 | 50
  hos: boolean
}
