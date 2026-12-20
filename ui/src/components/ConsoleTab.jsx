import { useEffect, useRef, useState } from 'react'
import { Terminal } from 'lucide-react'

export default function ConsoleTab({ logsData }) {
  const [autoScroll, setAutoScroll] = useState(true)
  const endRef = useRef(null)
  const lines = logsData?.lines || []
  const totalLines = logsData?.total_lines ?? lines.length
  const startLineNum = Math.max(1, totalLines - lines.length + 1)

  useEffect(() => {
    if (autoScroll && endRef.current) {
      endRef.current.scrollIntoView({ behavior: 'smooth', block: 'end' })
    }
  }, [lines.length, totalLines, autoScroll])

  return (
    <div className="panel-card console-card">
      <div className="panel-header">
        <div className="panel-title-row">
          <Terminal size={16} className="icon-emerald" />
          <h3>Live Console</h3>
          <span className="panel-count">
            showing {lines.length} of {totalLines} lines
          </span>
        </div>
        <label className="checkbox-field compact">
          <input
            type="checkbox"
            checked={autoScroll}
            onChange={(e) => setAutoScroll(e.target.checked)}
          />
          <span>Auto-scroll</span>
        </label>
      </div>

      <div className="terminal-body" role="log" aria-live="polite">
        {lines.length === 0 ? (
          <div className="empty-state">No log output yet for this run.</div>
        ) : (
          lines.map((line, idx) => (
            <div className="log-line" key={`${startLineNum + idx}-${idx}`}>
              <span className="line-no">{startLineNum + idx}</span>
              <span className="line-text">{line}</span>
            </div>
          ))
        )}
        <div ref={endRef} />
      </div>
    </div>
  )
}
