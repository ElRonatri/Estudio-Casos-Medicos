import { useEffect, useState } from 'react'
import { ArrowLeft, FileText } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { errorText } from '../usePolling.js'
import { Button, Card, ErrorBanner } from '../components/ui.jsx'

// Fase 1: texto del caso. La fase 2 agrega el Markdown renderizado y el chat con Claude.
export default function CaseView({ day, name, onBack }) {
  const { t } = useI18n()
  const [state, setState] = useState(null)
  const [error, setError] = useState(null)

  useEffect(() => {
    let alive = true
    backend.readCase(day, name).then((res) => {
      if (!alive) return
      if (res.ok) setState(res)
      else setError(errorText(t, res))
    })
    return () => {
      alive = false
    }
  }, [day, name, t])

  return (
    <div className="mx-auto flex w-full max-w-4xl flex-col gap-4">
      <div className="flex min-w-0 items-center gap-2">
        <Button variant="ghost" icon={ArrowLeft} onClick={onBack} aria-label={t('back')} />
        <h2 className="truncate text-lg font-semibold text-slate-900 dark:text-white">{name.replace(/\.md$/i, '')}</h2>
      </div>
      <ErrorBanner>{error}</ErrorBanner>
      {state && (
        <Card title={name} icon={FileText}>
          <pre className="whitespace-pre-wrap px-5 py-4 font-sans text-sm text-slate-700 dark:text-slate-200">{state.text}</pre>
        </Card>
      )}
      <p className="text-sm text-slate-500 dark:text-slate-400">{t('case.chatSoon')}</p>
    </div>
  )
}
