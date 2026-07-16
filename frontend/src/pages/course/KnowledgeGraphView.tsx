import { useEffect, useMemo, useRef, useState } from 'react'
import {
  forceSimulation, forceLink, forceManyBody,
  forceCollide, forceX, forceY, type Simulation,
} from 'd3-force'
import { useLang } from '../../i18n'
import { Loading, ErrorBox } from '../../components/ui'

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

// Internal coordinate space (mapped to the SVG viewBox)
const W = 960
const H = 620

const DOMAIN_COLORS: Record<string, string> = {
  AII: '#6366f1', KR: '#8b5cf6', SR: '#ec4899', ML: '#f59e0b',
  DL: '#10b981', CNN: '#3b82f6', SEQ: '#06b6d4', ATT: '#84cc16',
  GEN: '#f97316', default: '#94a3b8',
}
const domColor = (c: string) => DOMAIN_COLORS[c] ?? DOMAIN_COLORS.default

interface GNode {
  kp_id: string; label: string; domain_code: string; domain_name: string
  cognitive_level?: string | null
  total: number; correct: number; accuracy: number | null
}
interface GEdge { source: string; target: string; strength: string; cross_domain: boolean }
interface SimNode extends GNode { x: number; y: number; vx?: number; vy?: number; fx?: number | null; fy?: number | null }

// ── colour / size helpers ─────────────────────────────────────────────────────
function perfColor(acc: number | null): string {
  if (acc == null) return '#d1d5db'
  if (acc < 0.4) return '#ef4444'
  if (acc < 0.7) return '#f59e0b'
  return '#22c55e'
}
function nodeRadius(n: GNode): number {
  return n.total > 0 ? 10 + Math.min(n.total / 8, 10) : 4
}

// ── hierarchical layout: longest prerequisite chain = level ───────────────────
function computeHierarchical(nodes: GNode[], edges: GEdge[]): Map<string, { x: number; y: number }> {
  const incoming = new Map<string, string[]>()
  nodes.forEach(n => incoming.set(n.kp_id, []))
  edges.forEach(e => {
    // PREREQUISITE_OF: source is a prerequisite of target
    if (incoming.has(e.target) && incoming.has(e.source)) incoming.get(e.target)!.push(e.source)
  })
  const level = new Map<string, number>()
  const visiting = new Set<string>()
  const dfs = (id: string): number => {
    if (level.has(id)) return level.get(id)!
    if (visiting.has(id)) return 0
    visiting.add(id)
    let lv = 0
    for (const p of incoming.get(id) || []) lv = Math.max(lv, dfs(p) + 1)
    visiting.delete(id)
    level.set(id, lv)
    return lv
  }
  nodes.forEach(n => dfs(n.kp_id))

  const domOf = new Map(nodes.map(n => [n.kp_id, n.domain_code]))
  const byLevel = new Map<number, string[]>()
  let maxLv = 0
  nodes.forEach(n => {
    const lv = level.get(n.kp_id)!
    maxLv = Math.max(maxLv, lv)
    if (!byLevel.has(lv)) byLevel.set(lv, [])
    byLevel.get(lv)!.push(n.kp_id)
  })

  const pos = new Map<string, { x: number; y: number }>()
  const mx = 60, my = 26
  for (let lv = 0; lv <= maxLv; lv++) {
    // group same-domain nodes together within a level to reduce edge crossings
    const ids = (byLevel.get(lv) || []).slice()
      .sort((a, b) => (domOf.get(a)! + a).localeCompare(domOf.get(b)! + b))
    const x = mx + (maxLv === 0 ? 0.5 : lv / maxLv) * (W - 2 * mx)
    const gap = (H - 2 * my) / Math.max(ids.length, 1)
    ids.forEach((id, i) => pos.set(id, { x, y: my + gap * (i + 0.5) }))
  }
  return pos
}

