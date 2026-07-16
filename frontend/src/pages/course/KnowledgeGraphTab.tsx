import { useEffect, useState } from 'react'
import { useLang } from '../../i18n'
import KnowledgeGraphView from './KnowledgeGraphView'
import PrereqTreeView from './PrereqTreeView'

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

async function apiFetch(path: string) {
  const res = await fetch(`${BASE}${path}`, { credentials: 'include' })
  if (!res.ok) throw new Error(`${path} failed`)
  return res.json()
}

interface Domain { domain_code: string; domain_name: string; kp_count: number }
interface KPNode { kp_id: string; label: string; domain_code: string; cognitive_level?: string }
interface Edge { source: string; target: string; strength: string; cross_domain: boolean }
interface WeakKP {
  kp_code: string; label: string; accuracy: number | null
  prerequisites: { id: string; label: string; domain_code: string; distance: number }[]
  has_graph_data: boolean
}

const DOMAIN_COLORS: Record<string, string> = {
  AII: '#6366f1', KR: '#8b5cf6', SR: '#ec4899', ML: '#f59e0b',
  DL: '#10b981', CNN: '#3b82f6', SEQ: '#06b6d4', ATT: '#84cc16',
  GEN: '#f97316', default: '#94a3b8',
}

function color(code: string) { return DOMAIN_COLORS[code] ?? DOMAIN_COLORS.default }

