import { useCallback, useEffect, useRef, useState } from 'react'
import {
  Play,
  RotateCcw,
  Square,
  LayoutDashboard,
  Terminal,
  FileText,
  Clock,
  Moon,
  AlertCircle,
} from 'lucide-react'
import {
  fetchStatus,
  fetchRuns,
  fetchRun,
  fetchRunLogs,
  startShift,
  resumeShift,
  stopShift,
} from './api.js'
import OverviewTab from './components/OverviewTab.jsx'
import ConsoleTab from './components/ConsoleTab.jsx'
import ReportTab from './components/ReportTab.jsx'
import StartShiftModal from './components/StartShiftModal.jsx'

export default function App() {
  const [status, setStatus] = useState({ running: false, active_run_id: null, pid: null })
  const [runs, setRuns] = useState([])
  const [selectedRunId, setSelectedRunId] = useState(null)
  const [runData, setRunData] = useState(null)
  const [logsData, setLogsData] = useState({ lines: [], total_lines: 0 })
  const [activeTab, setActiveTab] = useState('overview')
  const [modalOpen, setModalOpen] = useState(false)
  const [apiError, setApiError] = useState('')
  const [stopping, setStopping] = useState(false)
  const [resuming, setResuming] = useState(false)
  const selectedRunIdRef = useRef(selectedRunId)

  useEffect(() => {
    selectedRunIdRef.current = selectedRunId
  }, [selectedRunId])

  const loadSelectedRun = useCallback(async (runId) => {
    if (!runId) return
    const [detail, logs] = await Promise.all([
      fetchRun(runId),
      fetchRunLogs(runId, 250),
    ])
    setRunData(detail)
    setLogsData(logs)
  }, [])

  const refreshAll = useCallback(async (explicitRunId) => {
    try {
      const [statusRes, runsRes] = await Promise.all([fetchStatus(), fetchRuns()])
      setStatus(statusRes)
      setRuns(runsRes)
      setApiError('')

      const currentId = selectedRunIdRef.current
      const targetId =
        explicitRunId ??
        currentId ??
        statusRes.active_run_id ??
        runsRes[0]?.run_id ??
        null

      if (targetId && targetId !== currentId) {
        selectedRunIdRef.current = targetId
        setSelectedRunId(targetId)
      }
      if (targetId) {
        await loadSelectedRun(targetId)
      }
    } catch (err) {
      setApiError(err.message || 'Unable to reach FastAPI backend at http://localhost:8000')
    }
  }, [loadSelectedRun])

  useEffect(() => {
    refreshAll()
  }, [refreshAll])

  // Auto-refresh: 3s while running, 10s when idle
  useEffect(() => {
    const intervalMs = status.running ? 3000 : 10000
    const timer = setInterval(() => {
      refreshAll()
    }, intervalMs)
    const selectedRun = runs.find((run) => run.run_id === selectedRunId) || null
  const canResume = Boolean(
    !status.running &&
    selectedRunId &&
    selectedRun &&
    !selectedRun.has_report &&
    !resuming
  )

  return () => clearInterval(timer)
  }, [status.running, refreshAll])

  async function handleSelectRun(runId) {
    setSelectedRunId(runId)
    try {
      await loadSelectedRun(runId)
      setApiError('')
    } catch (err) {
      setApiError(err.message || 'Failed to load run')
    }
  }

  async function handleStartShift(payload) {
    await startShift(payload)
    await refreshAll()
  }

  async function handleResumeShift() {
    if (!selectedRunId) return
    setResuming(true)
    try {
      await resumeShift(selectedRunId)
      await refreshAll(selectedRunId)
    } catch (err) {
      setApiError(err.message || 'Failed to resume shift')
    } finally {
      setResuming(false)
    }
  }

  async function handleStopShift() {
    setStopping(true)
    try {
      await stopShift()
      await refreshAll()
    } catch (err) {
      setApiError(err.message || 'Failed to stop shift')
    } finally {
      setStopping(false)
    }
  }

  const selectedRun = runs.find((run) => run.run_id === selectedRunId) || null
  const canResume = Boolean(
    !status.running &&
    selectedRunId &&
    selectedRun &&
    !selectedRun.has_report &&
    !resuming
  )

  return (
    <div className="app-shell">
      <header className="top-header">
        <div className="brand">
          <div className="brand-icon">
            <Moon size={18} />
          </div>
          <div>
            <h1>Night Shift Crew</h1>
            <span className="brand-sub">Autonomous SonarQube Repair Console</span>
          </div>
        </div>

        <div className="header-controls">
          <div
            className={`live-pill ${status.running ? 'live-running' : 'live-idle'}`}
          >
            <span className={`pulse-dot ${status.running ? 'active' : ''}`} />
            <span>
              {status.running ? `RUNNING · PID ${status.pid}` : 'IDLE'}
            </span>
          </div>

          <button
            type="button"
            className="btn btn-primary"
            onClick={() => setModalOpen(true)}
            disabled={status.running}
          >
            <Play size={14} />
            <span>Start Shift</span>
          </button>

          <button
            type="button"
            className="btn btn-secondary"
            onClick={handleResumeShift}
            disabled={!canResume}
          >
            <RotateCcw size={13} />
            <span>{resuming ? 'Resuming…' : 'Resume Shift'}</span>
          </button>

          <button
            type="button"
            className="btn btn-danger"
            onClick={handleStopShift}
            disabled={!status.running || stopping}
          >
            <Square size={13} />
            <span>{stopping ? 'Stopping…' : 'Stop Shift'}</span>
          </button>
        </div>
      </header>

      <div className="workspace">
        <aside className="sidebar">
          <div className="sidebar-header">
            <Clock size={14} />
            <span>Build History</span>
            <span className="sidebar-count">{runs.length}</span>
          </div>

          <div className="run-list">
            {runs.length === 0 ? (
              <div className="sidebar-empty">No runs found in <code>runs/</code></div>
            ) : (
              runs.map((run) => {
                const isSelected = run.run_id === selectedRunId
                const fixed = run.summary?.fixed ?? 0
                const total = run.summary?.total ?? 0
                const selectedRun = runs.find((run) => run.run_id === selectedRunId) || null
  const canResume = Boolean(
    !status.running &&
    selectedRunId &&
    selectedRun &&
    !selectedRun.has_report &&
    !resuming
  )

  return (
                  <button
                    key={run.run_id}
                    type="button"
                    className={`run-item ${isSelected ? 'selected' : ''}`}
                    onClick={() => handleSelectRun(run.run_id)}
                  >
                    <div className="run-item-top">
                      <span className="run-id">{run.run_id}</span>
                      {run.is_active && (
                        <span className="running-chip">
                          <span className="pulse-dot active sm" />
                          RUNNING
                        </span>
                      )}
                    </div>
                    <div className="run-item-meta">
                      <span className="ratio-badge">
                        {fixed}/{total} fixed
                      </span>
                      <span className="run-date">
                        {run.started_at ? run.started_at.replace('T', ' ').slice(0, 16) : ''}
                      </span>
                    </div>
                  </button>
                )
              })
            )}
          </div>
        </aside>

        <main className="main-panel">
          {apiError && (
            <div className="banner-error" role="alert">
              <AlertCircle size={16} />
              <span>{apiError}</span>
            </div>
          )}

          <div className="tabs-bar">
            <div className="tabs-group">
              <button
                type="button"
                className={`tab-btn ${activeTab === 'overview' ? 'active' : ''}`}
                onClick={() => setActiveTab('overview')}
              >
                <LayoutDashboard size={15} />
                <span>Overview &amp; Charts</span>
              </button>
              <button
                type="button"
                className={`tab-btn ${activeTab === 'console' ? 'active' : ''}`}
                onClick={() => setActiveTab('console')}
              >
                <Terminal size={15} />
                <span>Live Console</span>
              </button>
              <button
                type="button"
                className={`tab-btn ${activeTab === 'report' ? 'active' : ''}`}
                onClick={() => setActiveTab('report')}
              >
                <FileText size={15} />
                <span>Morning Report</span>
              </button>
            </div>

            {selectedRunId && (
              <div className="selected-run-tag">
                Run: <code>{selectedRunId}</code> · refresh {status.running ? '3s' : '10s'}
              </div>
            )}
          </div>

          <div className="tab-content">
            {!selectedRunId ? (
              <div className="panel-card empty-hero">
                <p>Select a run from Build History or start a new shift.</p>
              </div>
            ) : activeTab === 'overview' ? (
              <OverviewTab runData={runData} />
            ) : activeTab === 'console' ? (
              <ConsoleTab logsData={logsData} />
            ) : (
              <ReportTab
                markdown={runData?.report_markdown || ''}
                isActive={Boolean(runData?.is_active)}
              />
            )}
          </div>
        </main>
      </div>

      {modalOpen && (
        <StartShiftModal
          onClose={() => setModalOpen(false)}
          onSubmit={handleStartShift}
        />
      )}
    </div>
  )
}
