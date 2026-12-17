import { useCallback, useEffect, useMemo, useState } from 'react'
import { ArrowLeft, BedDouble, CalendarCheck, FileUp, FolderOpen, ListOrdered, PencilLine, RotateCcw, Save, Sparkles, X } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { formatDay } from '../format-date.js'
import { errorText } from '../usePolling.js'
import { Badge, Button, Card, ErrorBanner, cx } from '../components/ui.jsx'
import Markdown from '../components/Markdown.jsx'
import Highlighted from '../components/Highlighted.jsx'
import ChatPanel from '../components/ChatPanel.jsx'
import AnalysisPanel from '../components/AnalysisPanel.jsx'
import { useFindings } from '../useFindings.js'
import { HEADER_KEY, dayNumber } from '../sala-parts.js'

const ANALYSIS = '__analisis'

export default function SalaCaseView({ id, onBack, onImport, onOpenSettings }) {
  const { t, lang } = useI18n()
  const [data, setData] = useState(null) // { case, parts, consultas }
  const [selected, setSelected] = useState(null)
  const [error, setError] = useState(null)
  const [editing, setEditing] = useState(null)
  const [discharging, setDischarging] = useState(null) // fecha propuesta de alta
  const [blockedFindings, setBlockedFindings] = useState(null)
  const analysisSource = useMemo(() => ({
    get: () => backend.getSalaAnalysis(id),
    start: (token) => backend.startSalaAnalisis(id, token),
    export: (fmt) => backend.exportSalaAnalysis(id, fmt),
  }), [id])

  const editFindings = useFindings(editing ?? '', editing !== null)

  const load = useCallback(async () => {
    const res = await backend.readSalaCase(id)
    if (res.ok) {
      setData(res)
      setError(null)
      setSelected((cur) => (cur && (cur === ANALYSIS || res.parts.some((p) => p.key === cur)) ? cur : res.parts.at(-1)?.key ?? null))
    } else {
      setError(errorText(t, res))
    }
  }, [id, t])

  useEffect(() => {
    load()
  }, [load])

  const act = async (promise) => {
    const res = await promise
    if (!res.ok && !res.cancelled) setError(errorText(t, res))
    else await load()
    return res
  }

  const c = data?.case
  const part = data?.parts.find((p) => p.key === selected)
  const first = c?.primero

  const save = async () => {
    const res = await act(backend.saveSalaPart(id, selected, editing))
    if (res.ok) setEditing(null)
  }

  // Abre un día para editarlo (desde un hallazgo del control previo).
  const editDay = (key) => {
    const target = data?.parts.find((p) => p.key === key)
    if (!target) return
    setSelected(key)
    setEditing(target.text)
  }
  const dayFindings = blockedFindings?.filter((f) => f.segment === 'case' && f.case === selected) ?? []

  const discharge = async () => {
    const res = await act(backend.setSalaState(id, 'alta', discharging))
    if (res.ok) setDischarging(null)
  }

  return (
    <div className="mx-auto flex h-full w-full max-w-7xl flex-col gap-3">
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="ghost" icon={ArrowLeft} onClick={onBack} aria-label={t('back')} />
        <h2 className="truncate text-lg font-semibold text-slate-900 dark:text-white" data-testid="sala-case-title">{id}</h2>
        {c && (
          <>
            {c.estado === 'alta' ? (
              <Badge tone="slate" icon={CalendarCheck}>{c.alta ? t('sala.dischargedOn', formatDay(c.alta, lang, 'short')) : t('sala.discharged')}</Badge>
            ) : (
              <Badge tone="indigo" icon={BedDouble}>{t('sala.open')}</Badge>
            )}
            <span className="text-sm text-slate-500 dark:text-slate-400" data-testid="sala-stay">{t('sala.stay', c.estadia)}</span>
          </>
        )}
        <div className="ml-auto flex flex-wrap items-center gap-2">
          <Button icon={FileUp} onClick={() => onImport(id)} data-testid="import-update">{t('salaCase.importUpdate')}</Button>
          {c?.estado === 'alta' ? (
            <Button icon={RotateCcw} onClick={() => act(backend.setSalaState(id, 'en_curso'))} data-testid="reopen">{t('salaCase.reopen')}</Button>
          ) : discharging === null ? (
            <Button icon={CalendarCheck} onClick={() => setDischarging(c?.ultimo ?? '')} disabled={!c} data-testid="discharge">{t('salaCase.discharge')}</Button>
          ) : (
            <span className="flex items-center gap-2">
              <label className="flex items-center gap-1.5 text-sm">
                <span className="text-slate-600 dark:text-slate-300">{t('salaCase.dischargeDate')}</span>
                <input type="date" value={discharging} onChange={(e) => setDischarging(e.target.value)} data-testid="discharge-date"
                  className="rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-950" />
              </label>
              <Button variant="ghost" icon={X} onClick={() => setDischarging(null)} aria-label={t('cancel')} />
              <Button variant="primary" onClick={discharge} disabled={!discharging} data-testid="confirm-discharge">{t('salaCase.confirmDischarge')}</Button>
            </span>
          )}
          <Button variant="ghost" icon={FolderOpen} onClick={() => act(backend.openSalaFolder(id))}>{t('salaCase.openFolder')}</Button>
        </div>
      </div>
      <ErrorBanner>{error}</ErrorBanner>

      {data && data.parts.length === 0 && (
        <Card><p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">{t('salaCase.empty')}</p></Card>
      )}

      {data && data.parts.length > 0 && (
        <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[14rem_minmax(0,1fr)] xl:grid-cols-[14rem_minmax(0,1fr)_minmax(0,1fr)]">
          <Card title={t('salaCase.timeline')} icon={ListOrdered} className="min-h-0 self-start">
            <ol className="max-h-[70vh] overflow-y-auto py-1" data-testid="timeline">
              {data.parts.map((p) => {
                const n = dayNumber(first, p.key)
                return (
                  <li key={p.key}>
                    <button
                      type="button"
                      onClick={() => {
                        setSelected(p.key)
                        setEditing(null)
                      }}
                      aria-current={p.key === selected ? 'true' : undefined}
                      data-testid={`timeline-${p.key}`}
                      className={cx('flex w-full items-baseline gap-2 px-4 py-2 text-left text-sm hover:bg-slate-50 dark:hover:bg-slate-800/60',
                        p.key === selected && 'bg-indigo-50 font-medium text-indigo-800 dark:bg-indigo-500/10 dark:text-indigo-200')}
                    >
                      {p.key === HEADER_KEY ? (
                        <span>{t('salaCase.header')}</span>
                      ) : (
                        <>
                          <span className="w-14 shrink-0 text-xs text-slate-500 dark:text-slate-400">{t('salaCase.dayN', n)}</span>
                          <span className="truncate">{formatDay(p.key, lang, 'short')}</span>
                        </>
                      )}
                    </button>
                  </li>
                )
              })}
              <li className="mt-1 border-t border-slate-100 pt-1 dark:border-slate-800">
                <button
                  type="button"
                  onClick={() => {
                    setSelected(ANALYSIS)
                    setEditing(null)
                  }}
                  aria-current={selected === ANALYSIS ? 'true' : undefined}
                  data-testid="timeline-analysis"
                  className={cx('flex w-full items-center gap-2 px-4 py-2 text-left text-sm hover:bg-slate-50 dark:hover:bg-slate-800/60',
                    selected === ANALYSIS && 'bg-indigo-50 font-medium text-indigo-800 dark:bg-indigo-500/10 dark:text-indigo-200')}
                >
                  <Sparkles className="h-4 w-4 text-indigo-500" aria-hidden />
                  {t('salaCase.analysis')}
                  {c?.has_analysis && <span className="ml-auto h-2 w-2 rounded-full bg-emerald-500" aria-hidden />}
                </button>
              </li>
            </ol>
          </Card>

          {selected === ANALYSIS ? (
            <AnalysisPanel
              caseCount={c?.dias ?? 0}
              source={analysisSource}
              texts={{ title: t('salaCase.analysisTitle'), intro: t('salaCase.analysisIntro'), analyzing: () => t('salaCase.analyzing') }}
              onChanged={load}
              onOpenCase={editDay}
              onOpenSettings={onOpenSettings}
            />
          ) : (

          <Card
            title={part ? (part.key === HEADER_KEY ? t('salaCase.header') : `${t('salaCase.dayN', dayNumber(first, part.key))} · ${formatDay(part.key, lang)}`) : ''}
            className="flex min-h-0 flex-col"
            actions={
              part && (editing === null ? (
                <Button variant="ghost" icon={PencilLine} onClick={() => setEditing(part.text)} data-testid="edit-part">{t('case.edit')}</Button>
              ) : (
                <>
                  <Button variant="ghost" icon={X} onClick={() => setEditing(null)}>{t('cancel')}</Button>
                  <Button variant="primary" icon={Save} onClick={save} data-testid="save-part">{t('salaCase.save')}</Button>
                </>
              ))
            }
          >
            <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4" data-testid="part-body">
              {editing !== null ? (
                <div className="space-y-3">
                  <p className="text-xs text-slate-500 dark:text-slate-400">{t('salaCase.editHint')}</p>
                  <textarea value={editing} onChange={(e) => setEditing(e.target.value)} data-testid="part-editor" spellCheck={false}
                    aria-label={t('salaCase.timeline')}
                    className="h-96 w-full resize-y rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs outline-none focus:ring-2 focus:ring-indigo-600 dark:border-slate-700 dark:bg-slate-950" />
                  {editFindings.length > 0 && (
                    <div className="rounded-lg border border-amber-300 bg-amber-50/60 p-3 text-xs dark:border-amber-800 dark:bg-amber-950/30">
                      <p className="mb-2 font-medium text-amber-900 dark:text-amber-200">{t('case.findingsLeft', editFindings.length)}</p>
                      <Highlighted text={editing} findings={editFindings} className="font-mono text-slate-700 dark:text-slate-200" />
                    </div>
                  )}
                </div>
              ) : dayFindings.length > 0 ? (
                <Highlighted text={part.text} findings={dayFindings} className="text-sm text-slate-700 dark:text-slate-200" />
              ) : (
                part && <Markdown>{part.text}</Markdown>
              )}
            </div>
          </Card>
          )}

          <ChatPanel
            className="lg:col-span-2 xl:col-span-1"
            consultas={data.consultas}
            onRecord={(record) => setData((prev) => ({ ...prev, consultas: [...prev.consultas, record] }))}
            start={(question, token) => backend.startSalaConsulta(id, question, token)}
            emptyText={t('chat.emptySala')}
            showDates
            disabled={editing !== null}
            onEditCase={(findings) => editDay(findings.find((f) => f.segment === 'case')?.case)}
            onOpenCase={editDay}
            onBlocked={setBlockedFindings}
            resetKey={data.parts}
            onOpenSettings={onOpenSettings}
          />
        </div>
      )}
    </div>
  )
}
