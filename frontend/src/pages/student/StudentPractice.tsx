import { useEffect, useState } from 'react'
import { useLang } from '../../i18n'
import { Loading } from '../../components/ui'

const BASE = import.meta.env.VITE_API_BASE ?? 'http://localhost:8000'

async function apiGet(path: string) {
  const res = await fetch(`${BASE}${path}`, { credentials: 'include' })
  if (!res.ok) throw new Error(`${path} failed`)
  return res.json()
}
async function apiPost(path: string, body: unknown) {
  const res = await fetch(`${BASE}${path}`, {
    method: 'POST', credentials: 'include',
    headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`${path} failed`)
  return res.json()
}

interface PracticeKP { kp_code: string; label: string; exercise_count: number; accuracy: number | null }
interface Opt { label: string; text: string; is_correct?: boolean }
interface Exercise { question_id: number; type: string; stem: string; difficulty: number; options: Opt[] }
interface Feedback { is_correct: boolean; correct_label: string; explanation: string; options: Opt[] }

function pct(v: number | null) { return v == null ? '—' : `${Math.round(v * 100)}%` }

export default function StudentPractice({ courseCode }: { courseCode: string }) {
  const { t } = useLang()
  const [kps, setKps] = useState<PracticeKP[]>([])
  const [active, setActive] = useState<PracticeKP | null>(null)
  const [exercises, setExercises] = useState<Exercise[]>([])
  const [answers, setAnswers] = useState<Record<number, string>>({})
  const [feedback, setFeedback] = useState<Record<number, Feedback>>({})
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    setLoading(true); setActive(null)
    apiGet(`/api/student/me/practice-kps?course_code=${courseCode}`)
      .then(setKps).catch(() => setKps([])).finally(() => setLoading(false))
  }, [courseCode])

  const openKp = async (kp: PracticeKP) => {
    setActive(kp); setExercises([]); setAnswers({}); setFeedback({})
    const data = await apiGet(`/api/student/me/exercises?course_code=${courseCode}&kp_code=${encodeURIComponent(kp.kp_code)}`)
    setExercises(data)
  }

  const submit = async (q: Exercise) => {
    const answer = answers[q.question_id]
    if (!answer) return
    const fb: Feedback = await apiPost('/api/student/me/exercises/submit', {
      course_code: courseCode, question_id: q.question_id, answer,
    })
    setFeedback(f => ({ ...f, [q.question_id]: fb }))
  }

  if (loading) return <Loading />

  // ── KP picker ───────────────────────────────────────────────────────────────
  if (!active) {
    if (kps.length === 0) {
      return (
        <div className="bg-yellow-50 border border-yellow-200 rounded-xl p-6 text-center text-yellow-700">
          {t.practiceNoKp ?? '暂无可练习的题目，等待老师布置。'}
        </div>
      )
    }
    return (
      <div className="space-y-3">
        <p className="text-sm text-gray-500">{t.practicePick ?? '选择要巩固的知识点'}</p>
        <div className="grid sm:grid-cols-2 gap-3">
          {kps.map(kp => (
            <button key={kp.kp_code} onClick={() => openKp(kp)}
              className="text-left bg-white rounded-xl border border-gray-100 shadow-sm p-4 hover:border-blue-300 transition">
              <p className="font-medium text-gray-800">{kp.label}</p>
              <div className="flex items-center gap-3 mt-1 text-xs text-gray-400">
                <span>{kp.exercise_count} {t.practiceAvailable ?? '道练习'}</span>
                {kp.accuracy != null && (
                  <span style={{ color: kp.accuracy < 0.6 ? '#ef4444' : '#22c55e' }}>
                    {t.practiceMyAcc ?? '我的正确率'} {pct(kp.accuracy)}
                  </span>
                )}
              </div>
            </button>
          ))}
        </div>
      </div>
    )
  }

  // ── Practice session ─────────────────────────────────────────────────────────
  const answered = Object.keys(feedback).length
  const correct = Object.values(feedback).filter(f => f.is_correct).length

  return (
    <div className="space-y-4">
      <div className="flex items-center gap-3">
        <button onClick={() => setActive(null)} className="text-sm text-blue-600 hover:underline">
          ← {t.practiceBack ?? '返回'}
        </button>
        <span className="font-medium text-gray-800">{active.label}</span>
        <span className="ml-auto text-sm text-gray-500">
          {t.practiceScore ?? '得分'}：{correct}/{answered}
        </span>
      </div>

      {exercises.length === 0 ? <Loading /> : (
        <div className="space-y-4">
          {exercises.map((q, i) => {
            const fb = feedback[q.question_id]
            return (
              <div key={q.question_id} className="bg-white rounded-xl border border-gray-100 shadow-sm p-4">
                <p className="text-sm text-gray-800 mb-3">
                  <span className="text-gray-400 mr-1">{i + 1}.</span>{q.stem}
                </p>
                <div className="space-y-2">
                  {q.options.map(o => {
                    const chosen = answers[q.question_id] === o.label
                    const isRight = fb && o.label === fb.correct_label
                    const isWrongPick = fb && chosen && !fb.is_correct
                    return (
                      <label key={o.label}
                        className={`flex items-center gap-2 text-sm rounded-lg px-3 py-2 border cursor-pointer transition
                          ${isRight ? 'border-green-300 bg-green-50 text-green-700'
                            : isWrongPick ? 'border-red-300 bg-red-50 text-red-700'
                            : chosen ? 'border-blue-300 bg-blue-50' : 'border-gray-100 hover:bg-gray-50'}`}>
                        <input type="radio" name={`q${q.question_id}`} disabled={!!fb}
                          checked={chosen}
                          onChange={() => setAnswers(a => ({ ...a, [q.question_id]: o.label }))} />
                        <span className="w-5">{o.label}.</span>
                        <span className="flex-1">{o.text}</span>
                        {isRight && <span className="text-green-500">✓</span>}
                      </label>
                    )
                  })}
                </div>

                {!fb ? (
                  <button onClick={() => submit(q)} disabled={!answers[q.question_id]}
                    className="mt-3 px-4 py-1.5 rounded-lg bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white text-sm">
                    {t.practiceSubmit ?? '提交'}
                  </button>
                ) : (
                  <div className="mt-3">
                    <p className={`text-sm font-medium ${fb.is_correct ? 'text-green-600' : 'text-red-500'}`}>
                      {fb.is_correct ? (t.practiceCorrect ?? '回答正确！') : (t.practiceWrong ?? '回答错误')}
                    </p>
                    {fb.explanation && (
                      <p className="text-xs text-gray-500 bg-gray-50 rounded-lg p-2 mt-1">
                        <span className="font-medium">{t.aiExplanation ?? '解析'}：</span>{fb.explanation}
                      </p>
                    )}
                  </div>
                )}
              </div>
            )
          })}
        </div>
      )}
    </div>
  )
}
