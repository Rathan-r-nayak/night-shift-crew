const API_BASE = 'http://localhost:8000'
const API_ORIGIN = new URL(API_BASE).origin
const RUN_ID_RE = /^[A-Za-z0-9_-]+$/

function sanitizeRunId(runId) {
  if (typeof runId !== 'string' || !RUN_ID_RE.test(runId)) {
    throw new Error(`Invalid run ID: ${String(runId)}`)
  }
  return encodeURIComponent(runId)
}

function buildApiUrl(path) {
  if (
    typeof path !== 'string' ||
    !path.startsWith('/api/') ||
    path.includes('..') ||
    path.includes('//') ||
    path.includes('://') ||
    path.includes('\\')
  ) {
    throw new Error(`Invalid API path: ${String(path)}`)
  }
  const url = new URL(path, API_BASE)
  if (url.origin !== API_ORIGIN || !url.pathname.startsWith('/api/')) {
    throw new Error(`Blocked unexpected API URL: ${url.href}`)
  }
  return url.toString()
}

async function request(path, options = {}) {
  const safeUrl = buildApiUrl(path)
  const res = await fetch(safeUrl, {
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
  return request(`/api/runs/${sanitizeRunId(runId)}`)
}

export function fetchRunLogs(runId, tail = 250) {
  const safeTail = Number.isInteger(tail) && tail >= 0 ? tail : 250
  return request(`/api/runs/${sanitizeRunId(runId)}/logs?tail=${safeTail}`)
}

export function startShift(payload) {
  return request('/api/runs/start', {
    method: 'POST',
    body: JSON.stringify(payload),
  })
}

export function resumeShift(runId) {
  return request(`/api/runs/${sanitizeRunId(runId)}/resume`, {
    method: 'POST',
  })
}

export function stopShift() {
  return request('/api/runs/stop', {
    method: 'POST',
  })
}
