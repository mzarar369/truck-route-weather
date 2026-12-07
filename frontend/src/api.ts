import type { Heatmap, Place, Plan, PlanInput } from './types'

async function request<T>(url: string, init?: RequestInit, signal?: AbortSignal): Promise<T> {
  let res: Response
  try {
    res = await fetch(url, { ...init, signal })
  } catch (e) {
    if ((e as Error).name === 'AbortError') throw e
    throw new Error('Cannot reach the server. Check your connection and try again.')
  }
  const body = await res.json().catch(() => ({}))
  if (!res.ok) throw new Error(body.error || `Request failed (${res.status})`)
  return body as T
}

export const fetchPlan = (input: PlanInput, signal?: AbortSignal) =>
  request<Plan>(
    '/api/plan',
    {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    },
    signal,
  )

export const fetchHeatmap = (planId: string, signal?: AbortSignal) =>
  request<Heatmap>(`/api/heatmap/${planId}`, undefined, signal)

export const fetchSuggestions = (q: string, signal?: AbortSignal) =>
  request<{ results: Place[] }>(`/api/suggest?q=${encodeURIComponent(q)}`, undefined, signal).then((r) => r.results)
