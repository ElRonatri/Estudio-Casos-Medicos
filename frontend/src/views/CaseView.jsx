import { useCallback, useEffect, useRef, useState } from 'react'
import { ArrowLeft, Bot, FileText, Loader2, PencilLine, Save, Send, Square, User, X } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { errorText } from '../usePolling.js'
import { Button, Card, ErrorBanner } from '../components/ui.jsx'
import Markdown from '../components/Markdown.jsx'
import Highlighted from '../components/Highlighted.jsx'
import SensitiveWarning from '../components/SensitiveWarning.jsx'
import ClaudeError from '../components/ClaudeError.jsx'

const POLL_MS = 120

function useDebouncedFindings(text, enabled = true) {
  const [findings, setFindings] = useState([])
  useEffect(() => {
    if (!enabled || !text.trim()) {
      setFindings([])
      return
    }
    let alive = true
    const id = setTimeout(async () => {
      const res = await backend.checkText(text)
      if (alive && res.ok) setFindings(res.findings)
    }, 300)
    return () => {
      alive = false
      clearTimeout(id)
    }
  }, [text, enabled])
  return findings
}

function time(iso, lang) {
  const d = new Date(iso)
  return Number.isNaN(d.getTime()) ? '' : new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit' }).format(d)
}

function Exchange({ question, answer, at, streaming = false }) {
  const { lang } = useI18n()
  return (
    <div className="space-y-2">
      <div className="flex justify-end gap-2">
        <div className="max-w-[85%] whitespace-pre-wrap break-words rounded-2xl rounded-tr-sm bg-indigo-600 px-3.5 py-2 text-sm text-white dark:bg-indigo-500">
          {question}
        </div>
        <User className="mt-1 h-4 w-4 shrink-0 text-slate-400" aria-hidden />
      </div>
      <div className="flex gap-2">
        <Bot className="mt-1 h-4 w-4 shrink-0 text-indigo-500" aria-hidden />
        <div className="min-w-0 flex-1 rounded-2xl rounded-tl-sm bg-slate-50 px-3.5 py-2.5 dark:bg-slate-800/60">
          {answer ? <Markdown>{answer}</Markdown> : <Loader2 className="h-4 w-4 animate-spin text-slate-400" aria-label="…" />}
          {streaming && answer && <span className="ml-0.5 inline-block h-3.5 w-1.5 animate-pulse bg-indigo-400 align-middle" />}
          {at && <div className="mt-1 text-right text-[11px] text-slate-400">{time(at, lang)}</div>}
        </div>
      </div>
    </div>
  )
}

