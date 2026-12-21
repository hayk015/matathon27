import React, { useEffect, useMemo, useState } from 'react'
import { apiFetch, aiUrl, getStoredAuth, setStoredAuth } from './api'
import { BarComparisonChart, SparklineChart, TopologyPreview } from './components/Charts'

const NAV_ITEMS = [
  { id: 'overview', label: 'Overview' },
  { id: 'monitoring', label: 'Live Monitoring' },
  { id: 'analysis', label: 'Congestion Analysis' },
  { id: 'predictions', label: 'AI Predictions' },
  { id: 'optimization', label: 'Optimization Engine' },
  { id: 'comparison', label: 'Algorithm Comparison' },
  { id: 'recommendations', label: 'Recommendations' },
  { id: 'experiments', label: 'Experiments & History' },
  { id: 'integrations', label: 'Integrations' },
  { id: 'settings', label: 'Settings' },
]

function statusBadgeClass(status) {
  const s = String(status || '').toLowerCase()
  if (s.includes('critical') || s.includes('reject') || s.includes('high')) return 'badge badge-critical'
  if (s.includes('warning') || s.includes('moderate') || s.includes('pending') || s.includes('rolled')) return 'badge badge-warning'
  if (s.includes('healthy') || s.includes('applied') || s.includes('connected') || s.includes('low')) return 'badge badge-healthy'
  return 'badge badge-info'
}

