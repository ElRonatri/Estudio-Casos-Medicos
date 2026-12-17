import { useEffect, useMemo, useState } from 'react'
import { AlertTriangle, ArrowLeft, ChevronDown, ChevronRight, FileUp, Merge, Save, Scissors } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { formatDay, todayKey } from '../format-date.js'
import { errorText } from '../usePolling.js'
import { Badge, Button, Card, ErrorBanner, cx } from '../components/ui.jsx'
import { HEADER_KEY, cutAt, mergeWithPrevious, problems, setDate, toPayload, validDay, withUid } from '../sala-parts.js'

const STATUS_TONE = { new: 'indigo', same: 'slate', changed: 'amber' }

function PartText({ part, onCut }) {
  const { t } = useI18n()
  const lines = part.text.replace(/\n$/, '').split('\n')
  return (
    <div className="max-h-96 overflow-y-auto rounded-lg border border-slate-200 bg-slate-50 py-1 font-mono text-xs dark:border-slate-700 dark:bg-slate-950" data-testid="part-text">
      {lines.map((line, i) => (
        <div key={i} className="group flex min-h-[1.25rem] items-start gap-2 px-3 hover:bg-indigo-50 dark:hover:bg-slate-800">
          <span className="min-w-0 flex-1 whitespace-pre-wrap break-words text-slate-700 dark:text-slate-300">{line || ' '}</span>
          {i > 0 && line.trim() && (
            <button
              type="button"
              onClick={() => onCut(i)}
              data-testid="cut-here"
              className="invisible flex shrink-0 items-center gap-1 rounded px-1.5 text-[11px] font-sans font-medium text-indigo-700 hover:bg-indigo-100 group-hover:visible focus:visible dark:text-indigo-300 dark:hover:bg-slate-700"
            >
              <Scissors className="h-3 w-3" aria-hidden />
              {t('import.cutHere')}
            </button>
          )}
        </div>
      ))}
    </div>
  )
}

function PartRow({ part, index, status, replace, onReplace, onDate, onMerge, onCut, invalid }) {
  const { t, lang } = useI18n()
  const [open, setOpen] = useState(false)
  const isHeader = part.key === HEADER_KEY
  return (
    <li className={cx('px-4 py-3', invalid && 'bg-amber-50/60 dark:bg-amber-950/20')} data-testid={`part-${index}`}>
      <div className="flex flex-wrap items-center gap-3">
        <button type="button" onClick={() => setOpen(!open)} className="text-slate-500 hover:text-indigo-600" aria-label={open ? t('import.hide') : t('import.show')} title={open ? t('import.hide') : t('import.show')}>
          {open ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />}
        </button>
        {isHeader ? (
          <span className="w-40 text-sm font-medium text-slate-700 dark:text-slate-200">{t('import.header')}</span>
        ) : (
          <label className="flex items-center gap-2">
            <span className="sr-only">{t('import.date')}</span>
            <input
              type="date"
              value={part.key}
              onChange={(e) => onDate(e.target.value)}
              data-testid="part-date"
              className={cx('w-40 rounded-lg border bg-white px-2 py-1 text-sm outline-none focus:ring-2 focus:ring-indigo-600 dark:bg-slate-950',
                invalid ? 'border-amber-400' : 'border-slate-200 dark:border-slate-700')}
            />
          </label>
        )}
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm text-slate-700 dark:text-slate-200">{part.title || (validDay(part.key) ? formatDay(part.key, lang) : '')}</p>
          <div className="mt-0.5 flex flex-wrap items-center gap-2 text-xs text-slate-500 dark:text-slate-400">
            {!isHeader && part.notes > 0 && <span>{t('import.notes', part.notes)}</span>}
            {part.findings > 0 && <Badge tone="amber" icon={AlertTriangle}>{t('import.findings', part.findings)}</Badge>}
          </div>
        </div>
        {status && <Badge tone={STATUS_TONE[status]}>{t(`import.status.${status}`)}</Badge>}
        {status === 'changed' && (
          <label className="flex items-center gap-1.5 text-xs text-slate-600 dark:text-slate-300">
            <input type="checkbox" checked={replace} onChange={(e) => onReplace(e.target.checked)} data-testid="part-replace" />
            {t('import.replace')}
          </label>
        )}
        {index > 0 && (
          <Button variant="ghost" icon={Merge} onClick={onMerge} data-testid="part-merge" title={t('import.merge')}>
            <span className="hidden sm:inline">{t('import.merge')}</span>
          </Button>
        )}
      </div>
      {open && (
        <div className="mt-3">
          <PartText part={part} onCut={onCut} />
        </div>
      )}
    </li>
  )
}

