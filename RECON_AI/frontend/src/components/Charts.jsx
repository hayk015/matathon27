import React from 'react'

export function SparklineChart({ data = [], height = 90, color = '#0284c7', unit = '', label = '' }) {
  if (!data || data.length < 2) {
    return <div style={{ color: '#64748b', fontSize: 12 }}>Waiting for telemetry samples...</div>
  }
  const width = 420
  const pad = 12
  const min = Math.min(...data)
  const max = Math.max(...data)
  const span = Math.max(max - min, 0.001)
  const pts = data.map((v, i) => {
    const x = pad + (i / (data.length - 1)) * (width - pad * 2)
    const y = height - pad - ((v - min) / span) * (height - pad * 2)
    return `${x.toFixed(1)},${y.toFixed(1)}`
  })
  const last = data[data.length - 1]
  return (
    <div>
      {label && (
        <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12, marginBottom: 4 }}>
          <span style={{ color: '#475569', fontWeight: 500 }}>{label}</span>
          <strong style={{ color }}>{Number(last).toFixed(2)}{unit}</strong>
        </div>
      )}
      <svg viewBox={`0 0 ${width} ${height}`} style={{ width: '100%', height: `${height}px`, display: 'block' }}>
        <polyline
          fill="none"
          stroke={color}
          strokeWidth="2.4"
          strokeLinecap="round"
          strokeLinejoin="round"
          points={pts.join(' ')}
        />
      </svg>
    </div>
  )
}

export function BarComparisonChart({ items = [], valueKey = 'objective_score', labelKey = 'algorithm', lowerIsBetter = true }) {
  if (!items.length) return null
  const maxVal = Math.max(...items.map((d) => Number(d[valueKey] || 0)), 0.001)
  const bestVal = lowerIsBetter
    ? Math.min(...items.map((d) => Number(d[valueKey] || 0)))
    : Math.max(...items.map((d) => Number(d[valueKey] || 0)))

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: 9 }}>
      {items.map((item) => {
        const val = Number(item[valueKey] || 0)
        const pct = Math.min(100, Math.max(4, (val / maxVal) * 100))
        const isBest = Math.abs(val - bestVal) < 1e-6
        return (
          <div key={item[labelKey]}>
            <div style={{ display: 'flex', justifyContent: 'space-between', fontSize: 12.5, marginBottom: 3 }}>
              <span style={{ fontWeight: isBest ? 700 : 500 }}>{item[labelKey]}</span>
              <span className="mono">{val.toFixed(4)}</span>
            </div>
            <div className="progress-track">
              <div
                className="progress-fill"
                style={{
                  width: `${pct}%`,
                  background: isBest ? '#16a34a' : '#0891b2',
                }}
              />
            </div>
          </div>
        )
      })}
    </div>
  )
}

export function TopologyPreview({ nodes = [], links = [] }) {
  if (!nodes.length) return null
  const w = 440
  const h = 230
  const cx = w / 2
  const cy = h / 2
  const r = 82
  const pos = {}
  nodes.forEach((n, idx) => {
    const angle = (2 * Math.PI * idx) / nodes.length - Math.PI / 2
    pos[n.id] = {
      x: cx + r * 1.45 * Math.cos(angle),
      y: cy + r * Math.sin(angle),
    }
  })

  return (
    <svg viewBox={`0 0 ${w} ${h}`} style={{ width: '100%', maxHeight: 240, background: '#f8fafc', borderRadius: 10, border: '1px solid #e2e8f0' }}>
      {links.map((lk, idx) => {
        const a = pos[lk.source]
        const b = pos[lk.target]
        if (!a || !b) return null
        const util = Number(lk.utilization_pct || 0)
        const stroke = util >= 85 ? '#dc2626' : util >= 65 ? '#ea580c' : '#0891b2'
        return (
          <g key={idx}>
            <line x1={a.x} y1={a.y} x2={b.x} y2={b.y} stroke={stroke} strokeWidth={util >= 80 ? 3.2 : 1.8} strokeOpacity="0.85" />
          </g>
        )
      })}
      {nodes.map((n) => {
        const p = pos[n.id]
        return (
          <g key={n.id}>
            <circle cx={p.x} cy={p.y} r="14" fill="#ffffff" stroke="#0284c7" strokeWidth="2.2" />
            <text x={p.x} y={p.y + 4} textAnchor="middle" fontSize="11" fontWeight="600" fill="#0f172a">
              {n.label}
            </text>
          </g>
        )
      })}
    </svg>
  )
}