export default function App() {
  const [tab, setTab] = useState('overview')
  const [auth, setAuth] = useState(getStoredAuth)
  const [loginOpen, setLoginOpen] = useState(false)
  const [loginForm, setLoginForm] = useState({ username: 'admin', password: 'recon-admin-2026' })
  const [banner, setBanner] = useState(null)
  const [loading, setLoading] = useState(false)

  // Shared live state
  const [clients, setClients] = useState([])
  const [selectedClient, setSelectedClient] = useState('')
  const [overview, setOverview] = useState(null)
  const [history, setHistory] = useState([])
  const [horizon, setHorizon] = useState(5)
  const [predData, setPredData] = useState(null)
  const [modelEvals, setModelEvals] = useState([])
  const [recommendations, setRecommendations] = useState([])
  const [experiments, setExperiments] = useState([])
  const [integrationsData, setIntegrationsData] = useState(null)
  const [settingsData, setSettingsData] = useState(null)
  const [auditLogs, setAuditLogs] = useState([])

  // Interactive analysis / simulation / optimization state
  const [analysisInputs, setAnalysisInputs] = useState({
    bandwidth_utilization_pct: 35,
    latency_ms: 18,
    packet_loss_pct: 0.1,
    cpu_utilization_pct: 96,
    ram_utilization_pct: 54,
    db_response_time_ms: 25,
    db_pool_usage_pct: 30,
    server_response_time_ms: 210,
    active_connections: 110,
    network_queue_length: 8,
    requests_per_second: 140,
    app_error_rate_pct: 1.5,
    has_alternative_paths: true,
  })
  const [analysisResult, setAnalysisResult] = useState(null)

  const [simCfg, setSimCfg] = useState({
    num_nodes: 8,
    num_links: 14,
    base_capacity_mbps: 100,
    traffic_intensity: 0.9,
    concurrent_users: 45,
    simulation_duration_sec: 12,
    congestion_threshold_pct: 80,
    traffic_pattern: 'sudden_spike',
    seed: 42,
  })
  const [simPreview, setSimPreview] = useState(null)
  const [optAlgorithm, setOptAlgorithm] = useState('') // empty = Adaptive
  const [optIterations, setOptIterations] = useState(30)
  const [optResult, setOptResult] = useState(null)
  const [compResult, setCompResult] = useState(null)
  const [selectedRecCompare, setSelectedRecCompare] = useState(null)

  function showNotice(msg, kind = 'info') {
    setBanner({ msg, kind })
    setTimeout(() => setBanner(null), 5500)
  }

  async function refreshCore() {
    try {
      const q = selectedClient ? `?client_id=${encodeURIComponent(selectedClient)}` : ''
      const [ov, cl, hist, recs] = await Promise.all([
        apiFetch(`/api/overview${q}`),
        apiFetch('/api/telemetry/clients'),
        apiFetch(`/api/telemetry/history${q}${q ? '&' : '?'}limit=40`),
        apiFetch('/api/recommendations'),
      ])
      setOverview(ov)
      setClients(cl.clients || [])
      setHistory(hist.samples || [])
      setRecommendations(recs.recommendations || [])
    } catch (err) {
      showNotice(err.message, 'critical')
    }
  }

  async function refreshTabExtras(activeTab) {
    try {
      if (activeTab === 'predictions') {
        const q = selectedClient ? `&client_id=${encodeURIComponent(selectedClient)}` : ''
        const [p, m] = await Promise.all([
          apiFetch(`/api/predictions/latest?horizon_minutes=${horizon}${q}`),
          apiFetch('/api/predictions/models'),
        ])
        setPredData(p)
        setModelEvals(m.evaluations || [])
      } else if (activeTab === 'experiments') {
        const ex = await apiFetch('/api/experiments')
        setExperiments(ex.experiments || [])
      } else if (activeTab === 'integrations') {
        const ig = await apiFetch('/api/integrations')
        setIntegrationsData(ig)
      } else if (activeTab === 'settings') {
        const st = await apiFetch('/api/settings')
        setSettingsData(st)
        if (auth.token) {
          const au = await apiFetch('/api/audit-logs')
          setAuditLogs(au.logs || [])
        }
      }
    } catch (err) {
      showNotice(err.message, 'warning')
    }
  }

  useEffect(() => {
    refreshCore()
    const timer = setInterval(refreshCore, 3500)
    return () => clearInterval(timer)
  }, [selectedClient])

  useEffect(() => {
    refreshTabExtras(tab)
  }, [tab, horizon, selectedClient, auth.token])

  async function handleLogin(e) {
    e.preventDefault()
    try {
      const res = await apiFetch('/api/auth/login', {
        method: 'POST',
        body: JSON.stringify(loginForm),
      })
      const userObj = { username: res.username, role: res.role }
      setStoredAuth(res.access_token, userObj)
      setAuth({ token: res.access_token, user: userObj })
      setLoginOpen(false)
      showNotice(`Signed in as ${res.username} (${res.role})`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    }
  }

  function handleLogout() {
    setStoredAuth(null, null)
    setAuth({ token: null, user: null })
    showNotice('Signed out', 'info')
  }

  function requireAuthPrompt() {
    if (!auth.token) {
      setLoginOpen(true)
      showNotice('Please sign in (operator or admin) to perform control actions.', 'warning')
      return false
    }
    return true
  }

  async function runCustomAnalysis() {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      const { has_alternative_paths, ...feats } = analysisInputs
      const res = await apiFetch('/api/diagnosis/analyze', {
        method: 'POST',
        body: JSON.stringify({
          client_id: selectedClient || 'diagnostic-probe',
          horizon_minutes: horizon,
          has_alternative_paths,
          features_override: feats,
          sim_config: simCfg,
        }),
      })
      setAnalysisResult(res)
      await refreshCore()
      showNotice(`Diagnosis complete: ${res.diagnosis.primary_bottleneck}`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function runLiveClientAnalysis() {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      const res = await apiFetch('/api/diagnosis/analyze', {
        method: 'POST',
        body: JSON.stringify({
          client_id: selectedClient || undefined,
          horizon_minutes: horizon,
          has_alternative_paths: true,
        }),
      })
      setAnalysisResult(res)
      await refreshCore()
      showNotice(`Analyzed live telemetry: ${res.diagnosis.primary_bottleneck}`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function runSimulationPreview() {
    setLoading(true)
    try {
      const res = await apiFetch('/api/simulation/run', {
        method: 'POST',
        body: JSON.stringify(simCfg),
      })
      setSimPreview(res)
      showNotice('SimPy + NetworkX simulation completed.', 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function runOptimization() {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      const res = await apiFetch('/api/optimization/run', {
        method: 'POST',
        body: JSON.stringify({
          sim_config: simCfg,
          algorithm: optAlgorithm || null,
          iterations: Number(optIterations),
          population_size: 16,
        }),
      })
      setOptResult(res)
      showNotice(`Optimization completed using ${res.result.algorithm}`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function runComparison() {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      const res = await apiFetch('/api/optimization/compare', {
        method: 'POST',
        body: JSON.stringify({
          sim_config: simCfg,
          iterations: Number(optIterations),
          population_size: 14,
        }),
      })
      setCompResult(res)
      showNotice(`Compared all 6 algorithms + Adaptive (${res.adaptive_selection.selected_algorithm})`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function handleRecAction(recId, action) {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      const res = await apiFetch(`/api/recommendations/${recId}/${action}`, {
        method: 'POST',
        body: JSON.stringify({ notes: `Triggered via dashboard (${action})` }),
      })
      await refreshCore()
      if (action === 'approve') {
        showNotice(`Approved & processed ${recId} (${res.execution?.message || 'done'})`, 'healthy')
      } else {
        showNotice(`Action '${action}' completed for ${recId}`, 'info')
      }
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function handleTrainModels(source) {
    if (!requireAuthPrompt()) return
    setLoading(true)
    try {
      await apiFetch('/api/predictions/train', {
        method: 'POST',
        body: JSON.stringify({ source, horizon_minutes: horizon }),
      })
      await refreshTabExtras('predictions')
      showNotice(`Retrained ML models from ${source}`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function handleCsvUpload(e) {
    const file = e.target.files?.[0]
    if (!file || !requireAuthPrompt()) return
    setLoading(true)
    try {
      const fd = new FormData()
      fd.append('file', file)
      await apiFetch(`/api/predictions/upload-csv?horizon_minutes=${horizon}`, {
        method: 'POST',
        body: fd,
      })
      await refreshTabExtras('predictions')
      showNotice(`Trained congestion model from CSV: ${file.name}`, 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  async function handleSaveSettings() {
    if (!requireAuthPrompt() || !settingsData) return
    setLoading(true)
    try {
      const updated = await apiFetch('/api/settings', {
        method: 'PUT',
        body: JSON.stringify(settingsData),
      })
      setSettingsData(updated)
      showNotice('Configuration saved.', 'healthy')
    } catch (err) {
      showNotice(err.message, 'critical')
    } finally {
      setLoading(false)
    }
  }

  const series = useMemo(() => {
    return {
      bw: history.map((h) => h.metrics?.network?.bandwidth_utilization_pct || 0),
      lat: history.map((h) => h.metrics?.network?.latency_ms || 0),
      cpu: history.map((h) => h.metrics?.server?.cpu_utilization_pct || 0),
      ram: history.map((h) => h.metrics?.server?.ram_utilization_pct || 0),
    }
  }, [history])

  const pendingCount = recommendations.filter((r) => r.status === 'pending').length

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-mark">R</div>
          <div>
            <div className="brand-title">RECON AI</div>
            <div className="brand-sub">Congestion Intelligence</div>
          </div>
        </div>
        {NAV_ITEMS.map((item) => (
          <button
            key={item.id}
            className={`nav-btn ${tab === item.id ? 'active' : ''}`}
            onClick={() => setTab(item.id)}
          >
            <span>{item.label}</span>
            {item.id === 'recommendations' && pendingCount > 0 && (
              <span className="badge badge-warning">{pendingCount}</span>
            )}
          </button>
        ))}
      </aside>

      <div className="main-area">
        <header className="topbar">
          <div>
            <h1 className="topbar-title">
              {NAV_ITEMS.find((n) => n.id === tab)?.label || 'RECON AI'}
            </h1>
          </div>
          <div className="topbar-actions">
            <select
              value={selectedClient}
              onChange={(e) => setSelectedClient(e.target.value)}
              style={{ padding: '7px 10px', borderRadius: 9, border: '1px solid var(--border)', fontSize: 13 }}
            >
              <option value="">All / Latest Client</option>
              {clients.map((c) => (
                <option key={c.client_id} value={c.client_id}>
                  {c.client_id} ({c.client_type})
                </option>
              ))}
            </select>
            {overview && (
              <span className="badge badge-aqua">Mode: {overview.deployment_mode}</span>
            )}
            {auth.user ? (
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span className="badge badge-info">
                  {auth.user.username} ({auth.user.role})
                </span>
                <button className="btn" onClick={handleLogout}>Sign Out</button>
              </div>
            ) : (
              <button className="btn btn-primary" onClick={() => setLoginOpen(true)}>
                Sign In
              </button>
            )}
          </div>
        </header>

        <main className="content">
          {banner && (
            <div className={`alert-box ${statusBadgeClass(banner.kind)}`} style={{ display: 'flex', justifyContent: 'space-between', width: '100%', borderRadius: 10, padding: '10px 14px' }}>
              <span>{banner.msg}</span>
            </div>
          )}

          {/* 1. OVERVIEW */}
          {tab === 'overview' && overview && (
            <>
              <div className="grid-4">
                <div className="card">
                  <div className="kpi-label">Network Status</div>
                  <div className="kpi-value">
                    <span className={statusBadgeClass(overview.network_status)} style={{ fontSize: 16 }}>
                      {overview.network_status}
                    </span>
                  </div>
                  <div className="kpi-sub">Severity: <strong>{overview.congestion_severity}</strong> | Client: {overview.client_id}</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Predicted Congestion Risk</div>
                  <div className="kpi-value">{(overview.predicted_congestion_risk * 100).toFixed(1)}%</div>
                  <div className="kpi-sub">{overview.prediction?.potential_congestion_window}</div>
                </div>
                <div className="card">
                  <div className="kpi-label">Bandwidth / Latency / Loss</div>
                  <div className="kpi-value">{overview.bandwidth_utilization_pct.toFixed(1)}%</div>
                  <div className="kpi-sub">
                    Latency {overview.latency_ms.toFixed(1)} ms | Loss {overview.packet_loss_pct.toFixed(2)}%
                  </div>
                </div>
                <div className="card">
                  <div className="kpi-label">Server CPU / RAM</div>
                  <div className="kpi-value">
                    {overview.cpu_utilization_pct.toFixed(1)}% / {overview.ram_utilization_pct.toFixed(1)}%
                  </div>
                  <div className="kpi-sub">Active Connections: {overview.active_connections}</div>
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <div className="card-header">
                    <h2 className="card-title">Current Root-Cause Bottleneck</h2>
                    <span className="badge badge-info">
                      Conf: {(overview.bottleneck_confidence * 100).toFixed(0)}%
                    </span>
                  </div>
                  <div style={{ fontSize: 18, fontWeight: 700, marginBottom: 8 }}>
                    {overview.current_bottleneck}
                  </div>
                  <p style={{ color: 'var(--text-secondary)', fontSize: 13.5, margin: '0 0 10px' }}>
                    {overview.diagnosis?.rerouting_explanation}
                  </p>
                  <button className="btn btn-primary" disabled={loading} onClick={runLiveClientAnalysis}>
                    Run Full Diagnosis &amp; Recommendation
                  </button>
                </div>

                <div className="card">
                  <div className="card-header">
                    <h2 className="card-title">Latest Recommendation (Approval-Gated)</h2>
                    {overview.latest_recommendation && (
                      <span className={statusBadgeClass(overview.latest_recommendation.status)}>
                        {overview.latest_recommendation.status}
                      </span>
                    )}
                  </div>
                  {overview.latest_recommendation ? (
                    <div>
                      <div style={{ fontWeight: 600, marginBottom: 6 }}>
                        {overview.latest_recommendation.recommended_action}
                      </div>
                      <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 10 }}>
                        {overview.latest_recommendation.expected_improvement?.summary}
                      </div>
                      <button className="btn" onClick={() => setTab('recommendations')}>
                        Review &amp; Approve in Recommendations
                      </button>
                    </div>
                  ) : (
                    <div style={{ color: 'var(--text-muted)', fontSize: 13 }}>
                      No corrective actions queued yet. Click "Run Full Diagnosis &amp; Recommendation" when needed.
                    </div>
                  )}
                </div>
              </div>

              <div className="grid-2">
                <div className="card">
                  <SparklineChart data={series.bw} label="Live Bandwidth Utilization" unit="%" color="#0284c7" />
                </div>
                <div className="card">
                  <SparklineChart data={series.cpu} label="Live Server CPU Utilization" unit="%" color="#0891b2" />
                </div>
              </div>
            </>
          )}

          {/* 2. LIVE MONITORING */}
          {tab === 'monitoring' && (
            <>
              <div className="grid-2">
                <div className="card">
                  <SparklineChart data={series.lat} label="Network Latency (ms)" unit=" ms" color="#0284c7" />
                </div>
                <div className="card">
                  <SparklineChart data={series.ram} label="Server RAM Utilization (%)" unit="%" color="#16a34a" />
                </div>
              </div>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Actual Collected Measurements ({history.length} recent samples)</h2>
                  <button className="btn" onClick={refreshCore}>Refresh Now</button>
                </div>
                <div style={{ overflowX: 'auto' }}>
                  <table className="data-table">
                    <thead>
                      <tr>
                        <th>Timestamp</th>
                        <th>Client</th>
                        <th>BW %</th>
                        <th>Up / Down Mbps</th>
                        <th>Latency</th>
                        <th>Loss %</th>
                        <th>CPU %</th>
                        <th>RAM %</th>
                        <th>Conns</th>
                      </tr>
                    </thead>
                    <tbody>
                      {history.slice().reverse().slice(0, 20).map((row) => {
                        const n = row.metrics?.network || {}
                        const s = row.metrics?.server || {}
                        return (
                          <tr key={row.id}>
                            <td className="mono">{(row.timestamp || '').slice(11, 19)}</td>
                            <td>{row.client_id}</td>
                            <td>{Number(n.bandwidth_utilization_pct || 0).toFixed(2)}%</td>
                            <td>{Number(n.upload_mbps || 0).toFixed(3)} / {Number(n.download_mbps || 0).toFixed(3)}</td>
                            <td>{Number(n.latency_ms || 0).toFixed(2)} ms</td>
                            <td>{Number(n.packet_loss_pct || 0).toFixed(2)}%</td>
                            <td>{Number(s.cpu_utilization_pct || 0).toFixed(1)}%</td>
                            <td>{Number(s.ram_utilization_pct || 0).toFixed(1)}%</td>
                            <td>{n.active_connections ?? 0}</td>
                          </tr>
                        )
                      })}
                    </tbody>
                  </table>
                </div>
              </div>
            </>
          )}

          {/* 3. CONGESTION ANALYSIS */}
          {tab === 'analysis' && (
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Root-Cause Bottleneck Analyzer (Network vs Server vs DB vs App)</h2>
                <div style={{ display: 'flex', gap: 8 }}>
                  <button
                    className="btn"
                    onClick={() =>
                      setAnalysisInputs({
                        ...analysisInputs,
                        bandwidth_utilization_pct: 35,
                        cpu_utilization_pct: 98,
                        ram_utilization_pct: 58,
                        db_response_time_ms: 25,
                        packet_loss_pct: 0.1,
                        latency_ms: 19,
                      })
                    }
                  >
                    Preset: CPU Overload (98% CPU / 35% Net)
                  </button>
                  <button
                    className="btn"
                    onClick={() =>
                      setAnalysisInputs({
                        ...analysisInputs,
                        bandwidth_utilization_pct: 91,
                        cpu_utilization_pct: 46,
                        ram_utilization_pct: 52,
                        db_response_time_ms: 28,
                        packet_loss_pct: 3.4,
                        latency_ms: 155,
                      })
                    }
                  >
                    Preset: Network Congestion
                  </button>
                </div>
              </div>

              <div className="form-row" style={{ marginBottom: 14 }}>
                {[
                  ['bandwidth_utilization_pct', 'Bandwidth %'],
                  ['latency_ms', 'Latency (ms)'],
                  ['packet_loss_pct', 'Packet Loss %'],
                  ['cpu_utilization_pct', 'CPU %'],
                  ['ram_utilization_pct', 'RAM %'],
                  ['db_response_time_ms', 'DB Latency (ms)'],
                  ['db_pool_usage_pct', 'DB Pool %'],
                  ['server_response_time_ms', 'App Resp (ms)'],
                  ['active_connections', 'Active Conns'],
                  ['network_queue_length', 'Queue Len'],
                ].map(([key, label]) => (
                  <div className="field" key={key}>
                    <label>{label}</label>
                    <input
                      type="number"
                      step="0.1"
                      value={analysisInputs[key]}
                      onChange={(e) =>
                        setAnalysisInputs({ ...analysisInputs, [key]: Number(e.target.value) })
                      }
                    />
                  </div>
                ))}
                <div className="field">
                  <label>Alt Paths Available</label>
                  <select
                    value={String(analysisInputs.has_alternative_paths)}
                    onChange={(e) =>
                      setAnalysisInputs({ ...analysisInputs, has_alternative_paths: e.target.value === 'true' })
                    }
                  >
                    <option value="true">Yes (Multi-path)</option>
                    <option value="false">No (Single-path)</option>
                  </select>
                </div>
              </div>

              <button className="btn btn-primary" disabled={loading} onClick={runCustomAnalysis}>
                Diagnose &amp; Generate Action Plan
              </button>

              {analysisResult && (
                <div style={{ marginTop: 18 }} className="grid-2">
                  <div className="alert-box">
                    <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 6 }}>
                      Bottleneck: {analysisResult.diagnosis.primary_bottleneck}
                    </div>
                    <p style={{ margin: '0 0 8px' }}>{analysisResult.diagnosis.rerouting_explanation}</p>
                    <ul style={{ margin: 0, paddingLeft: 18 }}>
                      {analysisResult.diagnosis.evidence.map((ev, i) => (
                        <li key={i}>{ev}</li>
                      ))}
                    </ul>
                  </div>
                  <div className="alert-box">
                    <div style={{ fontWeight: 700, fontSize: 15, marginBottom: 6 }}>
                      Recommended Action ({analysisResult.recommendation.id})
                    </div>
                    <div><strong>Action:</strong> {analysisResult.recommendation.recommended_action}</div>
                    <div><strong>Category:</strong> {analysisResult.recommendation.action_category}</div>
                    <div><strong>Risk:</strong> {analysisResult.recommendation.risk_level} | <strong>Cost:</strong> {analysisResult.recommendation.estimated_cost}</div>
                    <div><strong>Rollback:</strong> {analysisResult.recommendation.rollback_method}</div>
                  </div>
                </div>
              )}
            </div>
          )}

          {/* 4. AI PREDICTIONS */}
          {tab === 'predictions' && (
            <>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Congestion Prediction &amp; Anomaly Detection</h2>
                  <div style={{ display: 'flex', gap: 8, alignItems: 'center', flexWrap: 'wrap' }}>
                    <label style={{ fontSize: 12.5 }}>Horizon:</label>
                    {[1, 5, 10].map((h) => (
                      <button
                        key={h}
                        className={`btn ${horizon === h ? 'btn-primary' : ''}`}
                        onClick={() => setHorizon(h)}
                      >
                        {h} min
                      </button>
                    ))}
                    <button className="btn" disabled={loading} onClick={() => handleTrainModels('csv_reproducible')}>
                      Train Reproducible Baseline
                    </button>
                    <button className="btn" disabled={loading} onClick={() => handleTrainModels('live_db')}>
                      Retrain on Live Telemetry
                    </button>
                    <label className="btn" style={{ display: 'inline-block' }}>
                      Import CSV
                      <input type="file" accept=".csv" style={{ display: 'none' }} onChange={handleCsvUpload} />
                    </label>
                  </div>
                </div>

                {predData && (
                  <div className="grid-2">
                    <div className="alert-box">
                      <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 6 }}>
                        <strong>Congestion Probability ({predData.current_prediction.horizon_minutes}m)</strong>
                        <span className={statusBadgeClass(predData.current_prediction.is_synthetic_only ? 'warning' : 'healthy')}>
                          {predData.current_prediction.is_synthetic_only ? 'Synthetic Baseline Data' : 'Live / CSV Data'}
                        </span>
                      </div>
                      <div className="kpi-value">
                        {(predData.current_prediction.congestion_probability * 100).toFixed(1)}%
                      </div>
                      <div className="kpi-sub">
                        Model: {predData.current_prediction.selected_model} ({predData.current_prediction.model_version}) |
                        Confidence: {(predData.current_prediction.confidence * 100).toFixed(1)}%
                      </div>
                      <div className="kpi-sub">{predData.current_prediction.potential_congestion_window}</div>
                      <hr style={{ border: 'none', borderTop: '1px solid var(--border)', margin: '10px 0' }} />
                      <div style={{ fontSize: 13 }}>
                        <div>Expected Bandwidth: <strong>{predData.current_prediction.expected_metrics.expected_bandwidth_utilization_pct}%</strong></div>
                        <div>Expected Latency: <strong>{predData.current_prediction.expected_metrics.expected_latency_ms} ms</strong></div>
                        <div>Expected Packet Loss: <strong>{predData.current_prediction.expected_metrics.expected_packet_loss_pct}%</strong></div>
                        <div>Expected Traffic: <strong>{predData.current_prediction.expected_metrics.expected_traffic_load_mbps} Mbps</strong></div>
                      </div>
                    </div>

                    <div className="alert-box">
                      <strong>Top Contributing Features &amp; Isolation Forest Anomaly</strong>
                      <div style={{ margin: '6px 0' }}>
                        Anomaly Status:{' '}
                        <span className={statusBadgeClass(predData.anomaly.anomaly_detected ? 'warning' : 'healthy')}>
                          {predData.anomaly.anomaly_detected ? 'Anomaly Flagged' : 'Normal'}
                        </span>{' '}
                        (score: {predData.anomaly.anomaly_score})
                      </div>
                      {predData.anomaly.anomaly_types.length > 0 && (
                        <div style={{ fontSize: 12.5, color: 'var(--warning)', marginBottom: 6 }}>
                          Drivers: {predData.anomaly.anomaly_types.join(', ')}
                        </div>
                      )}
                      <table className="data-table">
                        <thead>
                          <tr><th>Feature</th><th>Importance</th><th>Current</th></tr>
                        </thead>
                        <tbody>
                          {predData.current_prediction.top_contributing_features.map((f) => (
                            <tr key={f.feature}>
                              <td className="mono">{f.feature}</td>
                              <td>{(f.importance * 100).toFixed(1)}%</td>
                              <td>{f.current_value}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>
                )}
              </div>

              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Chronological Time-Split Model Evaluation (No Data Leakage)</h2>
                </div>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Horizon</th>
                      <th>Selected</th>
                      <th>Data Source</th>
                      <th>Accuracy</th>
                      <th>Precision</th>
                      <th>Recall</th>
                      <th>F1</th>
                      <th>FPR</th>
                      <th>Train / Test</th>
                    </tr>
                  </thead>
                  <tbody>
                    {modelEvals.map((m) => (
                      <tr key={m.horizon_minutes}>
                        <td>{m.horizon_minutes} min</td>
                        <td><strong>{m.selected_model}</strong></td>
                        <td>{m.data_source} {m.is_synthetic_only ? '(synthetic)' : '(real)'}</td>
                        <td>{(m.active_metrics.accuracy * 100).toFixed(1)}%</td>
                        <td>{(m.active_metrics.precision * 100).toFixed(1)}%</td>
                        <td>{(m.active_metrics.recall * 100).toFixed(1)}%</td>
                        <td>{(m.active_metrics.f1_score * 100).toFixed(1)}%</td>
                        <td>{(m.active_metrics.false_positive_rate * 100).toFixed(2)}%</td>
                        <td>{m.train_samples} / {m.test_samples}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </>
          )}

          {/* 5. OPTIMIZATION ENGINE */}
          {tab === 'optimization' && (
            <>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">SimPy + NetworkX Topology &amp; Metaheuristic Optimizer</h2>
                </div>
                <div className="form-row" style={{ marginBottom: 14 }}>
                  <div className="field">
                    <label>Nodes</label>
                    <input type="number" min={4} max={30} value={simCfg.num_nodes}
                      onChange={(e) => setSimCfg({ ...simCfg, num_nodes: Number(e.target.value) })} />
                  </div>
                  <div className="field">
                    <label>Links</label>
                    <input type="number" min={4} max={80} value={simCfg.num_links}
                      onChange={(e) => setSimCfg({ ...simCfg, num_links: Number(e.target.value) })} />
                  </div>
                  <div className="field">
                    <label>Capacity (Mbps)</label>
                    <input type="number" min={10} max={2000} value={simCfg.base_capacity_mbps}
                      onChange={(e) => setSimCfg({ ...simCfg, base_capacity_mbps: Number(e.target.value) })} />
                  </div>
                  <div className="field">
                    <label>Traffic Intensity</label>
                    <input type="number" step="0.05" min={0.1} max={2.0} value={simCfg.traffic_intensity}
                      onChange={(e) => setSimCfg({ ...simCfg, traffic_intensity: Number(e.target.value) })} />
                  </div>
                  <div className="field">
                    <label>Traffic Pattern</label>
                    <select value={simCfg.traffic_pattern}
                      onChange={(e) => setSimCfg({ ...simCfg, traffic_pattern: e.target.value })}>
                      <option value="normal">Normal</option>
                      <option value="sudden_spike">Sudden Spike</option>
                      <option value="continuous_heavy">Continuous Heavy</option>
                      <option value="concurrent_users">Concurrent Users</option>
                      <option value="uneven">Uneven</option>
                      <option value="bursty">Bursty</option>
                      <option value="ecommerce">E-Commerce</option>
                    </select>
                  </div>
                  <div className="field">
                    <label>Algorithm</label>
                    <select value={optAlgorithm} onChange={(e) => setOptAlgorithm(e.target.value)}>
                      <option value="">Adaptive RECON AI Selector</option>
                      <option value="ACO">ACO (Ant Colony)</option>
                      <option value="PSO">PSO (Particle Swarm)</option>
                      <option value="GA">GA (Genetic Algorithm)</option>
                      <option value="GWO">GWO (Grey Wolf)</option>
                      <option value="SA">SA (Simulated Annealing)</option>
                      <option value="ABC">ABC (Artificial Bee Colony)</option>
                    </select>
                  </div>
                  <div className="field">
                    <label>Iterations</label>
                    <input type="number" min={5} max={150} value={optIterations}
                      onChange={(e) => setOptIterations(Number(e.target.value))} />
                  </div>
                </div>
                <div style={{ display: 'flex', gap: 10 }}>
                  <button className="btn" disabled={loading} onClick={runSimulationPreview}>
                    Preview Topology &amp; Baseline Sim
                  </button>
                  <button className="btn btn-primary" disabled={loading} onClick={runOptimization}>
                    Run Metaheuristic Optimization
                  </button>
                </div>
              </div>

              {simPreview && (
                <div className="grid-2">
                  <div className="card">
                    <h3 className="card-title" style={{ marginBottom: 10 }}>Simulated Network Topology</h3>
                    <TopologyPreview nodes={simPreview.topology.nodes} links={simPreview.topology.links} />
                  </div>
                  <div className="card">
                    <h3 className="card-title" style={{ marginBottom: 10 }}>Baseline SimPy Measurements</h3>
                    <div>Avg Latency: <strong>{simPreview.metrics.avg_latency_ms} ms</strong></div>
                    <div>Packet Loss: <strong>{simPreview.metrics.packet_loss_pct}%</strong></div>
                    <div>Throughput: <strong>{simPreview.metrics.throughput_mbps} Mbps</strong></div>
                    <div>Max Link Utilization: <strong>{simPreview.metrics.max_utilization_pct}%</strong></div>
                    <div>Congested Links: <strong>{simPreview.metrics.congested_links}</strong></div>
                  </div>
                </div>
              )}

              {optResult && (
                <div className="grid-2">
                  <div className="card">
                    <div className="card-header">
                      <h3 className="card-title">Adaptive Selection &amp; Outcome</h3>
                      <span className="badge badge-info">{optResult.result.algorithm}</span>
                    </div>
                    <p style={{ fontSize: 13 }}>{optResult.selection_decision.rationale}</p>
                    <div>Objective J: <strong>{optResult.result.objective_score}</strong> | Constraints OK: <strong>{String(optResult.result.constraints_satisfied)}</strong></div>
                    <div>Latency: {optResult.baseline.avg_latency_ms} ms &rarr; <strong>{optResult.result.metrics.avg_latency_ms} ms</strong></div>
                    <div>Packet Loss: {optResult.baseline.packet_loss_pct}% &rarr; <strong>{optResult.result.metrics.packet_loss_pct}%</strong></div>
                    <div>Compute Time: <strong>{optResult.result.execution_time_ms} ms</strong> | CPU: {optResult.result.cpu_overhead_pct}%</div>
                  </div>
                  <div className="card">
                    <SparklineChart
                      data={optResult.result.convergence_history}
                      label="Objective Convergence (J)"
                      color="#0284c7"
                    />
                  </div>
                </div>
              )}
            </>
          )}

          {/* 6. ALGORITHM COMPARISON */}
          {tab === 'comparison' && (
            <>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Side-by-Side Comparison (ACO, PSO, GA, GWO, SA, ABC, Adaptive)</h2>
                  <button className="btn btn-primary" disabled={loading} onClick={runComparison}>
                    Run Identical-Condition Benchmark
                  </button>
                </div>
                <p style={{ fontSize: 13, color: 'var(--text-secondary)', marginTop: 0 }}>
                  Runs Original Routing, all 6 metaheuristics, and RECON AI Adaptive Selection on the exact same topology ({simCfg.num_nodes} nodes, {simCfg.traffic_pattern}, seed {simCfg.seed}).
                </p>

                {compResult && (
                  <>
                    <div className="alert-box" style={{ marginBottom: 14 }}>
                      <strong>Adaptive Selector Choice:</strong> {compResult.adaptive_selection.selected_algorithm} &mdash;{' '}
                      {compResult.adaptive_selection.rationale}
                    </div>
                    <div style={{ overflowX: 'auto' }}>
                      <table className="data-table">
                        <thead>
                          <tr>
                            <th>Algorithm</th>
                            <th>Objective J</th>
                            <th>Exec Time</th>
                            <th>Avg Latency</th>
                            <th>Packet Loss</th>
                            <th>Throughput</th>
                            <th>Congestion</th>
                            <th>Stability</th>
                            <th>CPU / RAM</th>
                          </tr>
                        </thead>
                        <tbody>
                          {compResult.comparisons.map((row) => (
                            <tr key={row.algorithm}>
                              <td><strong>{row.algorithm}</strong></td>
                              <td className="mono">{row.objective_score}</td>
                              <td>{row.execution_time_ms} ms</td>
                              <td>{row.metrics.avg_latency_ms} ms</td>
                              <td>{row.metrics.packet_loss_pct}%</td>
                              <td>{row.metrics.throughput_mbps} Mbps</td>
                              <td>{row.metrics.congestion_severity}</td>
                              <td>{row.metrics.route_stability}</td>
                              <td>{row.cpu_overhead_pct}% / {row.memory_overhead_mb} MB</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </>
                )}
              </div>

              {compResult && (
                <div className="grid-2">
                  <div className="card">
                    <h3 className="card-title" style={{ marginBottom: 10 }}>Multi-Objective Cost (Lower is Better)</h3>
                    <BarComparisonChart items={compResult.comparisons} valueKey="objective_score" />
                  </div>
                  <div className="card">
                    <h3 className="card-title" style={{ marginBottom: 10 }}>Pareto Trade-Off Candidates (Latency vs Loss vs Stability)</h3>
                    <table className="data-table">
                      <thead>
                        <tr><th>Algorithm</th><th>Latency</th><th>Loss %</th><th>Stability</th><th>Score J</th></tr>
                      </thead>
                      <tbody>
                        {(compResult.pareto_frontier || []).map((p, idx) => (
                          <tr key={idx}>
                            <td>{p.algorithm}</td>
                            <td>{p.latency_ms} ms</td>
                            <td>{p.packet_loss_pct}%</td>
                            <td>{p.route_stability}</td>
                            <td className="mono">{p.objective_score}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              )}
            </>
          )}

          {/* 7. RECOMMENDATIONS & APPROVAL */}
          {tab === 'recommendations' && (
            <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Human-in-the-Loop Action Approval Queue</h2>
                  <button className="btn btn-primary" disabled={loading} onClick={runLiveClientAnalysis}>
                    Analyze Current State Now
                  </button>
                </div>
                <p style={{ margin: 0, fontSize: 13, color: 'var(--text-secondary)' }}>
                  RECON AI never applies routing or infrastructure changes automatically. Review evidence, risk, and rollback method before approving.
                </p>
              </div>

              {recommendations.map((rec) => (
                <div className="card" key={rec.id}>
                  <div className="card-header">
                    <div>
                      <strong>{rec.id}</strong> &mdash; {rec.bottleneck} ({rec.client_id})
                    </div>
                    <span className={statusBadgeClass(rec.status)}>{rec.status}</span>
                  </div>
                  <div style={{ fontSize: 14, fontWeight: 600, marginBottom: 6 }}>{rec.recommended_action}</div>
                  <div style={{ fontSize: 13, color: 'var(--text-secondary)', marginBottom: 8 }}>
                    <strong>Problem:</strong> {rec.identified_problem}
                  </div>
                  <ul style={{ margin: '0 0 10px', paddingLeft: 18, fontSize: 13 }}>
                    {(rec.root_cause_evidence || []).map((e, idx) => (
                      <li key={idx}>{e}</li>
                    ))}
                  </ul>
                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 14, fontSize: 12.5, marginBottom: 12 }}>
                    <span><strong>Expected:</strong> {rec.expected_improvement?.summary}</span>
                    <span><strong>Cost:</strong> {rec.estimated_cost}</span>
                    <span><strong>Risk:</strong> {rec.risk_level}</span>
                    <span><strong>Overhead:</strong> {rec.resource_overhead}</span>
                    <span><strong>Confidence:</strong> {(rec.confidence_level * 100).toFixed(1)}%</span>
                    <span><strong>Rollback:</strong> {rec.rollback_method}</span>
                  </div>

                  <div style={{ display: 'flex', flexWrap: 'wrap', gap: 8 }}>
                    {(rec.status === 'pending' || rec.status === 'recalculated') && (
                      <>
                        <button className="btn btn-success" disabled={loading} onClick={() => handleRecAction(rec.id, 'approve')}>
                          Approve &amp; Apply
                        </button>
                        <button className="btn btn-danger" disabled={loading} onClick={() => handleRecAction(rec.id, 'reject')}>
                          Reject
                        </button>
                        <button className="btn" disabled={loading} onClick={() => handleRecAction(rec.id, 'recalculate')}>
                          Recalculate
                        </button>
                      </>
                    )}
                    <button className="btn" onClick={() => setSelectedRecCompare(selectedRecCompare?.id === rec.id ? null : rec)}>
                      View Comparison
                    </button>
                    {(rec.status === 'applied' || rec.status === 'approved_runbook') && (
                      <button className="btn btn-warning" disabled={loading} onClick={() => handleRecAction(rec.id, 'rollback')}>
                        Rollback
                      </button>
                    )}
                  </div>

                  {selectedRecCompare?.id === rec.id && (
                    <div className="grid-2" style={{ marginTop: 12 }}>
                      <div className="alert-box">
                        <strong>Before Metrics</strong>
                        <pre className="mono" style={{ whiteSpace: 'pre-wrap', margin: '6px 0 0' }}>
                          {JSON.stringify(rec.before_metrics, null, 2).slice(0, 600)}
                        </pre>
                      </div>
                      <div className="alert-box">
                        <strong>After / Expected Metrics</strong>
                        <pre className="mono" style={{ whiteSpace: 'pre-wrap', margin: '6px 0 0' }}>
                          {JSON.stringify(rec.after_metrics || rec.optimization?.result?.metrics || rec.expected_improvement, null, 2).slice(0, 600)}
                        </pre>
                      </div>
                    </div>
                  )}
                </div>
              ))}
            </div>
          )}

          {/* 8. EXPERIMENTS & HISTORY */}
          {tab === 'experiments' && (
            <div className="card">
              <div className="card-header">
                <h2 className="card-title">Experiments &amp; Optimization History</h2>
                <button className="btn" onClick={() => refreshTabExtras('experiments')}>Refresh</button>
              </div>
              <div style={{ overflowX: 'auto' }}>
                <table className="data-table">
                  <thead>
                    <tr>
                      <th>Experiment ID</th>
                      <th>Date</th>
                      <th>Name</th>
                      <th>Algorithm</th>
                      <th>Approval</th>
                      <th>Rollbacks</th>
                      <th>Export</th>
                    </tr>
                  </thead>
                  <tbody>
                    {experiments.map((exp) => (
                      <tr key={exp.experiment_id}>
                        <td className="mono">{exp.experiment_id}</td>
                        <td className="mono">{(exp.created_at || '').slice(0, 19)}</td>
                        <td>{exp.name}</td>
                        <td><span className="badge badge-info">{exp.selected_algorithm}</span></td>
                        <td>{exp.user_approval}</td>
                        <td>{(exp.rollback_history || []).length}</td>
                        <td>
                          <a
                            className="btn"
                            href={aiUrl(`/api/experiments/${exp.experiment_id}/export?fmt=markdown`)}
                            target="_blank"
                            rel="noreferrer"
                            style={{ textDecoration: 'none', display: 'inline-block' }}
                          >
                            Export MD
                          </a>
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* 9. INTEGRATIONS */}
          {tab === 'integrations' && integrationsData && (
            <>
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">Connected Clients &amp; Experimental Integrations</h2>
                </div>
                <table className="data-table">
                  <thead>
                    <tr><th>Client ID</th><th>Type</th><th>Endpoint</th><th>Mode</th><th>Status</th><th>Last Seen</th></tr>
                  </thead>
                  <tbody>
                    {integrationsData.connected.length === 0 ? (
                      <tr><td colSpan={6} style={{ color: 'var(--text-muted)' }}>No external clients pushed yet. Run NetPulse Group Chat or monitoring_agent/agent.py to connect.</td></tr>
                    ) : (
                      integrationsData.connected.map((c) => (
                        <tr key={c.client_id}>
                          <td><strong>{c.client_id}</strong></td>
                          <td>{c.client_type}</td>
                          <td className="mono">{c.endpoint}</td>
                          <td>{c.deployment_mode}</td>
                          <td><span className={statusBadgeClass(c.status)}>{c.status}</span></td>
                          <td className="mono">{(c.last_seen || '').slice(0, 19)}</td>
                        </tr>
                      ))
                    )}
                  </tbody>
                </table>
              </div>

              <div className="grid-2">
                <div className="card">
                  <h3 className="card-title" style={{ marginBottom: 10 }}>Modular Integration Templates</h3>
                  {integrationsData.templates.map((tpl) => (
                    <div key={tpl.client_type} className="alert-box" style={{ marginBottom: 10 }}>
                      <div style={{ fontWeight: 600 }}>{tpl.title}</div>
                      <div style={{ fontSize: 12.5, color: 'var(--text-secondary)' }}>{tpl.description}</div>
                      <div className="mono" style={{ marginTop: 4 }}>Transport: {tpl.transport}</div>
                    </div>
                  ))}
                </div>
                <div className="card">
                  <h3 className="card-title" style={{ marginBottom: 10 }}>Supported Routing &amp; Execution Adapters</h3>
                  {integrationsData.routing_adapters.map((ad) => (
                    <div key={ad.adapter_id} className="alert-box" style={{ marginBottom: 10 }}>
                      <div style={{ fontWeight: 600 }}>{ad.name}</div>
                      <div style={{ fontSize: 12.5 }}>Scope: {ad.scope}</div>
                      <div style={{ fontSize: 12, color: 'var(--text-muted)' }}>Requirements: {ad.requirements} | Rollback: {ad.supports_rollback}</div>
                    </div>
                  ))}
                </div>
              </div>
            </>
          )}

          {/* 10. SETTINGS */}
          {tab === 'settings' && settingsData && (
            <div className="grid-2">
              <div className="card">
                <div className="card-header">
                  <h2 className="card-title">System &amp; Multi-Objective Settings</h2>
                  <button className="btn btn-primary" disabled={loading} onClick={handleSaveSettings}>
                    Save Settings (Admin)
                  </button>
                </div>
                <div className="form-row" style={{ marginBottom: 12 }}>
                  <div className="field">
                    <label>Deployment Mode</label>
                    <select
                      value={settingsData.deployment_mode}
                      onChange={(e) => setSettingsData({ ...settingsData, deployment_mode: e.target.value })}
                    >
                      <option value="simulation">Simulation Mode</option>
                      <option value="read_only">Read-Only Monitoring</option>
                      <option value="recommendation">Recommendation Mode</option>
                      <option value="approval_execution">Approval-Based Execution</option>
                    </select>
                  </div>
                  <div className="field">
                    <label>Monitoring Interval (sec)</label>
                    <input
                      type="number"
                      step="0.5"
                      value={settingsData.monitoring.interval_seconds}
                      onChange={(e) =>
                        setSettingsData({
                          ...settingsData,
                          monitoring: { ...settingsData.monitoring, interval_seconds: Number(e.target.value) },
                        })
                      }
                    />
                  </div>
                </div>
                <h4 style={{ margin: '10px 0 8px' }}>Multi-Objective Weights (J = w1..w5)</h4>
                <div className="form-row">
                  {Object.entries(settingsData.optimization.weights).map(([k, v]) => (
                    <div className="field" key={k}>
                      <label>{k}</label>
                      <input
                        type="number"
                        step="0.02"
                        min="0"
                        max="1"
                        value={v}
                        onChange={(e) =>
                          setSettingsData({
                            ...settingsData,
                            optimization: {
                              ...settingsData.optimization,
                              weights: { ...settingsData.optimization.weights, [k]: Number(e.target.value) },
                            },
                          })
                        }
                      />
                    </div>
                  ))}
                </div>
              </div>

              <div className="card">
                <h3 className="card-title" style={{ marginBottom: 10 }}>Security &amp; Approval Audit Logs</h3>
                {!auth.token ? (
                  <div style={{ fontSize: 13, color: 'var(--text-muted)' }}>Sign in to inspect security audit logs.</div>
                ) : (
                  <div style={{ maxHeight: 340, overflowY: 'auto' }}>
                    <table className="data-table">
                      <thead><tr><th>Time</th><th>Actor</th><th>Action</th><th>Target</th><th>Status</th></tr></thead>
                      <tbody>
                        {auditLogs.map((l) => (
                          <tr key={l.id}>
                            <td className="mono">{(l.timestamp || '').slice(11, 19)}</td>
                            <td>{l.actor} ({l.role})</td>
                            <td>{l.action}</td>
                            <td className="mono">{l.target}</td>
                            <td>{l.status}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                )}
              </div>
            </div>
          )}
        </main>
      </div>

      {loginOpen && (
        <div style={{ position: 'fixed', inset: 0, background: 'rgba(15,23,42,0.35)', display: 'grid', placeItems: 'center', zIndex: 50 }}>
          <form className="card" style={{ width: 360 }} onSubmit={handleLogin}>
            <div className="card-header">
              <h3 className="card-title">RECON AI Sign In</h3>
              <button type="button" className="btn" onClick={() => setLoginOpen(false)}>Close</button>
            </div>
            <div className="field" style={{ marginBottom: 10 }}>
              <label>Username (admin / operator / viewer)</label>
              <input value={loginForm.username} onChange={(e) => setLoginForm({ ...loginForm, username: e.target.value })} />
            </div>
            <div className="field" style={{ marginBottom: 14 }}>
              <label>Password</label>
              <input type="password" value={loginForm.password} onChange={(e) => setLoginForm({ ...loginForm, password: e.target.value })} />
            </div>
            <div style={{ fontSize: 12, color: 'var(--text-muted)', marginBottom: 12 }}>
              Default credentials: <code>admin / recon-admin-2026</code> or <code>operator / recon-operator-2026</code>
            </div>
            <button type="submit" className="btn btn-primary" style={{ width: '100%' }}>Authenticate</button>
          </form>
        </div>
      )}
    </div>
  )
}
