import { useCallback, useEffect, useState } from 'react'
import { BedDouble, CheckCircle2, ChevronRight, CircleDashed, FileUp, MessagesSquare, RefreshCw } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { formatDay } from '../format-date.js'
import { errorText, usePolling } from '../usePolling.js'
import { Badge, Button, Card, ErrorBanner } from '../components/ui.jsx'

function CaseRow({ c, onOpen }) {
  const { t, lang } = useI18n()
  const range = c.primero ? [c.primero, c.alta ?? c.ultimo].map((d) => formatDay(d, lang, 'short')).join(' – ') : ''
  return (
    <li>
      <button
        type="button"
        onClick={() => onOpen(c.id)}
        data-testid={`sala-${c.id}`}
        className="group flex w-full items-center gap-4 px-4 py-3 text-left hover:bg-slate-50 focus:outline-none focus-visible:bg-indigo-50 dark:hover:bg-slate-800/60 dark:focus-visible:bg-slate-800"
      >
        <div className="flex h-11 w-11 shrink-0 flex-col items-center justify-center rounded-xl bg-indigo-50 text-indigo-700 dark:bg-indigo-500/10 dark:text-indigo-300">
          <span className="text-base font-semibold leading-none">{c.estadia}</span>
          <BedDouble className="h-3.5 w-3.5" aria-hidden />
        </div>
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="truncate font-medium text-slate-800 dark:text-slate-100">{c.id}</span>
            {c.estado === 'alta' && <Badge tone="slate">{c.alta ? t('sala.dischargedOn', formatDay(c.alta, lang, 'short')) : t('sala.discharged')}</Badge>}
          </div>
          <div className="mt-0.5 flex flex-wrap items-center gap-x-3 text-xs text-slate-500 dark:text-slate-400">
            <span>{t('sala.stay', c.estadia)}</span>
            <span>{t('sala.days', c.dias)}</span>
            {range && <span>{range}</span>}
            <span className="flex items-center gap-1">
              <MessagesSquare className="h-3.5 w-3.5" aria-hidden />
              {t('turnos.consultas', c.consultas)}
            </span>
          </div>
        </div>
        {c.has_analysis ? (
          <Badge tone="green" icon={CheckCircle2}>{t('turnos.analysisDone')}</Badge>
        ) : (
          <Badge tone="slate" icon={CircleDashed}>{t('turnos.analysisPending')}</Badge>
        )}
        <ChevronRight className="h-4 w-4 text-slate-400 group-hover:text-indigo-500" aria-hidden />
      </button>
    </li>
  )
}

export default function SalaView({ onOpenCase, onImport }) {
  const { t } = useI18n()
  const [cases, setCases] = useState(null)
  const [error, setError] = useState(null)

  const load = useCallback(async () => {
    const res = await backend.listSala()
    if (res.ok) {
      setCases(res.cases)
      setError(null)
    } else {
      setError(errorText(t, res))
    }
  }, [t])

  useEffect(() => {
    load()
  }, [load])
  usePolling(load, 15000)

  const groups = [
    ['open', cases?.filter((c) => c.estado !== 'alta') ?? []],
    ['discharged', cases?.filter((c) => c.estado === 'alta') ?? []],
  ]

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <ErrorBanner>{error}</ErrorBanner>
      <Card
        title={t('sala.title')}
        icon={BedDouble}
        actions={
          <>
            <Button variant="ghost" icon={RefreshCw} onClick={load}>{t('refresh')}</Button>
            <Button variant="primary" icon={FileUp} onClick={() => onImport(null)} data-testid="sala-import">{t('sala.import')}</Button>
          </>
        }
      >
        {cases && cases.length === 0 && (
          <p className="px-5 py-6 text-sm text-slate-500 dark:text-slate-400" data-testid="sala-empty">{t('sala.empty')}</p>
        )}
        {groups.map(([key, list]) =>
          list.length > 0 ? (
            <div key={key}>
              <h3 className="border-b border-slate-100 bg-slate-50/60 px-4 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-500 dark:border-slate-800 dark:bg-slate-800/40 dark:text-slate-400">
                {t(`sala.${key}`)} · {list.length}
              </h3>
              <ul className="divide-y divide-slate-100 dark:divide-slate-800" data-testid={`sala-list-${key}`}>
                {list.map((c) => <CaseRow key={c.id} c={c} onOpen={onOpenCase} />)}
              </ul>
            </div>
          ) : null,
        )}
      </Card>
    </div>
  )
}
