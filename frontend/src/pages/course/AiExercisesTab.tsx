import { useEffect, useState } from 'react'
import { useLang } from '../../i18n'
import { Card, Loading, ErrorBox, Empty } from '../../components/ui'

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

async function apiGet(path: string) {
  const res = await fetch(`${BASE}${path}`, { credentials: 'include' })
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `${path} failed`)
  return res.json()
}
async function apiPost(path: string, body: unknown) {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error((await res.json().catch(() => ({}))).detail || `${path} failed`)
  return res.json()
}

interface KP { kp_code: string; label: string; accuracy: number | null; total: number }
interface Opt { label: string; text: string; is_correct: boolean }
interface PendingQ {
  question_id: number; type: string; stem: string; correct_answer: string
  explanation: string; difficulty: number; kp_label: string; kp_code: string; options: Opt[]
}
interface Engagement { student_no: string; name: string; attempts: number; correct: number; accuracy: number | null }

export default function AiExercisesTab({ courseCode }: { courseCode: string }) {
  const { lang, t } = useLang()
  const [configured, setConfigured] = useState<boolean | null>(null)
  const [kps, setKps] = useState<KP[]>([])
  const [kpCode, setKpCode] = useState('')
  const [count, setCount] = useState(3)
  const [difficulty, setDifficulty] = useState(3)
  const [genLang, setGenLang] = useState<'zh' | 'en'>(lang)

  const [pending, setPending] = useState<PendingQ[]>([])
  const [engagement, setEngagement] = useState<Engagement[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [generating, setGenerating] = useState(false)
  const [notice, setNotice] = useState('')

  const loadPending = () =>
    apiGet(`/api/llm/pending?course_code=${courseCode}`).then(setPending).catch(() => {})
  const loadEngagement = () =>
    apiGet(`/api/llm/practice?course_code=${courseCode}`).then(setEngagement).catch(() => {})

  useEffect(() => {
    setLoading(true); setError('')
    Promise.all([
      apiGet('/api/llm/status').then(s => setConfigured(s.configured)).catch(() => setConfigured(false)),
      apiGet(`/api/llm/kps?course_code=${courseCode}`).then((data: KP[]) => {
        setKps(data)
        if (data.length) setKpCode(data[0].kp_code)
      }),
      loadPending(),
      loadEngagement(),
    ]).catch(e => setError(String(e.message || e))).finally(() => setLoading(false))
  }, [courseCode])

  const handleGenerate = async () => {
    if (!kpCode) return
    setGenerating(true); setError(''); setNotice('')
    try {
      const r = await apiPost('/api/llm/generate', {
        course_code: courseCode, kp_code: kpCode, count, difficulty, lang: genLang,
      })
      setNotice(t.aiGenerated?.(r.created, r.kp_label) ?? `已生成 ${r.created} 题`)
      await loadPending()
    } catch (e) {
      setError(String((e as Error).message || e))
    } finally {
      setGenerating(false)
    }
  }

  const act = async (path: string, question_id: number) => {
    await apiPost(path, { question_id }).catch(e => setError(String((e as Error).message || e)))
    setPending(p => p.filter(q => q.question_id !== question_id))
  }

  const diffLabel = (d: number) => (d <= 1 ? t.diffEasy ?? '易' : d >= 5 ? t.diffHard ?? '难' : t.diffMid ?? '中')

  if (loading) return <Loading />
  if (error && configured === null) return <ErrorBox message={error} />

  return (
    <div className="space-y-5">
      {configured === false && (
        <div className="bg-amber-50 border border-amber-200 text-amber-800 rounded-xl p-4 text-sm">
          {t.aiNotConfigured ?? '尚未配置 DeepSeek 密钥。请在 backend/.env 填入 DEEPSEEK_API_KEY 后重启后端。'}
        </div>
      )}

      {/* Generator */}
      <Card>
        <div className="flex flex-wrap items-end gap-3">
          <div className="flex-1 min-w-[220px]">
            <label className="block text-xs font-medium text-gray-500 mb-1">{t.aiPickKP ?? '知识点'}</label>
            <select value={kpCode} onChange={e => setKpCode(e.target.value)}
              className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-400">
              {kps.map(k => (
                <option key={k.kp_code} value={k.kp_code}>
                  {k.accuracy != null ? `${Math.round(k.accuracy * 100)}% · ` : ''}{k.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">{t.aiCount ?? '题数'}</label>
            <input type="number" min={1} max={10} value={count}
              onChange={e => setCount(Math.max(1, Math.min(10, Number(e.target.value))))}
              className="w-20 border border-gray-200 rounded-lg px-3 py-2 text-sm" />
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">{t.aiDifficulty ?? '难度'}</label>
            <select value={difficulty} onChange={e => setDifficulty(Number(e.target.value))}
              className="border border-gray-200 rounded-lg px-3 py-2 text-sm">
              <option value={1}>{t.diffEasy ?? '易'}</option>
              <option value={3}>{t.diffMid ?? '中'}</option>
              <option value={5}>{t.diffHard ?? '难'}</option>
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-gray-500 mb-1">{t.aiLang ?? '语言'}</label>
            <select value={genLang} onChange={e => setGenLang(e.target.value as 'zh' | 'en')}
              className="border border-gray-200 rounded-lg px-3 py-2 text-sm">
              <option value="zh">中文</option>
              <option value="en">EN</option>
            </select>
          </div>
          <button onClick={handleGenerate} disabled={generating || !kpCode || configured === false}
            className="px-4 py-2 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-semibold">
            {generating ? (t.aiGenerating ?? '生成中…') : (t.aiGenerate ?? '智能出题')}
          </button>
        </div>
        {notice && <p className="text-sm text-green-600 mt-3">{notice}</p>}
        {error && configured !== null && <p className="text-sm text-red-600 mt-3">{error}</p>}
        <p className="text-xs text-gray-400 mt-3">{t.aiHint ?? '生成的题目需审核通过后才会纳入题库与统计。'}</p>
      </Card>

      {/* Review queue */}
      <div>
        <h3 className="text-sm font-semibold text-gray-700 mb-3">
          {t.aiPendingTitle ?? '待审核'} <span className="text-gray-400">({pending.length})</span>
        </h3>
        {pending.length === 0 ? (
          <Empty text={t.aiNoPending ?? '暂无待审核题目。'} />
        ) : (
          <div className="space-y-3">
            {pending.map(q => (
              <div key={q.question_id} className="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
                <div className="flex items-start gap-2 mb-2">
                  <span className="text-xs px-2 py-0.5 rounded-full bg-blue-50 text-blue-600">{q.kp_label}</span>
                  <span className="text-xs px-2 py-0.5 rounded-full bg-gray-100 text-gray-500">{diffLabel(q.difficulty)}</span>
                  <span className="text-xs text-gray-400">
                    {q.type === 'true_false' ? (t.tfType ?? '判断题') : (t.scType ?? '单选题')}
                  </span>
                  <div className="ml-auto flex gap-2">
                    <button onClick={() => act('/api/llm/approve', q.question_id)}
                      className="text-xs px-3 py-1 rounded-lg bg-green-600 hover:bg-green-700 text-white">
                      {t.aiApprove ?? '通过'}
                    </button>
                    <button onClick={() => act('/api/llm/reject', q.question_id)}
                      className="text-xs px-3 py-1 rounded-lg border border-gray-200 text-gray-500 hover:bg-gray-50">
                      {t.aiReject ?? '删除'}
                    </button>
                  </div>
                </div>
                <p className="text-sm text-gray-800 mb-2 whitespace-pre-wrap">{q.stem}</p>
                <div className="space-y-1 mb-2">
                  {q.options.map(o => (
                    <div key={o.label} className={`text-sm flex gap-2 ${o.is_correct ? 'text-green-700 font-medium' : 'text-gray-600'}`}>
                      <span className="w-5">{o.label}.</span>
                      <span>{o.text}</span>
                      {o.is_correct && <span className="text-green-500">✓</span>}
                    </div>
                  ))}
                </div>
                {q.explanation && (
                  <p className="text-xs text-gray-500 bg-gray-50 rounded-lg p-2">
                    <span className="font-medium">{t.aiExplanation ?? '解析'}：</span>{q.explanation}
                  </p>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Practice engagement (implication) */}
      {engagement.length > 0 && (
        <div>
          <h3 className="text-sm font-semibold text-gray-700 mb-3">
            {t.aiEngagement ?? '练习参与'} <span className="text-gray-400">({engagement.length})</span>
          </h3>
          <div className="bg-white rounded-xl border border-gray-100 shadow-sm overflow-hidden">
            <table className="w-full text-sm">
              <thead>
                <tr className="text-left text-gray-400 border-b border-gray-100">
                  <th className="py-2 px-4 font-medium">{t.colStudent ?? '学生'}</th>
                  <th className="py-2 px-4 font-medium text-right">{t.aiAttempts ?? '练习次数'}</th>
                  <th className="py-2 px-4 font-medium text-right">{t.aiPracticeAcc ?? '练习正确率'}</th>
                </tr>
              </thead>
              <tbody>
                {engagement.map(e => (
                  <tr key={e.student_no} className="border-b border-gray-50">
                    <td className="py-2 px-4">
                      <span className="text-gray-800">{e.name || e.student_no}</span>
                      <span className="text-xs text-gray-400 ml-2">{e.student_no}</span>
                    </td>
                    <td className="py-2 px-4 text-right font-semibold text-gray-700">{e.attempts}</td>
                    <td className="py-2 px-4 text-right text-gray-600">
                      {e.accuracy != null ? `${Math.round(e.accuracy * 100)}%` : '—'}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
