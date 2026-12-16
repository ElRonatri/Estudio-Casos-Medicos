import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, ChevronRight, FileText, FolderOpen, MessagesSquare, RefreshCw } from 'lucide-react'
import AnalysisPanel from '../components/AnalysisPanel.jsx'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { formatDay, formatTime } from '../format-date.js'
import { errorText, usePolling } from '../usePolling.js'
import { Badge, Button, Card, ErrorBanner } from '../components/ui.jsx'

export default function DayView({ day, onBack, onOpenCase, onOpenSettings }) {
  const { t, lang } = useI18n()
  const [state, setState] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    const res = await backend.listCases(day)
    if (res.ok) {
      setState(res)
      setError(null)
    } else {
      setError(errorText(t, res))
    }
  }, [day, t])

  useEffect(() => {
    load()
  }, [load])
  usePolling(load, 15000)

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <div className="flex items-center justify-between gap-3">
        <div className="flex min-w-0 items-center gap-2">
          <Button variant="ghost" icon={ArrowLeft} onClick={onBack} aria-label={t('back')} />
          <h2 className="truncate text-lg font-semibold text-slate-900 dark:text-white">{formatDay(day, lang)}</h2>
        </div>
        <Button variant="ghost" icon={FolderOpen} onClick={() => backend.openFolder(day)}>
          {t('root.open')}
        </Button>
      </div>

      <ErrorBanner>{error}</ErrorBanner>

      <Card
        title={t('day.casesTitle')}
        icon={FileText}
        actions={<Button variant="ghost" icon={RefreshCw} onClick={load}>{t('refresh')}</Button>}
      >
        {state && state.cases.length === 0 && (
          <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400">{t('day.noCases')}</p>
        )}
        {state && state.cases.length > 0 && (
          <ul className="divide-y divide-slate-100 dark:divide-slate-800" data-testid="case-list">
            {state.cases.map((c) => (
              <li key={c.name}>
                <button
                  type="button"
                  onClick={() => onOpenCase(c.name)}
                  className="group flex w-full items-center gap-3 px-4 py-3 text-left hover:bg-slate-50 focus:outline-none focus-visible:bg-indigo-50 dark:hover:bg-slate-800/60 dark:focus-visible:bg-slate-800"
                >
                  <FileText className="h-4 w-4 shrink-0 text-slate-400" aria-hidden />
                  <span className="min-w-0 flex-1 truncate text-sm font-medium text-slate-800 dark:text-slate-100">
                    {c.name.replace(/\.md$/i, '')}
                  </span>
                  <span className="text-xs text-slate-500 dark:text-slate-400">{formatTime(c.modified, lang)}</span>
                  {c.consultas > 0 && <Badge tone="indigo" icon={MessagesSquare}>{c.consultas}</Badge>}
                  <ChevronRight className="h-4 w-4 text-slate-400 group-hover:text-indigo-500" aria-hidden />
                </button>
              </li>
            ))}
          </ul>
        )}
      </Card>

      <AnalysisPanel day={day} caseCount={state?.cases.length ?? 0} onChanged={load} onOpenCase={onOpenCase} onOpenSettings={onOpenSettings} />
    </div>
  )
}
