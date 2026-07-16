import { useRef, useState } from 'react'
import { api } from '../services/api'
import { useLang } from '../i18n'

const BASE = import.meta.env.VITE_API_URL || 'http://localhost:8000'

type ZoneState = { state: 'idle' | 'busy' | 'ok' | 'err'; msg: string }
const IDLE: ZoneState = { state: 'idle', msg: '' }

export default function UploadPanel({ courseCode, onDone }: { courseCode: string; onDone: () => void }) {
  const { t } = useLang()
  const [zones, setZones] = useState<Record<string, ZoneState>>({ qb: IDLE, ce: IDLE, sa: IDLE })
  const setZone = (k: string, z: ZoneState) => setZones((s) => ({ ...s, [k]: z }))
  const [link, setLink] = useState<ZoneState>(IDLE)

  async function resyncKg() {
    setLink({ state: 'busy', msg: '' })
    try {
      const res = await fetch(`${BASE}/api/llm/link-kps?course_code=${courseCode}`, {
        method: 'POST', credentials: 'include',
      })
      const data = await res.json()
      if (!res.ok) throw new Error(data.detail || 'failed')
      setLink({ state: 'ok', msg: t.aiLinked?.(data.linked ?? 0) ?? `已关联 ${data.linked ?? 0}` })
    } catch (e: unknown) {
      setLink({ state: 'err', msg: (e as Error).message || String(e) })
    }
  }

  async function upload(kind: 'qb' | 'ce' | 'sa', file: File) {
    setZone(kind, { state: 'busy', msg: t.uploading(file.name) })
    try {
      const r =
        kind === 'qb' ? await api.uploadQuestionBank(file, courseCode)
        : kind === 'ce' ? await api.uploadClassExport(file, courseCode)
        : await api.uploadStudentAnswers(file, courseCode)
      setZone(kind, { state: 'ok', msg: r.message || t.importDone })
      onDone()
    } catch (e: unknown) {
      const err = e as { response?: { data?: { detail?: string } }; message?: string }
      setZone(kind, { state: 'err', msg: err?.response?.data?.detail || err?.message || t.importFailed })
    }
  }

  return (
    <div className="space-y-3">
      <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
        <DropZone title={t.zoneClassData} hint={t.zoneClassHint} accept=".xlsx" zone={zones.ce} onFile={(f) => upload('ce', f)} />
        <DropZone title={t.zoneQBData} hint={t.zoneQBHint} accept=".xls,.xlsx" zone={zones.qb} onFile={(f) => upload('qb', f)} />
        <DropZone title={t.zoneStudentData} hint={t.zoneStudentHint} accept=".zip" zone={zones.sa} onFile={(f) => upload('sa', f)} />
      </div>

      {/* Liaison des knowledge points au graphe (automatique à l'import du题库) */}
      <div className="flex items-center gap-3 flex-wrap border-t border-gray-100 pt-3">
        <span className="text-xs text-gray-400">
          {t.kgSyncHint ?? '题库知识点在导入时会自动关联到知识图谱（标准化命名）。'}
        </span>
        <button onClick={resyncKg} disabled={link.state === 'busy'}
          className="text-xs px-3 py-1 rounded-lg border border-gray-200 text-gray-600 hover:bg-gray-50 disabled:opacity-50">
          {link.state === 'busy' ? '…' : (t.kgResync ?? '重新关联知识图谱')}
        </button>
        {link.msg && (
          <span className={`text-xs ${link.state === 'err' ? 'text-red-600' : 'text-green-700'}`}>{link.msg}</span>
        )}
      </div>
    </div>
  )
}

function DropZone({
  title, hint, accept, zone, onFile,
}: {
  title: string; hint: string; accept: string; zone: ZoneState; onFile: (f: File) => void
}) {
  const ref = useRef<HTMLInputElement>(null)
  const [over, setOver] = useState(false)
  const busy = zone.state === 'busy'
  const border =
    over ? 'border-blue-400 bg-blue-50'
    : zone.state === 'ok' ? 'border-green-300 bg-green-50'
    : zone.state === 'err' ? 'border-red-300 bg-red-50'
    : 'border-gray-300 bg-gray-50'

  return (
    <div
      onClick={() => !busy && ref.current?.click()}
      onDragOver={(e) => { e.preventDefault(); setOver(true) }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => { e.preventDefault(); setOver(false); const f = e.dataTransfer.files?.[0]; if (f) onFile(f) }}
      className={`border-2 border-dashed rounded-xl p-4 text-center cursor-pointer transition ${border}`}
    >
      <input
        ref={ref} type="file" accept={accept} className="hidden"
        onChange={(e) => { const f = e.target.files?.[0]; if (f) onFile(f); e.target.value = '' }}
      />
      <div className="text-2xl mb-1">{busy ? '⏳' : zone.state === 'ok' ? '✅' : zone.state === 'err' ? '⚠️' : '📁'}</div>
      <div className="text-sm font-medium text-gray-800">{title}</div>
      <div className="text-xs text-gray-400">{hint}</div>
      {zone.msg && (
        <div className={`text-xs mt-2 break-words ${
          zone.state === 'err' ? 'text-red-600' : zone.state === 'ok' ? 'text-green-700' : 'text-gray-500'
        }`}>
          {zone.msg}
        </div>
      )}
    </div>
  )
}
