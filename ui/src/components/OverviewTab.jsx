import { useState } from 'react'
import {
  CheckCircle2,
  ShieldAlert,
  Cpu,
  Wallet,
  ExternalLink,
} from 'lucide-react'
import {
  ResponsiveContainer,
  PieChart,
  Pie,
  Cell,
  Tooltip,
  Legend,
  BarChart,
  Bar,
  XAxis,
  YAxis,
  CartesianGrid,
} from 'recharts'
import StatusBadge from './StatusBadge.jsx'

const OUTCOME_COLORS = {
  FIXED: '#10b981',
  FAILED: '#f43f5e',
  GUARDRAIL_REJECTED: '#f59e0b',
  TIMED_OUT: '#fbbf24',
  NO_CHANGES: '#64748b',
}

function formatNum(value) {
  return Number(value || 0).toLocaleString()
}

function formatUsd(value) {
  return `$${Number(value || 0).toFixed(2)}`
}

export default function OverviewTab({ runData }) {
  const [barMetric, setBarMetric] = useState('tokens')
  const kpis = runData?.kpis || {}
  const issues = runData?.issues || []

  const rollbacks =
    Number(kpis.failed || 0) +
    Number(kpis.guardrail_rejected || 0) +
    Number(kpis.timed_out || 0) +
    Number(kpis.no_changes || 0)

  const totalTokens =
    Number(kpis.total_input_tokens || 0) + Number(kpis.total_output_tokens || 0)

  const outcomeData = [
    { name: 'FIXED', value: Number(kpis.fixed || 0) },
    { name: 'FAILED', value: Number(kpis.failed || 0) },
    { name: 'GUARDRAIL_REJECTED', value: Number(kpis.guardrail_rejected || 0) },
    { name: 'TIMED_OUT', value: Number(kpis.timed_out || 0) },
    { name: 'NO_CHANGES', value: Number(kpis.no_changes || 0) },
  ].filter((item) => item.value > 0)

  const barData = issues.map((item, idx) => {
    const shortRule = (item.rule || `issue-${idx + 1}`).replace(/^python:/, '')
    const inTok = Number(item.input_tokens || 0)
    const outTok = Number(item.output_tokens || 0)
    return {
      label: `${shortRule} #${idx + 1}`,
      rule: item.rule || 'unknown',
      file: `${item.file_path || ''}:${item.line ?? ''}`,
      tokens: inTok + outTok,
      duration: Number(Number(item.duration_sec || 0).toFixed(1)),
      status: item.status,
    }
  })

  return (
    <div className="overview-stack">
      <div className="kpi-grid">
        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-label">Verified PRs</span>
            <CheckCircle2 size={18} className="kpi-icon icon-emerald" />
          </div>
          <div className="kpi-value text-emerald">{formatNum(kpis.fixed)}</div>
          <div className="kpi-sub">
            of {formatNum(kpis.total)} tracked issues (3-Gate green)
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-label">Guardrails &amp; Rollbacks</span>
            <ShieldAlert size={18} className="kpi-icon icon-amber" />
          </div>
          <div className="kpi-value text-amber">{formatNum(rollbacks)}</div>
          <div className="kpi-sub">
            {formatNum(kpis.guardrail_rejected)} guardrail · {formatNum(kpis.timed_out)} timed out ·{' '}
            {formatNum(kpis.failed)} failed
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-label">Total Tokens</span>
            <Cpu size={18} className="kpi-icon icon-sky" />
          </div>
          <div className="kpi-value">{formatNum(totalTokens)}</div>
          <div className="kpi-sub">
            {formatNum(kpis.total_tool_calls)} tool calls ·{' '}
            {formatNum(kpis.total_input_tokens)} in / {formatNum(kpis.total_output_tokens)} out
          </div>
        </div>

        <div className="kpi-card">
          <div className="kpi-header">
            <span className="kpi-label">Local Cost</span>
            <Wallet size={18} className="kpi-icon icon-emerald" />
          </div>
          <div className="kpi-value text-emerald">{formatUsd(kpis.local_cost_usd)}</div>
          <div className="kpi-sub">
            RTX 5070 vs. {formatUsd(kpis.estimated_cloud_cost_saved_usd)} saved
          </div>
        </div>
      </div>

      <div className="charts-grid">
        <div className="panel-card">
          <div className="panel-header">
            <h3>Outcome Breakdown</h3>
          </div>
          <div className="chart-box">
            {outcomeData.length === 0 ? (
              <div className="empty-state">No recorded issue outcomes yet.</div>
            ) : (
              <ResponsiveContainer width="100%" height={260}>
                <PieChart>
                  <Pie
                    data={outcomeData}
                    dataKey="value"
                    nameKey="name"
                    cx="50%"
                    cy="50%"
                    innerRadius={62}
                    outerRadius={96}
                    paddingAngle={3}
                    stroke="#0f172a"
                    strokeWidth={2}
                  >
                    {outcomeData.map((entry) => (
                      <Cell
                        key={entry.name}
                        fill={OUTCOME_COLORS[entry.name] || '#64748b'}
                      />
                    ))}
                  </Pie>
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: '8px',
                      color: '#f1f5f9',
                      fontSize: '12px',
                    }}
                  />
                  <Legend
                    wrapperStyle={{ fontSize: '11px', color: '#94a3b8' }}
                  />
                </PieChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>

        <div className="panel-card">
          <div className="panel-header">
            <h3>Tokens &amp; Duration by Issue</h3>
            <div className="segmented-control">
              <button
                type="button"
                className={barMetric === 'tokens' ? 'active' : ''}
                onClick={() => setBarMetric('tokens')}
              >
                Tokens
              </button>
              <button
                type="button"
                className={barMetric === 'duration' ? 'active' : ''}
                onClick={() => setBarMetric('duration')}
              >
                Duration (s)
              </button>
            </div>
          </div>
          <div className="chart-box">
            {barData.length === 0 ? (
              <div className="empty-state">No issue metrics recorded yet.</div>
            ) : (
              <ResponsiveContainer width="100%" height={260}>
                <BarChart data={barData} margin={{ top: 8, right: 16, left: 4, bottom: 20 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#1e293b" />
                  <XAxis
                    dataKey="label"
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    angle={-20}
                    textAnchor="end"
                    height={46}
                  />
                  <YAxis
                    tick={{ fill: '#94a3b8', fontSize: 11 }}
                    tickFormatter={(v) =>
                      barMetric === 'tokens' && v >= 1000
                        ? `${Math.round(v / 1000)}k`
                        : `${v}`
                    }
                  />
                  <Tooltip
                    contentStyle={{
                      backgroundColor: '#0f172a',
                      border: '1px solid #334155',
                      borderRadius: '8px',
                      color: '#f1f5f9',
                      fontSize: '12px',
                    }}
                    formatter={(value) =>
                      barMetric === 'tokens'
                        ? [`${formatNum(value)} tokens`, 'Total Tokens']
                        : [`${value}s`, 'Duration']
                    }
                  />
                  <Bar
                    dataKey={barMetric}
                    fill={barMetric === 'tokens' ? '#38bdf8' : '#a78bfa'}
                    radius={[5, 5, 0, 0]}
                  />
                </BarChart>
              </ResponsiveContainer>
            )}
          </div>
        </div>
      </div>

      <div className="panel-card">
        <div className="panel-header">
          <h3>Issue Log</h3>
          <span className="panel-count">{issues.length} records</span>
        </div>
        <div className="table-wrap">
          {issues.length === 0 ? (
            <div className="empty-state">No issues logged for this run.</div>
          ) : (
            <table className="data-table">
              <thead>
                <tr>
                  <th>Status</th>
                  <th>Rule</th>
                  <th>File:Line</th>
                  <th className="num">Attempts</th>
                  <th className="num">Duration</th>
                  <th className="num">Tokens (In/Out)</th>
                  <th>Branch / PR</th>
                  <th>Notes / Error</th>
                </tr>
              </thead>
              <tbody>
                {issues.map((issue) => (
                  <tr key={issue.key || `${issue.rule}-${issue.file_path}-${issue.line}`}>
                    <td>
                      <StatusBadge status={issue.status} />
                    </td>
                    <td>
                      <code className="code-pill">{issue.rule}</code>
                    </td>
                    <td className="mono cell-nowrap">
                      {issue.file_path}:{issue.line ?? '-'}
                    </td>
                    <td className="num">{issue.attempts ?? '-'}</td>
                    <td className="num">{Number(issue.duration_sec || 0).toFixed(1)}s</td>
                    <td className="num mono cell-nowrap">
                      {formatNum(issue.input_tokens)} / {formatNum(issue.output_tokens)}
                    </td>
                    <td className="cell-nowrap">
                      {issue.pr_url ? (
                        <a
                          href={issue.pr_url}
                          target="_blank"
                          rel="noreferrer"
                          className="pr-link"
                        >
                          PR <ExternalLink size={12} />
                        </a>
                      ) : (
                        <code className="code-subtle">{issue.branch || '-'}</code>
                      )}
                    </td>
                    <td className="notes-cell">
                      {issue.error || (issue.status === 'FIXED' ? `Verified (${issue.test_runner || 'test suite'})` : '—')}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </div>
      </div>
    </div>
  )
}