export default function SalaImportView({ caseId = null, onBack, onDone }) {
  const { t } = useI18n()
  const [fileName, setFileName] = useState(null)
  const [parts, setParts] = useState(null)
  const [warnings, setWarnings] = useState([])
  const [whole, setWhole] = useState(null)
  const [mode, setMode] = useState(caseId ? 'existing' : 'new')
  const [newId, setNewId] = useState('')
  const [existingId, setExistingId] = useState(caseId ?? '')
  const [cases, setCases] = useState([])
  const [compare, setCompare] = useState(null) // { exists, items, id_findings } | { error }
  const [replace, setReplace] = useState(() => new Set())
  const [error, setError] = useState(null)
  const [saving, setSaving] = useState(false)

  const targetId = (mode === 'new' ? newId : existingId).trim()

  useEffect(() => {
    backend.listSala().then((res) => res.ok && setCases(res.cases))
  }, [])

  const choose = async () => {
    setError(null)
    const res = await backend.chooseHistory()
    if (res.cancelled) return
    if (!res.ok) return setError(errorText(t, res))
    setFileName(res.file_name)
    setParts(res.parts.map(withUid))
    setWarnings(res.warnings)
    setWhole(res.whole ?? null)
    setReplace(new Set())
  }

  const badUids = useMemo(() => (parts ? problems(parts) : []), [parts])
  const payload = useMemo(() => (parts ? toPayload(parts) : []), [parts])

  // Estado de cada parte frente a lo guardado (nuevo / sin cambios / cambió).
  useEffect(() => {
    setCompare(null)
    if (!targetId || !payload.length || badUids.length) return
    let alive = true
    const id = setTimeout(async () => {
      const res = await backend.compareImport(targetId, payload)
      if (alive) setCompare(res.ok ? res : { error: res.error })
    }, 250)
    return () => {
      alive = false
      clearTimeout(id)
    }
  }, [targetId, payload, badUids.length])

  const statusOf = (key) => compare?.items?.find((i) => i.key === key)?.status
  const existsConflict = mode === 'new' && compare?.exists
  const counts = useMemo(() => {
    const items = compare?.items ?? []
    const added = items.filter((i) => i.status === 'new').length
    const replaced = items.filter((i) => i.status === 'changed' && replace.has(i.key)).length
    return { added, replaced, kept: items.length - added - replaced }
  }, [compare, replace])

  const canSave = !!compare?.items && !existsConflict && !badUids.length && !saving && (counts.added + counts.replaced > 0)

  const save = async () => {
    setSaving(true)
    const res = await backend.applyImport(targetId, payload, [...replace])
    setSaving(false)
    if (res.ok) onDone(targetId)
    else setError(errorText(t, res))
  }

  const update = (fn) => setParts((prev) => fn(prev))

  return (
    <div className="mx-auto flex w-full max-w-5xl flex-col gap-4">
      <div className="flex items-center gap-2">
        <Button variant="ghost" icon={ArrowLeft} onClick={onBack} aria-label={t('back')} />
        <h2 className="text-lg font-semibold text-slate-900 dark:text-white">{t('import.title')}</h2>
      </div>
      <ErrorBanner>{error}</ErrorBanner>

      <Card>
        <div className="flex flex-col gap-3 px-5 py-4">
          <p className="text-sm text-slate-600 dark:text-slate-300">{t('import.intro')}</p>
          <div className="flex flex-wrap items-center gap-3">
            <Button variant={parts ? 'secondary' : 'primary'} icon={FileUp} onClick={choose} data-testid="choose-history">
              {parts ? t('import.another') : t('import.choose')}
            </Button>
            {fileName && <span className="truncate text-sm text-slate-500 dark:text-slate-400" data-testid="history-file">{t('import.file', fileName)}</span>}
          </div>
          {warnings.map((w) => (
            <div key={w} role="status" data-testid={`warning-${w}`} className="flex items-start gap-2 rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
              <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
              <div className="flex-1">
                <p>{t(`import.warnings.${w}`)}</p>
                {w === 'no_dates' && whole && (
                  <Button className="mt-2" onClick={() => { setParts([withUid({ key: todayKey(), text: whole, notes: 1 })]); setWarnings([]) }} data-testid="as-single-day">
                    {t('import.asSingleDay')}
                  </Button>
                )}
              </div>
            </div>
          ))}
        </div>
      </Card>

      {parts && parts.length > 0 && (
        <>
          <Card title={t('import.target')}>
            <div className="flex flex-col gap-3 px-5 py-4 text-sm">
              <div className="flex flex-wrap items-center gap-4">
                <label className="flex items-center gap-2">
                  <input type="radio" name="target" checked={mode === 'new'} onChange={() => setMode('new')} data-testid="target-new" />
                  {t('import.newCase')}
                </label>
                <label className="flex items-center gap-2">
                  <input type="radio" name="target" checked={mode === 'existing'} onChange={() => setMode('existing')} disabled={!cases.length} data-testid="target-existing" />
                  {t('import.existingCase')}
                </label>
              </div>
              {mode === 'new' ? (
                <label className="flex flex-col gap-1">
                  <span className="font-medium text-slate-700 dark:text-slate-200">{t('import.caseId')}</span>
                  <input
                    value={newId}
                    onChange={(e) => setNewId(e.target.value)}
                    maxLength={80}
                    data-testid="case-id"
                    className="max-w-sm rounded-lg border border-slate-200 bg-white px-3 py-1.5 outline-none focus:ring-2 focus:ring-indigo-600 dark:border-slate-700 dark:bg-slate-950"
                  />
                  <span className="text-xs text-slate-500 dark:text-slate-400">{t('import.caseIdHint')}</span>
                </label>
              ) : (
                <select
                  value={existingId}
                  onChange={(e) => setExistingId(e.target.value)}
                  data-testid="case-select"
                  className="max-w-sm rounded-lg border border-slate-200 bg-white px-3 py-1.5 outline-none focus:ring-2 focus:ring-indigo-600 dark:border-slate-700 dark:bg-slate-950"
                >
                  <option value="">{t('import.pickCase')}</option>
                  {cases.map((c) => <option key={c.id} value={c.id}>{c.id}</option>)}
                </select>
              )}
              {existsConflict && <p className="text-amber-800 dark:text-amber-200" data-testid="case-exists">{t('import.caseExists')}</p>}
              {compare?.id_findings?.length > 0 && <p className="text-amber-800 dark:text-amber-200" data-testid="case-id-findings">{t('import.caseIdFindings')}</p>}
              {compare?.error && <p className="text-red-700 dark:text-red-300" data-testid="compare-error">{errorText(t, compare)}</p>}
            </div>
          </Card>

          <Card title={t('import.parts')}>
            <p className="border-b border-slate-100 px-5 py-2 text-xs text-slate-500 dark:border-slate-800 dark:text-slate-400">{t('import.cutHint')}</p>
            <ul className="divide-y divide-slate-100 dark:divide-slate-800" data-testid="part-list">
              {parts.map((p, i) => (
                <PartRow
                  key={p.uid}
                  part={p}
                  index={i}
                  invalid={badUids.includes(p.uid)}
                  status={statusOf(p.key)}
                  replace={replace.has(p.key)}
                  onReplace={(on) => setReplace((prev) => {
                    const next = new Set(prev)
                    if (on) next.add(p.key)
                    else next.delete(p.key)
                    return next
                  })}
                  onDate={(key) => update((prev) => setDate(prev, p.uid, key))}
                  onMerge={() => update((prev) => mergeWithPrevious(prev, p.uid))}
                  onCut={(line) => update((prev) => cutAt(prev, p.uid, line))}
                />
              ))}
            </ul>
            <div className="flex flex-wrap items-center justify-end gap-3 border-t border-slate-100 px-5 py-3 dark:border-slate-800">
              {badUids.length > 0 ? (
                <span className="text-sm text-amber-800 dark:text-amber-200" data-testid="needs-date">{t('import.needsDate')}</span>
              ) : compare?.items ? (
                <span className="text-sm text-slate-600 dark:text-slate-300" data-testid="import-summary">{t('import.summary', counts.added, counts.replaced, counts.kept)}</span>
              ) : null}
              <Button variant="primary" icon={Save} onClick={save} disabled={!canSave} data-testid="import-save">{t('import.save')}</Button>
            </div>
          </Card>
        </>
      )}
    </div>
  )
}