export default function KnowledgeGraphView({ courseCode }: { courseCode: string }) {
  const { t } = useLang()
  const [data, setData] = useState<{ nodes: GNode[]; edges: GEdge[] } | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')

  const [layout, setLayout] = useState<'force' | 'hier'>('force')
  const [colorMode, setColorMode] = useState<'perf' | 'domain'>('perf')
  const [selected, setSelected] = useState<string | null>(null)

  const [positions, setPositions] = useState<Map<string, { x: number; y: number }>>(new Map())
  const [view, setView] = useState({ x: 0, y: 0, k: 1 })
  const viewRef = useRef(view)
  viewRef.current = view

  const svgRef = useRef<SVGSVGElement>(null)
  const simRef = useRef<Simulation<SimNode, undefined> | null>(null)
  const simNodesRef = useRef<SimNode[]>([])
  const panRef = useRef<{ sx: number; sy: number; ox: number; oy: number } | null>(null)
  const dragRef = useRef<string | null>(null)

  // ── fetch graph ─────────────────────────────────────────────────────────────
  useEffect(() => {
    setLoading(true); setErr(''); setSelected(null)
    fetch(`${BASE}/api/kg/graph?course_code=${encodeURIComponent(courseCode)}`, { credentials: 'include' })
      .then(r => { if (!r.ok) throw new Error('graph fetch failed'); return r.json() })
      .then(setData)
      .catch(e => setErr(String(e)))
      .finally(() => setLoading(false))
  }, [courseCode])

  // ── force simulation ────────────────────────────────────────────────────────
  useEffect(() => {
    simRef.current?.stop()
    if (!data || layout !== 'force') return

    const nodes: SimNode[] = data.nodes.map(n => ({
      ...n,
      x: W / 2 + (Math.random() - 0.5) * 300,
      y: H / 2 + (Math.random() - 0.5) * 300,
    }))
    const links = data.edges.map(e => ({ source: e.source, target: e.target }))
    simNodesRef.current = nodes

    // one anchor per domain, arranged on a circle → clear domain clusters
    const domCodes = Array.from(new Set(nodes.map(n => n.domain_code)))
    const anchors = new Map<string, { x: number; y: number }>()
    domCodes.forEach((d, i) => {
      const ang = (i / Math.max(domCodes.length, 1)) * 2 * Math.PI - Math.PI / 2
      anchors.set(d, { x: W / 2 + Math.cos(ang) * W * 0.31, y: H / 2 + Math.sin(ang) * H * 0.31 })
    })
    const ax = (d: SimNode) => anchors.get(d.domain_code)?.x ?? W / 2
    const ay = (d: SimNode) => anchors.get(d.domain_code)?.y ?? H / 2

    const sim = forceSimulation<SimNode>(nodes)
      .force('link', forceLink<SimNode, any>(links).id(d => d.kp_id).distance(42).strength(0.35))
      .force('charge', forceManyBody().strength(-95))
      .force('collide', forceCollide<SimNode>().radius(d => nodeRadius(d) + 3))
      .force('x', forceX<SimNode>(ax).strength(0.18))
      .force('y', forceY<SimNode>(ay).strength(0.18))

    sim.on('tick', () => {
      const m = new Map<string, { x: number; y: number }>()
      nodes.forEach(n => m.set(n.kp_id, { x: n.x, y: n.y }))
      setPositions(m)
    })
    simRef.current = sim
    return () => { sim.stop() }
  }, [data, layout])

  // ── hierarchical layout ─────────────────────────────────────────────────────
  useEffect(() => {
    if (!data || layout !== 'hier') return
    setPositions(computeHierarchical(data.nodes, data.edges))
  }, [data, layout])

  // ── neighbour set for highlight ─────────────────────────────────────────────
  const neighbours = useMemo(() => {
    if (!selected || !data) return null
    const s = new Set<string>([selected])
    data.edges.forEach(e => {
      if (e.source === selected) s.add(e.target)
      if (e.target === selected) s.add(e.source)
    })
    return s
  }, [selected, data])

  const selectedNode = data?.nodes.find(n => n.kp_id === selected) || null
  const prereqs = useMemo(
    () => (selected && data ? data.edges.filter(e => e.target === selected).map(e => e.source) : []),
    [selected, data],
  )
  const successors = useMemo(
    () => (selected && data ? data.edges.filter(e => e.source === selected).map(e => e.target) : []),
    [selected, data],
  )
  const labelOf = (id: string) => data?.nodes.find(n => n.kp_id === id)?.label ?? id

  // ── pointer → internal coords ───────────────────────────────────────────────
  const toInternal = (clientX: number, clientY: number) => {
    const svg = svgRef.current!
    const rect = svg.getBoundingClientRect()
    const v = viewRef.current
    const vbx = ((clientX - rect.left) / rect.width) * W
    const vby = ((clientY - rect.top) / rect.height) * H
    return { x: (vbx - v.x) / v.k, y: (vby - v.y) / v.k, vbx, vby }
  }

  // ── zoom (native non-passive wheel listener) ────────────────────────────────
  useEffect(() => {
    const svg = svgRef.current
    if (!svg) return
    const handler = (e: WheelEvent) => {
      e.preventDefault()
      const { vbx, vby } = toInternal(e.clientX, e.clientY)
      const v = viewRef.current
      const ix = (vbx - v.x) / v.k
      const iy = (vby - v.y) / v.k
      const k2 = Math.max(0.3, Math.min(4, v.k * (e.deltaY < 0 ? 1.15 : 0.87)))
      setView({ k: k2, x: vbx - ix * k2, y: vby - iy * k2 })
    }
    svg.addEventListener('wheel', handler, { passive: false })
    return () => svg.removeEventListener('wheel', handler)
  }, [data])

  // ── pan / drag ──────────────────────────────────────────────────────────────
  const onBgDown = (e: React.PointerEvent) => {
    const tgt = e.target as Element
    if (e.target === e.currentTarget || tgt.getAttribute('data-bg') === '1') {
      svgRef.current?.setPointerCapture(e.pointerId)
      panRef.current = { sx: e.clientX, sy: e.clientY, ox: viewRef.current.x, oy: viewRef.current.y }
      setSelected(null)
    }
  }
  const onNodeDown = (e: React.PointerEvent, id: string) => {
    e.stopPropagation()
    svgRef.current?.setPointerCapture(e.pointerId)
    setSelected(id)
    if (layout === 'force') dragRef.current = id
  }
  const onMove = (e: React.PointerEvent) => {
    if (dragRef.current && layout === 'force') {
      const { x, y } = toInternal(e.clientX, e.clientY)
      const n = simNodesRef.current.find(sn => sn.kp_id === dragRef.current)
      if (n) { n.fx = x; n.fy = y; simRef.current?.alphaTarget(0.3).restart() }
    } else if (panRef.current) {
      const rect = svgRef.current!.getBoundingClientRect()
      const p = panRef.current
      const dx = ((e.clientX - p.sx) / rect.width) * W
      const dy = ((e.clientY - p.sy) / rect.height) * H
      setView({ x: p.ox + dx, y: p.oy + dy, k: viewRef.current.k })
    }
  }
  const onUp = (e: React.PointerEvent) => {
    if (dragRef.current) simRef.current?.alphaTarget(0)
    dragRef.current = null
    panRef.current = null
    try { svgRef.current?.releasePointerCapture(e.pointerId) } catch { /* noop */ }
  }

  const domainsPresent = useMemo(() => {
    const m = new Map<string, string>()
    data?.nodes.forEach(n => m.set(n.domain_code, n.domain_name))
    return [...m.entries()]
  }, [data])

  if (loading) return <Loading text={t.loading ?? '加载中…'} />
  if (err) return <ErrorBox message={err} />
  if (!data || data.nodes.length === 0)
    return <div className="text-sm text-gray-400 py-8 text-center">Neo4j 未连接或图谱为空。请先导入 knowledge-graph。</div>

  const testedCount = data.nodes.filter(n => n.total > 0).length

  return (
    <div className="space-y-3">
      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3">
        <div className="flex gap-1 bg-gray-100 rounded-lg p-0.5">
          {(['force', 'hier'] as const).map(l => (
            <button key={l} onClick={() => { setView({ x: 0, y: 0, k: 1 }); setLayout(l) }}
              className={`px-3 py-1 text-xs rounded-md transition ${layout === l ? 'bg-white shadow-sm text-gray-800 font-medium' : 'text-gray-500'}`}>
              {l === 'force' ? (t.layoutForce ?? '力导向') : (t.layoutHier ?? '层级')}
            </button>
          ))}
        </div>
        <div className="flex gap-1 bg-gray-100 rounded-lg p-0.5">
          {(['perf', 'domain'] as const).map(c => (
            <button key={c} onClick={() => setColorMode(c)}
              className={`px-3 py-1 text-xs rounded-md transition ${colorMode === c ? 'bg-white shadow-sm text-gray-800 font-medium' : 'text-gray-500'}`}>
              {c === 'perf' ? (t.colorPerf ?? '按表现') : (t.colorDomain ?? '按领域')}
            </button>
          ))}
        </div>
        <button onClick={() => setView({ x: 0, y: 0, k: 1 })}
          className="px-3 py-1 text-xs rounded-md border border-gray-200 text-gray-500 hover:bg-gray-50">
          {t.resetView ?? '重置视图'}
        </button>
        <span className="text-xs text-gray-400 ml-auto">
          {data.nodes.length} KP · {data.edges.length} {t.prereqEdges ?? '前置关系'} · {testedCount} {t.kgTested ?? '已测'}
        </span>
      </div>

      <div className="flex gap-3">
        {/* Graph */}
        <div className="flex-1 bg-white rounded-xl border border-gray-100 shadow-sm overflow-hidden">
          <svg
            ref={svgRef}
            viewBox={`0 0 ${W} ${H}`}
            className="w-full touch-none select-none"
            style={{ height: 620, cursor: panRef.current ? 'grabbing' : 'grab' }}
            onPointerDown={onBgDown}
            onPointerMove={onMove}
            onPointerUp={onUp}
            onPointerLeave={onUp}
          >
            <defs>
              <marker id="arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill="#cbd5e1" />
              </marker>
              <marker id="arrowHi" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill="#3b82f6" />
              </marker>
            </defs>

            <rect data-bg="1" x={-2000} y={-2000} width={6000} height={6000} fill="transparent" />

            <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
              {/* edges */}
              {data.edges.map((e, i) => {
                const a = positions.get(e.source); const b = positions.get(e.target)
                if (!a || !b) return null
                const hi = selected && (e.source === selected || e.target === selected)
                const dim = selected && !hi
                return (
                  <line key={i} x1={a.x} y1={a.y} x2={b.x} y2={b.y}
                    stroke={hi ? '#3b82f6' : '#e2e8f0'}
                    strokeWidth={hi ? 2 : (e.strength === '强' ? 1.5 : 1)}
                    strokeDasharray={e.strength === '弱' ? '4 3' : undefined}
                    opacity={dim ? 0.12 : 1}
                    markerEnd={`url(#${hi ? 'arrowHi' : 'arrow'})`} />
                )
              })}
              {/* nodes */}
              {data.nodes.map(n => {
                const p = positions.get(n.kp_id)
                if (!p) return null
                const r = nodeRadius(n)
                const fill = colorMode === 'perf' ? perfColor(n.accuracy) : domColor(n.domain_code)
                const isSel = selected === n.kp_id
                const dim = neighbours ? !neighbours.has(n.kp_id) : false
                const faded = colorMode === 'perf' && n.accuracy == null
                const showLabel = isSel || n.total > 0 || (neighbours?.has(n.kp_id) ?? false)
                return (
                  <g key={n.kp_id} transform={`translate(${p.x},${p.y})`}
                     opacity={dim ? 0.2 : faded ? 0.5 : 1}
                     style={{ cursor: 'pointer' }}
                     onPointerDown={ev => onNodeDown(ev, n.kp_id)}>
                    <circle r={r} fill={fill}
                      stroke={isSel ? '#1e293b' : colorMode === 'perf' ? domColor(n.domain_code) : '#fff'}
                      strokeWidth={isSel ? 3 : 1.5} />
                    {showLabel && (
                      <text x={r + 3} y={4} fontSize={isSel ? 11 : 9}
                        fontWeight={isSel ? 700 : 400} fill="#334155"
                        style={{ pointerEvents: 'none' }}>
                        {n.label.length > 14 ? n.label.slice(0, 13) + '…' : n.label}
                      </text>
                    )}
                  </g>
                )
              })}
            </g>
          </svg>
        </div>

        {/* Side panel */}
        <div className="w-60 flex-shrink-0 space-y-3">
          {/* Legend */}
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-3">
            <p className="text-xs font-semibold text-gray-500 mb-2">
              {colorMode === 'perf' ? (t.colorPerf ?? '按表现') : (t.colorDomain ?? '按领域')}
            </p>
            {colorMode === 'perf' ? (
              <div className="space-y-1 text-xs text-gray-600">
                {[['#ef4444', '< 40%'], ['#f59e0b', '40–70%'], ['#22c55e', '≥ 70%'], ['#d1d5db', t.notTested ?? '未测']].map(([c, l]) => (
                  <div key={l} className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-full" style={{ background: c }} />{l}
                  </div>
                ))}
              </div>
            ) : (
              <div className="space-y-1 text-xs text-gray-600">
                {domainsPresent.map(([code, name]) => (
                  <div key={code} className="flex items-center gap-2">
                    <span className="w-3 h-3 rounded-full" style={{ background: domColor(code) }} />
                    <span className="truncate">{name || code}</span>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Selected node detail */}
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-3 min-h-[120px]">
            {selectedNode ? (
              <div className="space-y-2">
                <div>
                  <p className="text-sm font-semibold text-gray-800 leading-tight">{selectedNode.label}</p>
                  <p className="text-xs text-gray-400">{selectedNode.kp_id} · {selectedNode.domain_name}</p>
                </div>
                {selectedNode.accuracy != null ? (
                  <div className="flex items-center gap-2">
                    <span className="text-lg font-bold" style={{ color: perfColor(selectedNode.accuracy) }}>
                      {Math.round(selectedNode.accuracy * 100)}%
                    </span>
                    <span className="text-xs text-gray-400">{selectedNode.correct}/{selectedNode.total}</span>
                  </div>
                ) : (
                  <p className="text-xs text-gray-400 italic">{t.notTested ?? '本课程未测'}</p>
                )}
                {prereqs.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mt-1">{t.prereqChain ?? '前置'}</p>
                    {prereqs.map(id => (
                      <button key={id} onClick={() => setSelected(id)}
                        className="block text-xs text-orange-600 hover:underline text-left truncate w-full">
                        ← {labelOf(id)}
                      </button>
                    ))}
                  </div>
                )}
                {successors.length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mt-1">{t.successors ?? '后继'}</p>
                    {successors.map(id => (
                      <button key={id} onClick={() => setSelected(id)}
                        className="block text-xs text-green-600 hover:underline text-left truncate w-full">
                        → {labelOf(id)}
                      </button>
                    ))}
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-gray-300 text-center pt-8">
                {t.clickNode ?? '点击节点查看详情'}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  )
}
