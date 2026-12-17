import { useCallback, useEffect, useState } from 'react'
import { CheckCircle2, FileDown, FileText, Loader2, RefreshCw, Sparkles, Square } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { useStream } from '../useStream.js'
import { errorText } from '../usePolling.js'
import { Button, Card, ErrorBanner } from './ui.jsx'
import Markdown from './Markdown.jsx'
import SensitiveWarning from './SensitiveWarning.jsx'
import ClaudeError from './ClaudeError.jsx'

// Análisis con Claude (de la jornada o de un caso de sala). `source` cambia los métodos del backend:
// { get(), start(token), export(fmt) }; `texts` cambia título, introducción y mensaje de progreso.
export default function AnalysisPanel({ day, caseCount, onChanged, onOpenCase, onOpenSettings, source, texts }) {
  const { t } = useI18n()
  const api = source ?? {
    get: () => backend.getAnalysis(day),
    start: (token) => backend.startAnalisis(day, token),
    export: (fmt) => backend.exportAnalysis(day, fmt),
  }
  const labels = {
    title: t('day.analysisTitle'),
    intro: t('day.analysisIntro'),
    analyzing: (n) => t('day.analyzing', n),
    ...texts,
  }
  const [omitted, setOmitted] = useState([])
  const [analysis, setAnalysis] = useState(null)
  const [blocked, setBlocked] = useState(null)
  const [claudeError, setClaudeError] = useState(null)
  const [confirmReplace, setConfirmReplace] = useState(false)
  const [exportMsg, setExportMsg] = useState(null)
  const [exportError, setExportError] = useState(null)
  const [count, setCount] = useState(0)
  const { pending, follow, cancel } = useStream()

  const load = useCallback(async () => {
    const res = await api.get()
    if (res.ok) setAnalysis(res.text)
  }, [day, source]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    load()
  }, [load])

  const start = async (token = null) => {
    setClaudeError(null)
    setConfirmReplace(false)
    setExportMsg(null)
    const res = await api.start(token)
    setOmitted(res.omitted ?? [])
    if (res.ok) {
      setBlocked(null)
      setCount(res.cases)
      follow(res.stream_id, (done) => {
        if (done.result?.analysis) {
          setAnalysis(done.result.analysis)
          onChanged?.()
        } else if (done.error !== 'cancelled') {
          setClaudeError(done.error)
        }
      })
    } else if (res.error === 'sensitive') {
      setBlocked(res)
    } else {
      setClaudeError(res.error)
    }
  }

  const doExport = async (fmt) => {
    setExportMsg(null)
    setExportError(null)
    const res = await api.export(fmt)
    if (res.ok) setExportMsg(t('day.exported', res.path))
    else if (!res.cancelled) setExportError(errorText(t, res))
  }

  const busy = !!pending
  const actions = (
    <>
      {analysis && !busy && (
        <>
          <Button variant="ghost" icon={FileDown} onClick={() => doExport('md')} data-testid="export-md">{t('day.exportMd')}</Button>
          <Button variant="ghost" icon={FileDown} onClick={() => doExport('docx')} data-testid="export-docx">{t('day.exportDocx')}</Button>
        </>
      )}
      {busy ? (
        <Button icon={Square} onClick={cancel}>{t('day.stop')}</Button>
      ) : analysis ? (
        <Button icon={RefreshCw} onClick={() => setConfirmReplace(true)} disabled={!caseCount} data-testid="reanalyze">{t('day.reanalyze')}</Button>
      ) : (
        <Button variant="primary" icon={Sparkles} onClick={() => start()} disabled={!caseCount} data-testid="analyze">{t('day.analyze')}</Button>
      )}
    </>
  )

  return (
    <Card title={labels.title} icon={Sparkles} actions={actions}>
      <div className="space-y-3 px-5 py-4">
        {confirmReplace && (
          <div className="flex flex-wrap items-center gap-3 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-800/60" data-testid="confirm-replace">
            <span className="flex-1">{t('day.reanalyzeConfirm')}</span>
            <Button variant="ghost" onClick={() => setConfirmReplace(false)}>{t('cancel')}</Button>
            <Button variant="primary" icon={Sparkles} onClick={() => start()}>{t('day.reanalyze')}</Button>
          </div>
        )}
        {blocked && (
          <SensitiveWarning findings={blocked.findings} onOpenCase={onOpenCase}
            onConfirm={() => start(blocked.token)} onCancel={() => setBlocked(null)} />
        )}
        <ClaudeError code={claudeError} onOpenSettings={onOpenSettings} />
        {omitted.length > 0 && <p className="text-xs text-slate-500 dark:text-slate-400" data-testid="analysis-omitted">{t('chat.omitted', omitted.join(', '))}</p>}
        <ErrorBanner>{exportError}</ErrorBanner>
        {exportMsg && (
          <p className="flex items-center gap-1.5 text-sm text-emerald-700 dark:text-emerald-300" data-testid="export-ok">
            <CheckCircle2 className="h-4 w-4" aria-hidden /> <span className="break-all">{exportMsg}</span>
          </p>
        )}

        {busy ? (
          <div data-testid="analysis-streaming">
            <p className="mb-3 flex items-center gap-2 text-sm text-indigo-700 dark:text-indigo-300">
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> {labels.analyzing(count)}
            </p>
            {pending.text && <Markdown>{pending.text}</Markdown>}
          </div>
        ) : analysis ? (
          <div data-testid="analysis">
            <Markdown>{analysis}</Markdown>
          </div>
        ) : (
          !blocked && (
            <p className="flex items-start gap-2 text-sm text-slate-500 dark:text-slate-400">
              <FileText className="mt-0.5 h-4 w-4 shrink-0" aria-hidden /> {labels.intro}
            </p>
          )
        )}
        {(analysis || busy) && <p className="text-xs text-slate-400">{t('day.teaching')}</p>}
      </div>
    </Card>
  )
}
