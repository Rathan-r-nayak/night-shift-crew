import { useState } from 'react'
import { Play, X, AlertTriangle } from 'lucide-react'

const INITIAL_FORM = {
  target: '../markdown',
  project: 'Rathan-r-nayak_markdown',
  base_branch: 'master',
  test_cmd: 'uv run python -m unittest',
  max_hours: 6.2,
  max_issues: 999,
  poll_interval: 300,
  retries: 2,
  push: true,
  pr: true,
  inhibit_sleep: true,
}

export default function StartShiftModal({ onClose, onSubmit }) {
  const [form, setForm] = useState(INITIAL_FORM)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  function update(field, value) {
    setForm((prev) => ({ ...prev, [field]: value }))
  }

  async function handleSubmit(e) {
    e.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      await onSubmit({
        ...form,
        max_hours: Number(form.max_hours),
        max_issues: Number(form.max_issues),
        poll_interval: Number(form.poll_interval),
        retries: Number(form.retries),
      })
      onClose()
    } catch (err) {
      setError(err.message || 'Failed to start shift')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="modal-backdrop" onClick={onClose} role="presentation">
      <div
        className="modal-card"
        onClick={(e) => e.stopPropagation()}
        role="dialog"
        aria-modal="true"
        aria-labelledby="start-shift-title"
      >
        <div className="modal-header">
          <div>
            <h2 id="start-shift-title">Start Unattended Shift</h2>
            <p className="modal-subtitle">
              Spawns a detached worker process via <code>POST /api/runs/start</code>
            </p>
          </div>
          <button
            type="button"
            className="icon-btn"
            onClick={onClose}
            aria-label="Close modal"
          >
            <X size={18} />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="modal-form">
          {error && (
            <div className="form-error" role="alert">
              <AlertTriangle size={16} />
              <span>{error}</span>
            </div>
          )}

          <div className="form-grid-2">
            <label className="field">
              <span>Target Repository Path</span>
              <input
                type="text"
                required
                value={form.target}
                onChange={(e) => update('target', e.target.value)}
              />
            </label>
            <label className="field">
              <span>SonarQube Project Key</span>
              <input
                type="text"
                required
                value={form.project}
                onChange={(e) => update('project', e.target.value)}
              />
            </label>
          </div>

          <div className="form-grid-2">
            <label className="field">
              <span>Base Branch</span>
              <input
                type="text"
                required
                value={form.base_branch}
                onChange={(e) => update('base_branch', e.target.value)}
              />
            </label>
            <label className="field">
              <span>Test Command</span>
              <input
                type="text"
                required
                value={form.test_cmd}
                onChange={(e) => update('test_cmd', e.target.value)}
              />
            </label>
          </div>

          <div className="form-grid-4">
            <label className="field">
              <span>Max Hours</span>
              <input
                type="number"
                step="0.1"
                min="0.1"
                required
                value={form.max_hours}
                onChange={(e) => update('max_hours', e.target.value)}
              />
            </label>
            <label className="field">
              <span>Max Issues</span>
              <input
                type="number"
                min="1"
                required
                value={form.max_issues}
                onChange={(e) => update('max_issues', e.target.value)}
              />
            </label>
            <label className="field">
              <span>Poll Interval (s)</span>
              <input
                type="number"
                min="0"
                required
                value={form.poll_interval}
                onChange={(e) => update('poll_interval', e.target.value)}
              />
            </label>
            <label className="field">
              <span>Retries</span>
              <input
                type="number"
                min="0"
                required
                value={form.retries}
                onChange={(e) => update('retries', e.target.value)}
              />
            </label>
          </div>

          <div className="toggle-row">
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={form.push}
                onChange={(e) => update('push', e.target.checked)}
              />
              <span>Push verified branches</span>
            </label>
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={form.pr}
                onChange={(e) => update('pr', e.target.checked)}
              />
              <span>Open GitHub PRs</span>
            </label>
            <label className="checkbox-field">
              <input
                type="checkbox"
                checked={form.inhibit_sleep}
                onChange={(e) => update('inhibit_sleep', e.target.checked)}
              />
              <span>Inhibit idle sleep</span>
            </label>
          </div>

          <div className="modal-actions">
            <button type="button" className="btn btn-secondary" onClick={onClose}>
              Cancel
            </button>
            <button type="submit" className="btn btn-primary" disabled={submitting}>
              <Play size={14} />
              <span>{submitting ? 'Starting…' : 'Launch Shift'}</span>
            </button>
          </div>
        </form>
      </div>
    </div>
  )
}
