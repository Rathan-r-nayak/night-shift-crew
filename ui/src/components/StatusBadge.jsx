const STATUS_CLASS = {
  FIXED: 'badge-emerald',
  FAILED: 'badge-rose',
  GUARDRAIL_REJECTED: 'badge-amber',
  TIMED_OUT: 'badge-amber',
  NO_CHANGES: 'badge-slate',
}

export default function StatusBadge({ status }) {
  const cls = STATUS_CLASS[status] || 'badge-slate'
  return <span className={`status-badge ${cls}`}>{status || 'UNKNOWN'}</span>
}
