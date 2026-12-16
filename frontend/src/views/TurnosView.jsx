import { useCallback, useEffect, useState } from 'react'
import { CalendarDays, CheckCircle2, ChevronRight, CircleDashed, FolderOpen, FolderPlus, FolderSearch, MessagesSquare, RefreshCw, RotateCcw } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { formatDay, todayKey } from '../format-date.js'
import { errorText, usePolling } from '../usePolling.js'
import { Badge, Button, Card, ErrorBanner } from '../components/ui.jsx'

export default function TurnosView({ onOpenDay }) {
  const { t, lang } = useI18n()
  const [state, setState] = useState(null) // { root, root_exists, days }
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    const res = await backend.listDays()
    if (res.ok) {
      setState(res)
      setError(null)
    } else {
      setError(errorText(t, res))
    }
  }, [t])

  useEffect(() => {
    load()
  }, [load])
  usePolling(load, 15000)

  const act = async (fn) => {
    const res = await fn()
    if (!res.ok && !res.cancelled) setError(errorText(t, res))
    await load()
  }

  const today = todayKey()

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <Card
        title={t('root.label')}
        icon={FolderOpen}
        actions={
          <>
            <Button icon={FolderSearch} onClick={() => act(backend.chooseRoot)} data-testid="choose-root">
              {t('root.change')}
            </Button>
            <Button variant="ghost" icon={RotateCcw} onClick={() => act(backend.resetRoot)} title={t('root.reset')} aria-label={t('root.reset')} />
          </>
        }
      >
        <div className="flex items-center justify-between gap-3 px-4 py-3">
          <code data-testid="root-path" className="min-w-0 truncate font-mono text-sm text-slate-600 dark:text-slate-300">
            {state?.root ?? '…'}
          </code>
          {state?.root_exists && (
            <Button variant="ghost" icon={FolderOpen} onClick={() => act(() => backend.openFolder())}>
              {t('root.open')}
            </Button>
          )}
        </div>
      </Card>

      <ErrorBanner>{error}</ErrorBanner>

      {state && !state.root_exists && (
        <Card>
          <div className="flex flex-col items-start gap-3 px-5 py-5" data-testid="root-missing">
            <h2 className="text-base font-semibold text-slate-800 dark:text-slate-100">{t('root.missingTitle')}</h2>
            <p className="text-sm text-slate-600 dark:text-slate-300">{t('root.missingBody', state.root)}</p>
            <Button variant="primary" icon={FolderPlus} onClick={() => act(backend.createRoot)}>
              {t('root.create')}
            </Button>
          </div>
        </Card>
      )}

      {state?.root_exists && (
        <Card
          title={t('turnos.title')}
          icon={CalendarDays}
          actions={<Button variant="ghost" icon={RefreshCw} onClick={load}>{t('refresh')}</Button>}
        >
          {state.days.length === 0 ? (
            <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400" data-testid="no-days">{t('turnos.empty')}</p>
          ) : (
            <ul className="divide-y divide-slate-100 dark:divide-slate-800" data-testid="day-list">
              {state.days.map((d) => (
                <li key={d.day}>
                  <button
                    type="button"
                    onClick={() => onOpenDay(d.day)}
                    data-testid={`day-${d.day}`}
                    className="group flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-slate-50 focus:outline-none focus-visible:bg-indigo-50 dark:hover:bg-slate-800/60 dark:focus-visible:bg-slate-800"
                  >
                    <div className="flex h-11 w-11 shrink-0 flex-col items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300">
                      <span className="text-base font-semibold leading-none">{Number(d.day.slice(8))}</span>
                      <span className="text-[10px] uppercase leading-tight">
                        {new Intl.DateTimeFormat(lang, { month: 'short' }).format(new Date(d.day + 'T12:00:00')).replace('.', '')}
                      </span>
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span className="truncate font-medium text-slate-800 dark:text-slate-100">{formatDay(d.day, lang)}</span>
                        {d.day === today && <Badge tone="indigo">{t('turnos.today')}</Badge>}
                      </div>
                      <div className="mt-0.5 flex items-center gap-3 text-xs text-slate-500 dark:text-slate-400">
                        <span>{t('turnos.cases', d.cases)}</span>
                        <span className="flex items-center gap-1">
                          <MessagesSquare className="h-3.5 w-3.5" aria-hidden />
                          {t('turnos.consultas', d.consultas)}
                        </span>
                      </div>
                    </div>
                    {d.has_analysis ? (
                      <Badge tone="green" icon={CheckCircle2}>{t('turnos.analysisDone')}</Badge>
                    ) : (
                      <Badge tone="slate" icon={CircleDashed}>{t('turnos.analysisPending')}</Badge>
                    )}
                    <ChevronRight className="h-4 w-4 text-slate-400 group-hover:text-indigo-500" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </Card>
      )}
    </div>
  )
}