export default function CaseView({ day, name, onBack, onOpenSettings }) {
  const { t } = useI18n()
  const [caseText, setCaseText] = useState(null)
  const [consultas, setConsultas] = useState([])
  const [loadError, setLoadError] = useState(null)
  const [question, setQuestion] = useState('')
  const [pending, setPending] = useState(null) // { question, text, streamId }
  const [claudeError, setClaudeError] = useState(null)
  const [blocked, setBlocked] = useState(null) // { findings, token, question }
  const [editing, setEditing] = useState(null) // texto del caso en edición
  const [saveError, setSaveError] = useState(null)
  const inputRef = useRef(null)
  const chatEndRef = useRef(null)
  const pollRef = useRef(null)

  const liveFindings = useDebouncedFindings(question, !pending)
  const editFindings = useDebouncedFindings(editing ?? '', editing !== null)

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

  // Al salir de la vista se deja de sondear; la respuesta en curso igual se guarda en el backend.
  const mountedRef = useRef(true)
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
      clearTimeout(pollRef.current)
    }
  }, [])

  useEffect(() => {
    chatEndRef.current?.scrollIntoView?.({ block: 'end' })
  }, [consultas.length, pending?.text])

  // Sondeo encadenado (nunca dos peticiones a la vez): texto nuevo desde `offset` hasta terminar.
  const follow = (streamId, q) => {
    let offset = 0
    let text = ''
    setPending({ question: q, text: '', streamId })
    clearTimeout(pollRef.current)
    const tick = async () => {
      const res = await backend.getStream(streamId, offset)
      if (!mountedRef.current) return
      if (!res.ok) {
        setPending(null)
        setClaudeError(res.error)
        return
      }
      if (res.text) {
        text += res.text
        offset = res.offset
        setPending({ question: q, text, streamId })
      }
      if (!res.done) {
        pollRef.current = setTimeout(tick, POLL_MS)
        return
      }
      setPending(null)
      if (res.result?.record) {
        setConsultas((prev) => [...prev, res.result.record])
        setQuestion((cur) => (cur === q ? '' : cur))
      } else {
        setQuestion((cur) => cur || q)
        if (res.error !== 'cancelled') setClaudeError(res.error)
      }
    }
    pollRef.current = setTimeout(tick, POLL_MS)
  }

  const send = async (token = null) => {
    const q = (token ? blocked?.question : question) ?? ''
    if (!q.trim() || pending) return
    setClaudeError(null)
    const res = await backend.startConsulta(day, name, q, token)
    if (res.ok) {
      setBlocked(null)
      follow(res.stream_id, q)
    } else if (res.error === 'sensitive') {
      setBlocked({ findings: res.findings, token: res.token, question: q })
    } else {
      setBlocked(null)
      setClaudeError(res.error)
    }
  }

  const saveCase = async () => {
    const res = await backend.saveCase(day, name, editing)
    if (res.ok) {
      setEditing(null)
      setSaveError(null)
      setBlocked(null)
      await load()
    } else {
      setSaveError(errorText(t, res))
    }
  }

  const caseFindings = blocked?.findings.filter((f) => f.segment === 'case') ?? []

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
              <Button variant="ghost" icon={PencilLine} onClick={() => setEditing(caseText ?? '')} disabled={caseText === null || !!pending}>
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

        <Card title={t('chat.title')} icon={Bot} className="flex min-h-[28rem] flex-col">
          <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4" data-testid="chat-log" aria-live="polite">
            {consultas.length === 0 && !pending && (
              <p className="text-sm text-slate-500 dark:text-slate-400">{t('chat.empty')}</p>
            )}
            {consultas.map((c, i) => (
              <Exchange key={i} question={c.pregunta} answer={c.respuesta} at={c.hora} />
            ))}
            {pending && <Exchange question={pending.question} answer={pending.text} streaming />}
            <div ref={chatEndRef} />
          </div>

          <div className="space-y-2 border-t border-slate-100 p-3 dark:border-slate-800">
            <ClaudeError code={claudeError} onOpenSettings={onOpenSettings} />
            {blocked && (
              <SensitiveWarning
                findings={blocked.findings}
                onEditQuestion={() => {
                  setBlocked(null)
                  inputRef.current?.focus()
                }}
                onEditCase={() => setEditing(caseText ?? '')}
                onConfirm={() => send(blocked.token)}
                onCancel={() => setBlocked(null)}
              />
            )}
            {liveFindings.length > 0 && !blocked && (
              <div className="rounded-lg border border-amber-300 bg-amber-50 px-3 py-2 text-xs text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100" data-testid="live-findings">
                <p className="mb-1 font-medium">{t('chat.liveFindings')}</p>
                <Highlighted text={question} findings={liveFindings} />
              </div>
            )}
            <div className="flex items-end gap-2">
              <textarea
                ref={inputRef}
                value={question}
                onChange={(e) => {
                  setQuestion(e.target.value)
                  if (blocked) setBlocked(null)
                }}
                onKeyDown={(e) => {
                  if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) {
                    e.preventDefault()
                    send()
                  }
                }}
                rows={3}
                disabled={!!pending}
                placeholder={t('chat.placeholder')}
                aria-label={t('chat.placeholder')}
                data-testid="question"
                className="min-h-[4.5rem] flex-1 resize-y rounded-xl border border-slate-200 bg-white px-3 py-2 text-sm outline-none focus:ring-2 focus:ring-indigo-600 disabled:bg-slate-50 dark:border-slate-700 dark:bg-slate-950 dark:disabled:bg-slate-900"
              />
              {pending ? (
                <Button icon={Square} onClick={() => backend.cancelStream(pending.streamId)} data-testid="stop">{t('chat.stop')}</Button>
              ) : (
                <Button variant="primary" icon={Send} onClick={() => send()} disabled={!question.trim() || editing !== null} data-testid="send">
                  {t('chat.send')}
                </Button>
              )}
            </div>
            <p className="text-[11px] text-slate-400">{t('chat.hint')}</p>
          </div>
        </Card>
      </div>
    </div>
  )
}
