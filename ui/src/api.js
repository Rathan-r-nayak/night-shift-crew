const API_BASE = 'http://localhost:8000'

async function request(path, options = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    let detail = `${res.status} ${res.statusText}`
    try {
      const data = await res.json()
      if (data?.detail) detail = typeof data.detail === 'string' ? data.detail : JSON.stringify(data.detail)
    } catch {
      // ignore non-JSON error body
    }
    const err = new Error(detail)
    err.status = res.status
    throw err
  }
  return res.json()
}

export function fetchStatus() {
  return request('/api/status')
}

export function fetchRuns() {
  return request('/api/runs')
}

export function fetchRun(runId) {
  return request(`/api/runs/${encodeURIComponent(runId)}`)
}

export function fetchRunLogs(runId, tail = 250) {
  return request(`/api/runs/${encodeURIComponent(runId)}/logs?tail=${tail}`)
}

export function startShift(payload) {
  return request('/api/runs/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function resumeShift(runId) {
  return request(`/api/runs/${encodeURIComponent(runId)}/resume`, {
    method: 'POST',
  })
}

export function stopShift() {
  return request('/api/runs/stop', {
    method: 'POST',
  })
}