export default function KnowledgeGraphTab({ courseCode }: { courseCode: string }) {
  const { t } = useLang()
  const [domains, setDomains] = useState<Domain[]>([])
  const [selectedDomain, setSelectedDomain] = useState<string | null>(null)
  const [domainKPs, setDomainKPs] = useState<KPNode[]>([])
  const [selectedKP, setSelectedKP] = useState<string | null>(null)
  const [kpDetail, setKpDetail] = useState<any>(null)
  const [weakPrereqs, setWeakPrereqs] = useState<WeakKP[]>([])
  const [tab, setTab] = useState<'graph' | 'browse' | 'weak'>('graph')
  const [graphMode, setGraphMode] = useState<'tree' | 'global'>('tree')
  const [loading, setLoading] = useState(false)

  useEffect(() => {
    apiFetch('/api/kg/domains').then(setDomains).catch(() => {})
    setLoading(true)
    apiFetch(`/api/kg/weak-prereqs?course_code=${courseCode}`)
      .then(setWeakPrereqs).catch(() => {}).finally(() => setLoading(false))
  }, [courseCode])

  useEffect(() => {
    if (!selectedDomain) return
    apiFetch(`/api/kg/domains/${selectedDomain}/kps`).then(setDomainKPs)
    setSelectedKP(null); setKpDetail(null)
  }, [selectedDomain])

  useEffect(() => {
    if (!selectedKP) return
    apiFetch(`/api/kg/kp/${encodeURIComponent(selectedKP)}`).then(setKpDetail)
  }, [selectedKP])

  return (
    <div className="space-y-4">
      {/* Tab switcher */}
      <div className="flex gap-2 border-b border-gray-100 pb-2">
        {([
          ['graph',  t.graphView ?? '图谱可视化'],
          ['weak',   t.weakKPsWithPrereqs ?? '薄弱KP + 前置路径'],
          ['browse', t.browseGraph ?? '浏览知识图谱'],
        ] as const).map(([key, label]) => (
          <button key={key} onClick={() => setTab(key)}
            className={`px-3 py-1 text-sm rounded-md transition ${tab === key ? 'bg-blue-600 text-white' : 'text-gray-500 hover:text-gray-800'}`}>
            {label}
          </button>
        ))}
      </div>

      {/* ── Graph visualisation (focused tree by default, global on demand) ── */}
      {tab === 'graph' && (
        <div className="space-y-3">
          <div className="flex gap-1 bg-gray-100 rounded-lg p-0.5 w-max">
            {(['tree', 'global'] as const).map(m => (
              <button key={m} onClick={() => setGraphMode(m)}
                className={`px-3 py-1 text-xs rounded-md transition ${graphMode === m ? 'bg-white shadow-sm text-gray-800 font-medium' : 'text-gray-500'}`}>
                {m === 'tree' ? (t.treeTab ?? '聚焦树') : (t.globalTab ?? '全局图')}
              </button>
            ))}
          </div>
          {graphMode === 'tree'
            ? <PrereqTreeView courseCode={courseCode} />
            : <KnowledgeGraphView courseCode={courseCode} />}
        </div>
      )}

      {/* ── Weak KPs with prerequisite chains ── */}
      {tab === 'weak' && (
        <div>
          {loading && <p className="text-sm text-gray-400">{t.loading ?? '加载中…'}</p>}
          {!loading && weakPrereqs.length === 0 && (
            <p className="text-sm text-gray-400">{t.noData ?? '暂无数据。'}</p>
          )}
          <div className="space-y-4">
            {weakPrereqs.map(kp => (
              <div key={kp.kp_code} className="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
                <div className="flex items-center gap-3 mb-3">
                  <div className="flex-1">
                    <p className="font-medium text-gray-800">{kp.label}</p>
                    <p className="text-xs text-gray-400">{kp.kp_code}</p>
                  </div>
                  <div className="text-right">
                    <span className="text-lg font-bold text-red-500">
                      {kp.accuracy != null ? `${Math.round(kp.accuracy * 100)}%` : '—'}
                    </span>
                    <p className="text-xs text-gray-400">{t.accuracy ?? '正确率'}</p>
                  </div>
                </div>

                {kp.has_graph_data ? (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mb-2">
                      {t.prereqChain ?? '前置知识链路'}
                    </p>
                    <div className="flex flex-wrap gap-2 items-center">
                      {kp.prerequisites.map((pre, i) => (
                        <span key={pre.id} className="flex items-center gap-1">
                          <span
                            className="px-2 py-1 rounded-lg text-xs text-white font-medium"
                            style={{ backgroundColor: color(pre.domain_code) }}
                            title={pre.domain_code}
                          >
                            {pre.label}
                          </span>
                          {i < kp.prerequisites.length - 1 && (
                            <span className="text-gray-300 text-xs">→</span>
                          )}
                        </span>
                      ))}
                      <span className="text-gray-300 text-xs">→</span>
                      <span className="px-2 py-1 rounded-lg text-xs bg-red-100 text-red-700 font-semibold border border-red-200">
                        {kp.label}
                      </span>
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-gray-300 italic">
                    {t.noGraphData ?? '知识图谱中暂无此KP的前置数据'}
                  </p>
                )}
              </div>
            ))}
          </div>
        </div>
      )}

      {/* ── Graph browser ── */}
      {tab === 'browse' && (
        <div className="grid grid-cols-3 gap-4">
          {/* Domain list */}
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
            <p className="text-xs font-semibold text-gray-500 mb-3">{t.domains ?? '知识领域'}</p>
            <div className="space-y-1">
              {domains.map(d => (
                <button key={d.domain_code}
                  onClick={() => setSelectedDomain(d.domain_code)}
                  className={`w-full text-left px-3 py-2 rounded-lg text-sm transition flex items-center gap-2
                    ${selectedDomain === d.domain_code ? 'bg-blue-50 text-blue-700 font-medium' : 'hover:bg-gray-50 text-gray-700'}`}>
                  <span className="w-2 h-2 rounded-full flex-shrink-0" style={{ backgroundColor: color(d.domain_code) }} />
                  <span className="flex-1 truncate">{d.domain_name || d.domain_code}</span>
                  <span className="text-xs text-gray-400">{d.kp_count}</span>
                </button>
              ))}
              {domains.length === 0 && (
                <p className="text-xs text-gray-300 text-center py-4">Neo4j non connecté</p>
              )}
            </div>
          </div>

          {/* KP list */}
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-4 overflow-y-auto max-h-96">
            <p className="text-xs font-semibold text-gray-500 mb-3">
              {selectedDomain ? `${selectedDomain} — ${t.knowledgePoints ?? '知识点'}` : t.selectDomain ?? '选择领域'}
            </p>
            <div className="space-y-1">
              {domainKPs.map(kp => (
                <button key={kp.kp_id}
                  onClick={() => setSelectedKP(kp.kp_id)}
                  className={`w-full text-left px-3 py-2 rounded-lg text-sm transition
                    ${selectedKP === kp.kp_id ? 'bg-blue-50 text-blue-700 font-medium' : 'hover:bg-gray-50 text-gray-700'}`}>
                  <p className="truncate">{kp.label}</p>
                  <p className="text-xs text-gray-400">{kp.kp_id} · {kp.cognitive_level}</p>
                </button>
              ))}
            </div>
          </div>

          {/* KP detail */}
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
            {kpDetail ? (
              <div className="space-y-3">
                <div>
                  <p className="font-semibold text-gray-800">{kpDetail.label}</p>
                  <p className="text-xs text-gray-400">{kpDetail.kp_id} · {kpDetail.domain_name}</p>
                  {kpDetail.cognitive_level && (
                    <span className="inline-block mt-1 px-2 py-0.5 bg-blue-50 text-blue-600 text-xs rounded-full">
                      {kpDetail.cognitive_level}
                    </span>
                  )}
                </div>
                {kpDetail.description && (
                  <p className="text-xs text-gray-600 leading-relaxed">{kpDetail.description}</p>
                )}
                {kpDetail.prereqs?.filter((p: any) => p.kp_id).length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mb-1">{t.prereqChain ?? '前置'}</p>
                    <div className="space-y-1">
                      {kpDetail.prereqs.filter((p: any) => p.kp_id).map((p: any) => (
                        <div key={p.kp_id} className="flex items-center gap-2 text-xs">
                          <span className="w-1.5 h-1.5 rounded-full bg-orange-400" />
                          <span className="text-gray-700">{p.label}</span>
                          <span className="text-gray-300">{p.strength}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
                {kpDetail.successors?.filter((s: any) => s.kp_id).length > 0 && (
                  <div>
                    <p className="text-xs font-semibold text-gray-500 mb-1">{t.successors ?? '后继'}</p>
                    <div className="space-y-1">
                      {kpDetail.successors.filter((s: any) => s.kp_id).map((s: any) => (
                        <div key={s.kp_id} className="flex items-center gap-2 text-xs">
                          <span className="w-1.5 h-1.5 rounded-full bg-green-400" />
                          <span className="text-gray-700">{s.label}</span>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-xs text-gray-300 text-center py-8">{t.selectKP ?? '选择知识点'}</p>
            )}
          </div>
        </div>
      )}
    </div>
  )
}
