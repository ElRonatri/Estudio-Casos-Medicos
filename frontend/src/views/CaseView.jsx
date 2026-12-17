import { useCallback, useEffect, useState } from 'react'
import { ArrowLeft, FileText, PencilLine, Save, X } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { errorText } from '../usePolling.js'
import { useFindings } from '../useFindings.js'
import { Button, Card, ErrorBanner } from '../components/ui.jsx'
import Markdown from '../components/Markdown.jsx'
import Highlighted from '../components/Highlighted.jsx'
import ChatPanel from '../components/ChatPanel.jsx'

export default function CaseView({ day, name, onBack, onOpenSettings }) {
  const { t } = useI18n()
  const [caseText, setCaseText] = useState(null)
  const [consultas, setConsultas] = useState([])
  const [loadError, setLoadError] = useState(null)
  const [blockedFindings, setBlockedFindings] = useState(null)
  const [editing, setEditing] = useState(null) // texto del caso en edición
  const [saveError, setSaveError] = useState(null)
  const editFindings = useFindings(editing ?? '', editing !== null)

  const load = useCallback(async () => {
    const res = await backend.readCase(day, name)
    if (res.ok) {
      setCaseText(res.text)
      setConsultas(res.consultas)
      setLoadError(null)
    } else {
      setLoadError(errorText(t, res))
    }
  }, [day, name, t])

  useEffect(() => {
    load()
  }, [load])

  const saveCase = async () => {
    const res = await backend.saveCase(day, name, editing)
    if (res.ok) {
      setEditing(null)
      setSaveError(null)
      await load()
    } else {
      setSaveError(errorText(t, res))
    }
  }

  const caseFindings = blockedFindings?.filter((f) => f.segment === 'case') ?? []

  return (
    <div className="mx-auto flex h-full w-full max-w-7xl flex-col gap-3">
      <div className="flex min-w-0 items-center gap-2">
        <Button variant="ghost" icon={ArrowLeft} onClick={onBack} aria-label={t('back')} />
        <h2 className="truncate text-lg font-semibold text-slate-900 dark:text-white">{name.replace(/\.md$/i, '')}</h2>
      </div>
      <ErrorBanner>{loadError}</ErrorBanner>

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-2">
        <Card
          title={t('case.title')}
          icon={FileText}
          className="flex min-h-0 flex-col"
          actions={
            editing === null ? (
              <Button variant="ghost" icon={PencilLine} onClick={() => setEditing(caseText ?? '')} disabled={caseText === null}>
                {t('case.edit')}
              </Button>
            ) : (
              <>
                <Button variant="ghost" icon={X} onClick={() => setEditing(null)}>{t('cancel')}</Button>
                <Button variant="primary" icon={Save} onClick={saveCase} data-testid="save-case">{t('case.save')}</Button>
              </>
            )
          }
        >
          <div className="min-h-0 flex-1 overflow-y-auto px-5 py-4" data-testid="case-body">
            {editing !== null ? (
              <div className="space-y-3">
                <p className="text-xs text-slate-500 dark:text-slate-400">{t('case.editHint')}</p>
                <textarea value={editing} onChange={(e) => setEditing(e.target.value)} data-testid="case-editor"
                  aria-label={t('case.title')} spellCheck={false}
                  className="h-72 w-full resize-y rounded-lg border border-slate-200 bg-white p-3 font-mono text-xs outline-none focus:ring-2 focus:ring-indigo-600 dark:border-slate-700 dark:bg-slate-950" />
                {editFindings.length > 0 && (
                  <div className="rounded-lg border border-amber-300 bg-amber-50/60 p-3 text-xs dark:border-amber-800 dark:bg-amber-950/30">
                    <p className="mb-2 font-medium text-amber-900 dark:text-amber-200">{t('case.findingsLeft', editFindings.length)}</p>
                    <Highlighted text={editing} findings={editFindings} className="font-mono text-slate-700 dark:text-slate-200" />
                  </div>
                )}
                <ErrorBanner>{saveError}</ErrorBanner>
              </div>
            ) : caseFindings.length > 0 ? (
              <Highlighted text={caseText ?? ''} findings={caseFindings} className="text-sm text-slate-700 dark:text-slate-200" />
            ) : (
              caseText !== null && <Markdown>{caseText}</Markdown>
            )}
          </div>
        </Card>

        <ChatPanel
          consultas={consultas}
          onRecord={(record) => setConsultas((prev) => [...prev, record])}
          start={(question, token) => backend.startConsulta(day, name, question, token)}
          emptyText={t('chat.empty')}
          disabled={editing !== null}
          onEditCase={() => setEditing(caseText ?? '')}
          onBlocked={setBlockedFindings}
          resetKey={caseText}
          onOpenSettings={onOpenSettings}
        />
      </div>
    </div>
  )
}
