import { useEffect, useMemo, useState } from 'react'
import { useLang } from '../../i18n'
import { Loading, ErrorBox } from '../../components/ui'

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

interface GNode {
  kp_id: string; label: string; domain_code: string; domain_name: string
  total: number; correct: number; accuracy: number | null
}
interface GEdge { source: string; target: string; strength: string; cross_domain: boolean }

function perfColor(acc: number | null): string {
  if (acc == null) return '#9ca3af'
  if (acc < 0.4) return '#ef4444'
  if (acc < 0.7) return '#f59e0b'
  return '#22c55e'
}
function perfTint(acc: number | null): string {
  if (acc == null) return '#f3f4f6'
  if (acc < 0.4) return '#fef2f2'
  if (acc < 0.7) return '#fffbeb'
  return '#f0fdf4'
}

// layout constants
const COL_W = 200
const CARD_W = 158
const CARD_H = 46
const ROW_H = 62
const MX = 24
const MY = 30

export default function PrereqTreeView({ courseCode }: { courseCode: string }) {
  const { t } = useLang()
  const [data, setData] = useState<{ nodes: GNode[]; edges: GEdge[] } | null>(null)
  const [loading, setLoading] = useState(true)
  const [err, setErr] = useState('')
  const [focus, setFocus] = useState<string | null>(null)
  const [showSucc, setShowSucc] = useState(true)

  useEffect(() => {
    setLoading(true); setErr('')
    fetch(`${BASE}/api/kg/graph?course_code=${encodeURIComponent(courseCode)}`, { credentials: 'include' })
      .then(r => { if (!r.ok) throw new Error('graph fetch failed'); return r.json() })
      .then((d: { nodes: GNode[]; edges: GEdge[] }) => {
        setData(d)
        // default focus = weakest tested KP that actually has links in the graph
        const linked = new Set<string>()
        d.edges.forEach(e => { linked.add(e.source); linked.add(e.target) })
        const tested = d.nodes.filter(n => n.total > 0 && n.accuracy != null)
          .sort((a, b) => (a.accuracy! - b.accuracy!))
        const best = tested.find(n => linked.has(n.kp_id)) ?? tested[0]
          ?? d.nodes.find(n => linked.has(n.kp_id)) ?? d.nodes[0]
        setFocus(best?.kp_id ?? null)
      })
      .catch(e => setErr(String(e)))
      .finally(() => setLoading(false))
  }, [courseCode])

  const nodeById = useMemo(() => new Map((data?.nodes ?? []).map(n => [n.kp_id, n])), [data])

  // adjacency
  const { parents, children } = useMemo(() => {
    const parents = new Map<string, string[]>()  // X -> its prerequisites (edges *->X)
    const children = new Map<string, string[]>() // X -> its dependents  (edges X->*)
    data?.nodes.forEach(n => { parents.set(n.kp_id, []); children.set(n.kp_id, []) })
    data?.edges.forEach(e => {
      if (children.has(e.source)) children.get(e.source)!.push(e.target)
      if (parents.has(e.target)) parents.get(e.target)!.push(e.source)
    })
    return { parents, children }
  }, [data])

  // compute the focused sub-graph: ancestors (prereqs) left, descendants (dependents) right
  const layout = useMemo(() => {
    if (!focus || !data) return null

    // longest path from a node down to focus (following dependents) → ancestor depth
    const upMemo = new Map<string, number>()
    const depthToFocus = (id: string): number => {
      if (id === focus) return 0
      if (upMemo.has(id)) return upMemo.get(id)!
      upMemo.set(id, -Infinity)
      let best = -Infinity
      for (const c of children.get(id) ?? []) {
        const d = depthToFocus(c)
        if (d > -Infinity) best = Math.max(best, d + 1)
      }
      upMemo.set(id, best)
      return best
    }
    // longest path from focus down to a node (following dependents) → descendant depth
    const downMemo = new Map<string, number>()
    const depthFromFocus = (id: string): number => {
      if (id === focus) return 0
      if (downMemo.has(id)) return downMemo.get(id)!
      downMemo.set(id, -Infinity)
      let best = -Infinity
      for (const p of parents.get(id) ?? []) {
        const d = depthFromFocus(p)
        if (d > -Infinity) best = Math.max(best, d + 1)
      }
      downMemo.set(id, best)
      return best
    }

    const signed = new Map<string, number>()
    signed.set(focus, 0)
    for (const n of data.nodes) {
      if (n.kp_id === focus) continue
      const up = depthToFocus(n.kp_id)
      if (up > 0 && isFinite(up)) { signed.set(n.kp_id, -up); continue }
      if (showSucc) {
        const down = depthFromFocus(n.kp_id)
        if (down > 0 && isFinite(down)) signed.set(n.kp_id, down)
      }
    }

    // group into columns
    const cols = new Map<number, string[]>()
    for (const [id, s] of signed) {
      if (!cols.has(s)) cols.set(s, [])
      cols.get(s)!.push(id)
    }
    const colKeys = [...cols.keys()].sort((a, b) => a - b)
    const minS = colKeys[0], maxS = colKeys[colKeys.length - 1]
    const maxRows = Math.max(...[...cols.values()].map(v => v.length), 1)

    const width = MX * 2 + (maxS - minS) * COL_W + CARD_W
    const height = MY * 2 + maxRows * ROW_H

    const pos = new Map<string, { x: number; y: number }>()
    for (const s of colKeys) {
      const ids = cols.get(s)!.slice().sort((a, b) => {
        const na = nodeById.get(a), nb = nodeById.get(b)
        return (na!.domain_code + na!.label).localeCompare(nb!.domain_code + nb!.label)
      })
      const colX = MX + (s - minS) * COL_W + CARD_W / 2
      const colTop = MY + (height - MY * 2 - ids.length * ROW_H) / 2
      ids.forEach((id, i) => pos.set(id, { x: colX, y: colTop + i * ROW_H + CARD_H / 2 }))
    }

    return { pos, width, height, visible: signed }
  }, [focus, data, parents, children, nodeById, showSucc])

  if (loading) return <Loading text={t.loading ?? '加载中…'} />
  if (err) return <ErrorBox message={err} />
  if (!data || data.nodes.length === 0)
    return <div className="text-sm text-gray-400 py-8 text-center">Neo4j 未连接或图谱为空。</div>

  const testedSorted = data.nodes.filter(n => n.total > 0 && n.accuracy != null)
    .sort((a, b) => a.accuracy! - b.accuracy!)
  const focusNode = focus ? nodeById.get(focus) : null

  const visEdges = layout
    ? data.edges.filter(e => layout.pos.has(e.source) && layout.pos.has(e.target))
    : []
  const hasLinks = layout && layout.visible.size > 1

  return (
    <div className="space-y-3">
      {/* Controls */}
      <div className="flex flex-wrap items-center gap-3">
        <label className="text-sm text-gray-500">{t.treeFocus ?? '聚焦知识点'}</label>
        <select
          value={focus ?? ''}
          onChange={e => setFocus(e.target.value)}
          className="text-sm border border-gray-200 rounded-lg px-2 py-1 max-w-xs focus:outline-none focus:ring-2 focus:ring-blue-400"
        >
          <optgroup label={t.treeWeakGroup ?? '薄弱KP（正确率升序）'}>
            {testedSorted.map(n => (
              <option key={n.kp_id} value={n.kp_id}>
                {Math.round((n.accuracy ?? 0) * 100)}% · {n.label}
              </option>
            ))}
          </optgroup>
          <optgroup label={t.treeAllGroup ?? '全部知识点'}>
            {data.nodes.map(n => (
              <option key={n.kp_id} value={n.kp_id}>{n.label}</option>
            ))}
          </optgroup>
        </select>

        <label className="flex items-center gap-1.5 text-sm text-gray-500 ml-2">
          <input type="checkbox" checked={showSucc} onChange={e => setShowSucc(e.target.checked)} />
          {t.treeShowSucc ?? '显示后继'}
        </label>

        <span className="text-xs text-gray-400 ml-auto">{t.treeHint ?? '点击任意节点即可重新聚焦'}</span>
      </div>

      {/* Focus summary */}
      {focusNode && (
        <div className="flex items-center gap-3 bg-gray-50 rounded-lg px-3 py-2">
          <span className="w-3 h-3 rounded-full" style={{ background: perfColor(focusNode.accuracy) }} />
          <span className="font-medium text-gray-800">{focusNode.label}</span>
          <span className="text-xs text-gray-400">{focusNode.kp_id} · {focusNode.domain_name}</span>
          {focusNode.accuracy != null && (
            <span className="text-sm font-semibold ml-auto" style={{ color: perfColor(focusNode.accuracy) }}>
              {Math.round(focusNode.accuracy * 100)}% ({focusNode.correct}/{focusNode.total})
            </span>
          )}
        </div>
      )}

      {/* Tree */}
      <div className="bg-white rounded-xl border border-gray-100 shadow-sm overflow-auto" style={{ maxHeight: 560 }}>
        {!hasLinks ? (
          <div className="text-sm text-gray-400 py-12 text-center">
            {t.treeNoLinks ?? '该知识点在图谱中暂无前置/后继关系。'}
          </div>
        ) : layout && (
          <svg viewBox={`0 0 ${layout.width} ${layout.height}`}
               width={layout.width} height={layout.height}
               className="min-w-full" style={{ maxWidth: 'none' }}>
            <defs>
              <marker id="tarrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="6" markerHeight="6" orient="auto-start-reverse">
                <path d="M0,0 L10,5 L0,10 z" fill="#cbd5e1" />
              </marker>
            </defs>

            {/* edges */}
            {visEdges.map((e, i) => {
              const a = layout.pos.get(e.source)!; const b = layout.pos.get(e.target)!
              const x1 = a.x + CARD_W / 2, y1 = a.y
              const x2 = b.x - CARD_W / 2, y2 = b.y
              const mx = (x1 + x2) / 2
              return (
                <path key={i}
                  d={`M ${x1} ${y1} C ${mx} ${y1}, ${mx} ${y2}, ${x2} ${y2}`}
                  fill="none" stroke={e.strength === '强' ? '#94a3b8' : '#d1d5db'}
                  strokeWidth={e.strength === '强' ? 1.6 : 1}
                  strokeDasharray={e.strength === '弱' ? '4 3' : undefined}
                  markerEnd="url(#tarrow)" />
              )
            })}

            {/* nodes */}
            {[...layout.visible.keys()].map(id => {
              const n = nodeById.get(id)!; const p = layout.pos.get(id)!
              const isFocus = id === focus
              return (
                <g key={id} transform={`translate(${p.x - CARD_W / 2},${p.y - CARD_H / 2})`}
                   style={{ cursor: 'pointer' }} onClick={() => setFocus(id)}>
                  <rect width={CARD_W} height={CARD_H} rx={8}
                    fill={perfTint(n.accuracy)}
                    stroke={isFocus ? '#1e293b' : perfColor(n.accuracy)}
                    strokeWidth={isFocus ? 2.5 : 1.5} />
                  <rect width={4} height={CARD_H} rx={2} fill={perfColor(n.accuracy)} />
                  <text x={12} y={19} fontSize={12} fontWeight={isFocus ? 700 : 500} fill="#1f2937">
                    {n.label.length > 11 ? n.label.slice(0, 10) + '…' : n.label}
                  </text>
                  <text x={12} y={35} fontSize={10} fill="#9ca3af">
                    {n.accuracy != null ? `${Math.round(n.accuracy * 100)}% · ${n.correct}/${n.total}` : (t.notTested ?? '未测')}
                  </text>
                </g>
              )
            })}
          </svg>
        )}
      </div>

      {/* Legend */}
      <div className="flex items-center gap-4 text-xs text-gray-500">
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-[#ef4444]" />&lt; 40%</span>
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-[#f59e0b]" />40–70%</span>
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-[#22c55e]" />≥ 70%</span>
        <span className="flex items-center gap-1.5"><span className="w-3 h-3 rounded-full bg-[#9ca3af]" />{t.notTested ?? '未测'}</span>
        <span className="ml-auto">← {t.treePrereq ?? '前置'} · {t.treeSucc ?? '后继'} →</span>
      </div>
    </div>
  )
}
