import React, { useCallback, useEffect, useState } from 'react';
import {
  Shield,
  Users,
  Activity,
  MessageSquare,
  ArrowLeft,
  Lock,
  Unlock,
  Trash2,
  Megaphone,
  Copy,
  Check,
  RefreshCw,
  LogOut,
  Wifi,
  VolumeX,
  Volume2,
  UserX,
  UserCheck,
  Brain,
  ExternalLink,
  Bot,
  Play,
  Square,
} from 'lucide-react';
import {
  adminAction,
  adminLogin,
  fetchAdminDashboard,
  fetchReconInsights,
  resolveApiUrl,
  getShareTargetUrl,
  startCrowdSimulator,
  stopCrowdSimulator,
} from '../utils/api';

function formatBytes(bytes = 0) {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

function formatTime(ts) {
  return new Date(ts * 1000).toLocaleTimeString([], {
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  });
}

function NetworkChart({ history = [] }) {
  const width = 640;
  const height = 160;
  const pad = 20;

  if (history.length < 2) {
    return (
      <div className="chart-empty">
        Collecting real-time network samples...
      </div>
    );
  }

  const maxMps = Math.max(1, ...history.map((h) => h.mps || 0));
  const points = history
    .map((h, i) => {
      const x = pad + (i / (history.length - 1)) * (width - pad * 2);
      const y = height - pad - ((h.mps || 0) / maxMps) * (height - pad * 2);
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(' ');

  return (
    <svg viewBox={`0 0 ${width} ${height}`} className="network-svg-chart">
      <line x1={pad} y1={height - pad} x2={width - pad} y2={height - pad} stroke="#e2e8f0" />
      <line x1={pad} y1={pad} x2={pad} y2={height - pad} stroke="#e2e8f0" />
      <polyline
        fill="none"
        stroke="#0f766e"
        strokeWidth="2.5"
        strokeLinejoin="round"
        points={points}
      />
      <text x={pad + 4} y={pad + 10} fontSize="11" fill="#64748b">
        Peak: {maxMps} msg/s
      </text>
    </svg>
  );
}

export default function AdminDashboard({ onBackToChat }) {
  const [token, setToken] = useState(() => sessionStorage.getItem('netpulse_admin_token') || '');
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [loginError, setLoginError] = useState('');
  const [loginLoading, setLoginLoading] = useState(false);

  const [data, setData] = useState(null);
  const [announcement, setAnnouncement] = useState('');
  const [publicUrlInput, setPublicUrlInput] = useState('');
  const [copied, setCopied] = useState(false);
  const [actionMsg, setActionMsg] = useState('');
  const [qrKey, setQrKey] = useState(Date.now());
  const [recon, setRecon] = useState(null);
  const [botCount, setBotCount] = useState(12);
  const [botDuration, setBotDuration] = useState(20);
  const [botRate, setBotRate] = useState(1.0);
  const [botBytes, setBotBytes] = useState(160);
  const [crowdBusy, setCrowdBusy] = useState(false);

  const loadDashboard = useCallback(async () => {
    if (!token) return;
    try {
      const [res, aiRes] = await Promise.all([
        fetchAdminDashboard(token),
        fetchReconInsights().catch(() => null),
      ]);
      setData(res);
      if (aiRes) setRecon(aiRes);
      setPublicUrlInput((prev) => (prev === '' ? res.public_url || '' : prev));
    } catch (err) {
      if (err.status === 401) {
        sessionStorage.removeItem('netpulse_admin_token');
        setToken('');
        setData(null);
      }
    }
  }, [token]);

  useEffect(() => {
    if (!token) return;
    loadDashboard();
    const timer = setInterval(loadDashboard, 2000);
    return () => clearInterval(timer);
  }, [token, loadDashboard]);

  const handleLogin = async (e) => {
    e.preventDefault();
    setLoginError('');
    setLoginLoading(true);
    try {
      const res = await adminLogin(username, password);
      sessionStorage.setItem('netpulse_admin_token', res.token);
      setToken(res.token);
      setPassword('');
    } catch (err) {
      setLoginError(err.message || 'Authentication failed');
    } finally {
      setLoginLoading(false);
    }
  };

  const handleLogout = () => {
    sessionStorage.removeItem('netpulse_admin_token');
    setToken('');
    setData(null);
  };

  const runAction = async (path, body = null, feedback = '') => {
    try {
      await adminAction(token, path, body);
      if (feedback) {
        setActionMsg(feedback);
        setTimeout(() => setActionMsg(''), 3000);
      }
      await loadDashboard();
    } catch (err) {
      setActionMsg(err.message || 'Action failed');
    }
  };

  const handleCopyShare = async () => {
    if (!data?.share_url) return;
    try {
      await navigator.clipboard.writeText(data.share_url);
      setCopied(true);
      setTimeout(() => setCopied(false), 2000);
    } catch {
      window.prompt('Copy URL:', data.share_url);
    }
  };

  if (!token) {
    return (
      <div className="admin-login-page">
        <div className="admin-login-card">
          <div className="admin-login-header">
            <Shield size={24} />
            <h2>Administrator Login</h2>
          </div>
          <p className="muted-text">
            Sign in to monitor real-time WebSocket traffic, manage users, and configure public access.
          </p>
          <form onSubmit={handleLogin} className="admin-login-form">
            <label>Username</label>
            <input
              type="text"
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              placeholder="admin"
              required
              autoFocus
            />
            <label>Password</label>
            <input
              type="password"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              placeholder="Enter administrator password"
              required
            />
            {loginError && <div className="error-banner">{loginError}</div>}
            <button type="submit" className="btn-primary" disabled={loginLoading}>
              {loginLoading ? 'Signing in...' : 'Sign In'}
            </button>
          </form>
          <button type="button" className="link-btn" onClick={onBackToChat}>
            <ArrowLeft size={14} /> Back to Chat
          </button>
        </div>
      </div>
    );
  }

  const m = data?.metrics || {};
  const room = data?.room || {};

  return (
    <div className="admin-page">
      <header className="admin-topbar">
        <div className="admin-topbar-left">
          <Shield size={20} />
          <h2>NetPulse Administrator Dashboard</h2>
        </div>
        <div className="admin-topbar-actions">
          {actionMsg && <span className="admin-feedback">{actionMsg}</span>}
          <button type="button" className="btn-secondary small" onClick={onBackToChat}>
            <ArrowLeft size={15} /> Chat Room
          </button>
          <button type="button" className="btn-secondary small" onClick={handleLogout}>
            <LogOut size={15} /> Sign Out
          </button>
        </div>
      </header>

      <div className="admin-content">
        {/* Metrics Grid */}
        <section className="metrics-grid">
          <div className="metric-card">
            <div className="metric-label"><Wifi size={15} /> Active WebSockets</div>
            <div className="metric-value">{m.active_connections ?? 0}</div>
            <div className="metric-sub">
              {m.total_connections ?? 0} joins • {m.total_reconnections ?? 0} reconnects
            </div>
          </div>

          <div className="metric-card">
            <div className="metric-label"><Users size={15} /> Users</div>
            <div className="metric-value">{data?.online_count ?? 0} online</div>
            <div className="metric-sub">{data?.total_users ?? 0} total registered</div>
          </div>

          <div className="metric-card">
            <div className="metric-label"><MessageSquare size={15} /> Messages</div>
            <div className="metric-value">{data?.total_messages ?? 0}</div>
            <div className="metric-sub">{m.messages_per_second ?? 0} msg/sec live</div>
          </div>

          <div className="metric-card">
            <div className="metric-label"><Activity size={15} /> Network Traffic</div>
            <div className="metric-value">
              {formatBytes((m.total_bytes_in || 0) + (m.total_bytes_out || 0))}
            </div>
            <div className="metric-sub">
              RX: {formatBytes(m.total_bytes_in)} • TX: {formatBytes(m.total_bytes_out)}
            </div>
          </div>
        </section>

        {/* RECON AI Status & Predictions */}
        <section className="admin-panel recon-panel">
          <div className="recon-panel-header">
            <h3><Brain size={17} /> RECON AI — Live Congestion & Anomaly Model</h3>
            <div style={{ display: 'flex', alignItems: 'center', gap: '10px' }}>
              <a
                href={resolveApiUrl('/ai/')}
                target="_blank"
                rel="noreferrer"
                className="btn-secondary small"
                style={{ textDecoration: 'none', display: 'inline-flex', alignItems: 'center', gap: '6px' }}
              >
                <ExternalLink size={14} />
                Open Full AI Dashboard
              </a>
              <span className={`badge ${recon?.connected ? 'online' : 'offline'}`}>
                {recon?.connected ? 'AI Connected' : 'AI Offline'}
              </span>
            </div>
          </div>
          {recon?.connected && recon?.ai ? (
            <div className="recon-grid">
              <div className="recon-stat">
                <span className="recon-stat-label">Network Status</span>
                <span className="recon-stat-val">{recon.ai.network_status || 'Healthy'}</span>
              </div>
              <div className="recon-stat">
                <span className="recon-stat-label">Congestion Risk</span>
                <span className="recon-stat-val">
                  {Math.round((recon.ai.predicted_congestion_risk ?? 0) * 100)}%
                </span>
              </div>
              <div className="recon-stat">
                <span className="recon-stat-label">Anomaly Detected</span>
                <span className="recon-stat-val">
                  {recon.ai.anomaly?.anomaly_detected ? 'Yes' : 'No'}
                </span>
              </div>
              <div className="recon-stat">
                <span className="recon-stat-label">Bottleneck</span>
                <span className="recon-stat-val">{recon.ai.current_bottleneck || 'none'}</span>
              </div>
              <div className="recon-stat">
                <span className="recon-stat-label">CPU / RAM</span>
                <span className="recon-stat-val">
                  {Math.round(recon.ai.cpu_utilization_pct ?? 0)}% / {Math.round(recon.ai.ram_utilization_pct ?? 0)}%
                </span>
              </div>
              <div className="recon-stat">
                <span className="recon-stat-label">Telemetry Push</span>
                <span className="recon-stat-val">{recon.connector?.last_push_status || 'idle'}</span>
              </div>
            </div>
          ) : (
            <p className="muted-text">
              {recon?.error || 'Waiting for RECON AI service...'} (Last push: {recon?.connector?.last_push_status || 'idle'})
            </p>
          )}
        </section>

        {/* AI Crowd Simulator */}
        <section className="admin-panel">
          <div className="recon-panel-header">
            <h3><Bot size={17} /> AI Crowd Simulator (Live Bot Traffic)</h3>
            <span className={`badge ${data?.crowd?.running ? 'online' : 'offline'}`}>
              {data?.crowd?.running
                ? `Running: ${data.crowd.active_bots}/${data.crowd.bots} bots • ${data.crowd.messages_sent} msgs • ${data.crowd.remaining_sec}s left`
                : `Idle${data?.crowd?.messages_sent ? ` (Last run: ${data.crowd.messages_sent} msgs)` : ''}`}
            </span>
          </div>
          <div
            style={{
              display: 'grid',
              gridTemplateColumns: 'repeat(auto-fit, minmax(140px, 1fr))',
              gap: '10px',
              marginTop: '10px',
              alignItems: 'end',
            }}
          >
            <div>
              <label className="small-text" style={{ display: 'block', marginBottom: 4 }}>AI Bots (1–50)</label>
              <input
                type="number"
                min={1}
                max={50}
                value={botCount}
                onChange={(e) => setBotCount(Number(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>
            <div>
              <label className="small-text" style={{ display: 'block', marginBottom: 4 }}>Duration (sec)</label>
              <input
                type="number"
                min={5}
                max={120}
                value={botDuration}
                onChange={(e) => setBotDuration(Number(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>
            <div>
              <label className="small-text" style={{ display: 'block', marginBottom: 4 }}>Msg/s per Bot (0.2–2)</label>
              <input
                type="number"
                min={0.2}
                max={2}
                step={0.2}
                value={botRate}
                onChange={(e) => setBotRate(Number(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>
            <div>
              <label className="small-text" style={{ display: 'block', marginBottom: 4 }}>Payload (bytes)</label>
              <input
                type="number"
                min={32}
                max={1500}
                step={32}
                value={botBytes}
                onChange={(e) => setBotBytes(Number(e.target.value))}
                style={{ width: '100%' }}
              />
            </div>
            <div style={{ display: 'flex', gap: '8px' }}>
              <button
                type="button"
                className="btn-primary"
                disabled={crowdBusy || data?.crowd?.running}
                onClick={async () => {
                  setCrowdBusy(true);
                  try {
                    await startCrowdSimulator(token, {
                      bots: botCount,
                      duration_sec: botDuration,
                      rate_hz: botRate,
                      message_bytes: botBytes,
                    });
                    setActionMsg(`Started ${botCount} AI bots for ${botDuration}s`);
                    await loadDashboard();
                  } catch (err) {
                    setActionMsg(err.message || 'Failed to start AI crowd');
                  } finally {
                    setCrowdBusy(false);
                  }
                }}
              >
                <Play size={15} /> Start AI Crowd
              </button>
              <button
                type="button"
                className="btn-danger"
                disabled={crowdBusy || !data?.crowd?.running}
                onClick={async () => {
                  setCrowdBusy(true);
                  try {
                    await stopCrowdSimulator(token);
                    setActionMsg('AI Crowd stopped');
                    await loadDashboard();
                  } catch (err) {
                    setActionMsg(err.message || 'Failed to stop AI crowd');
                  } finally {
                    setCrowdBusy(false);
                  }
                }}
              >
                <Square size={15} /> Stop
              </button>
            </div>
          </div>
        </section>

        {/* Chart + QR & Public Link */}
        <section className="admin-two-col">
          <div className="admin-panel">
            <h3>Real-Time Message Rate (msg/s)</h3>
            <NetworkChart history={m.history || []} />
            <div className="chart-footer-stats">
              <span>Frames In: {m.total_messages_in ?? 0}</span>
              <span>Frames Out: {m.total_messages_out ?? 0}</span>
              <span>Disconnects: {m.total_disconnections ?? 0}</span>
            </div>
          </div>

          <div className="admin-panel">
            <h3>Public Link, Tunnel Status & QR Code</h3>
            <div className="admin-qr-row">
              <img
                src={resolveApiUrl(`/api/qr?url=${encodeURIComponent(getShareTargetUrl(data?.share_url))}&t=${qrKey}`)}
                alt="Room QR"
                className="admin-qr-img"
              />
              <div className="admin-qr-info">
                <div className="url-row small-text">
                  <strong>Tunnel Status:</strong>{' '}
                  <span className={`badge ${data?.tunnel_status === 'verified' ? 'online' : 'offline'}`}>
                    {data?.tunnel_status === 'verified'
                      ? 'Verified Public HTTPS'
                      : data?.tunnel_status === 'starting'
                      ? 'Starting...'
                      : 'Offline (LAN Only)'}
                  </span>
                </div>
                <div className="url-row">
                  <strong>Active Share URL:</strong>
                  <div className="url-copy-box">
                    <input type="text" readOnly value={data?.share_url || ''} />
                    <button type="button" className="btn-primary small" onClick={handleCopyShare}>
                      {copied ? <Check size={14} /> : <Copy size={14} />}
                    </button>
                  </div>
                </div>
                <div className="url-row small-text">
                  <strong>Localhost:</strong> {data?.localhost_url} | <strong>LAN:</strong> {data?.lan_url}
                </div>
                <div className="url-row">
                  <label>Public Tunnel URL (HTTPS):</label>
                  <div className="url-copy-box">
                    <input
                      type="text"
                      placeholder="https://your-tunnel.trycloudflare.com"
                      value={publicUrlInput}
                      onChange={(e) => setPublicUrlInput(e.target.value)}
                    />
                    <button
                      type="button"
                      className="btn-secondary small"
                      onClick={async () => {
                        await runAction(
                          '/api/admin/public-url',
                          { public_url: publicUrlInput },
                          'QR & Public URL updated'
                        );
                        setQrKey(Date.now());
                      }}
                    >
                      <RefreshCw size={14} /> Update
                    </button>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* Room Controls + Announcement */}
        <section className="admin-two-col">
          <div className="admin-panel">
            <h3>Room Controls</h3>
            <div className="room-controls-row">
              {room.is_locked ? (
                <button
                  type="button"
                  className="btn-primary"
                  onClick={() => runAction('/api/admin/room/unlock', null, 'Room unlocked')}
                >
                  <Unlock size={16} /> Unlock Room
                </button>
              ) : (
                <button
                  type="button"
                  className="btn-secondary"
                  onClick={() => runAction('/api/admin/room/lock', null, 'Room locked')}
                >
                  <Lock size={16} /> Lock Room
                </button>
              )}

              <button
                type="button"
                className="btn-danger"
                onClick={() => {
                  if (window.confirm('Clear all chat messages for everyone?')) {
                    runAction('/api/admin/messages/clear', null, 'Chat cleared');
                  }
                }}
              >
                <Trash2 size={16} /> Clear Chat Messages
              </button>
            </div>
          </div>

          <div className="admin-panel">
            <h3>Send Group Announcement</h3>
            <form
              className="announcement-form"
              onSubmit={(e) => {
                e.preventDefault();
                if (!announcement.trim()) return;
                runAction(
                  '/api/admin/announcement',
                  { content: announcement.trim() },
                  'Announcement sent'
                );
                setAnnouncement('');
              }}
            >
              <input
                type="text"
                placeholder="Type an official announcement to broadcast..."
                value={announcement}
                onChange={(e) => setAnnouncement(e.target.value)}
                maxLength={1000}
              />
              <button type="submit" className="btn-primary">
                <Megaphone size={16} /> Broadcast
              </button>
            </form>
          </div>
        </section>

        {/* Users Table & Event Log */}
        <section className="admin-two-col">
          <div className="admin-panel">
            <h3>Connected & Registered Users ({data?.users?.length ?? 0})</h3>
            <div className="table-wrap">
              <table className="admin-table">
                <thead>
                  <tr>
                    <th>Name</th>
                    <th>Status</th>
                    <th>IP</th>
                    <th>Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.users || []).map((u) => (
                    <tr key={u.id}>
                      <td>{u.display_name}</td>
                      <td>
                        {u.is_kicked ? (
                          <span className="badge danger">Kicked</span>
                        ) : u.is_online ? (
                          <span className="badge online">Online</span>
                        ) : (
                          <span className="badge offline">Offline</span>
                        )}
                        {u.is_muted && <span className="badge warn">Muted</span>}
                      </td>
                      <td className="mono">{u.ip_address || '-'}</td>
                      <td className="actions-cell">
                        {u.is_muted ? (
                          <button
                            type="button"
                            className="mini-btn"
                            title="Unmute"
                            onClick={() =>
                              runAction(`/api/admin/users/${u.id}/unmute`, null, `Unmuted ${u.display_name}`)
                            }
                          >
                            <Volume2 size={14} />
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="mini-btn"
                            title="Mute"
                            onClick={() =>
                              runAction(`/api/admin/users/${u.id}/mute`, null, `Muted ${u.display_name}`)
                            }
                          >
                            <VolumeX size={14} />
                          </button>
                        )}

                        {u.is_kicked ? (
                          <button
                            type="button"
                            className="mini-btn"
                            title="Allow rejoin"
                            onClick={() =>
                              runAction(`/api/admin/users/${u.id}/unkick`, null, `Unblocked ${u.display_name}`)
                            }
                          >
                            <UserCheck size={14} />
                          </button>
                        ) : (
                          <button
                            type="button"
                            className="mini-btn danger"
                            title="Kick user"
                            onClick={() =>
                              runAction(`/api/admin/users/${u.id}/kick`, null, `Removed ${u.display_name}`)
                            }
                          >
                            <UserX size={14} />
                          </button>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          <div className="admin-panel">
            <h3>Connection & Network Events</h3>
            <div className="events-log">
              {(data?.events || []).map((ev) => (
                <div key={ev.id} className="event-row">
                  <span className="event-time">{formatTime(ev.created_at)}</span>
                  <span className={`event-type ${ev.event_type}`}>{ev.event_type}</span>
                  <span className="event-detail">
                    {ev.display_name ? <strong>{ev.display_name}</strong> : null}{' '}
                    {ev.detail || ev.ip_address || ''}
                  </span>
                </div>
              ))}
            </div>
          </div>
        </section>
      </div>
    </div>
  );
}
