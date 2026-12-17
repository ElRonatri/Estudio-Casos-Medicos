import { useEffect, useRef, useState } from 'react'
import { Bot, Info, Loader2, Send, Square, User } from 'lucide-react'
import { useI18n } from '../i18n.jsx'
import { useStream } from '../useStream.js'
import { useFindings } from '../useFindings.js'
import { Button, Card } from './ui.jsx'
import Markdown from './Markdown.jsx'
import Highlighted from './Highlighted.jsx'
import SensitiveWarning from './SensitiveWarning.jsx'
import ClaudeError from './ClaudeError.jsx'

function time(iso, lang) {
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return ''
  return new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit' }).format(d)
}

function Exchange({ question, answer, at, showDate = false, streaming = false }) {
  const { lang } = useI18n()
  const when = at && (showDate ? new Intl.DateTimeFormat(lang, { day: 'numeric', month: 'short' }).format(new Date(at)) + ' ' : '') + time(at, lang)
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
          {when && <div className="mt-1 text-right text-[11px] text-slate-400">{when}</div>}
        </div>
      </div>
    </div>
  )
}

// Chat con Claude sobre un caso. `start(question, token)` llama al backend; el resto es común a
// los casos de turno y de sala: control previo, streaming, cancelar y errores de conexión.
export default function ChatPanel({ consultas, onRecord, start, emptyText, disabled = false, showDates = false,
  onEditCase, onOpenCase, onOpenSettings, onBlocked, resetKey, className = '' }) {
  const { t } = useI18n()
  const [question, setQuestion] = useState('')
  const stream = useStream()
  const [pendingQuestion, setPendingQuestion] = useState(null)
  const pending = stream.pending && pendingQuestion !== null ? { ...stream.pending, question: pendingQuestion } : null
  const [claudeError, setClaudeError] = useState(null)
  const [blocked, setBlocked] = useState(null) // { findings, token, question }
  const [omitted, setOmitted] = useState([])
  const inputRef = useRef(null)
  const chatEndRef = useRef(null)
  const liveFindings = useFindings(question, !pending)

  // Al cambiar el texto del caso (se editó y guardó), el bloqueo anterior ya no aplica.
  useEffect(() => {
    setBlocked(null)
  }, [resetKey])

  useEffect(() => {
    onBlocked?.(blocked?.findings ?? null)
  }, [blocked]) // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    chatEndRef.current?.scrollIntoView?.({ block: 'end' })
  }, [consultas.length, stream.pending?.text])

  const follow = (streamId, q) => {
    setPendingQuestion(q)
    stream.follow(streamId, (res) => {
      setPendingQuestion(null)
      if (res.result?.record) {
        onRecord(res.result.record)
        setQuestion((cur) => (cur === q ? '' : cur))
      } else {
        setQuestion((cur) => cur || q)
        if (res.error !== 'cancelled') setClaudeError(res.error)
      }
    })
  }

  const send = async (token = null) => {
    const q = (token ? blocked?.question : question) ?? ''
    if (!q.trim() || pending) return
    setClaudeError(null)
    const res = await start(q, token)
    setOmitted(res.omitted ?? [])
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

  return (
    <Card title={t('chat.title')} icon={Bot} className={`flex min-h-[28rem] flex-col ${className}`}>
      <div className="min-h-0 flex-1 space-y-5 overflow-y-auto px-4 py-4" data-testid="chat-log" aria-live="polite">
        {consultas.length === 0 && !pending && <p className="text-sm text-slate-500 dark:text-slate-400">{emptyText}</p>}
        {consultas.map((c, i) => (
          <Exchange key={i} question={c.pregunta} answer={c.respuesta} at={c.hora} showDate={showDates} />
        ))}
        {pending && <Exchange question={pending.question} answer={pending.text} streaming />}
        <div ref={chatEndRef} />
      </div>

      <div className="space-y-2 border-t border-slate-100 p-3 dark:border-slate-800">
        <ClaudeError code={claudeError} onOpenSettings={onOpenSettings} />
        {omitted.length > 0 && (
          <p className="flex items-start gap-1.5 text-xs text-slate-500 dark:text-slate-400" data-testid="omitted-days">
            <Info className="mt-0.5 h-3.5 w-3.5 shrink-0" aria-hidden />
            {t('chat.omitted', omitted.join(', '))}
          </p>
        )}
        {blocked && (
          <SensitiveWarning
            findings={blocked.findings}
            onEditQuestion={() => {
              setBlocked(null)
              inputRef.current?.focus()
            }}
            onEditCase={onEditCase && (() => onEditCase(blocked.findings))}
            onOpenCase={onOpenCase}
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
            <Button icon={Square} onClick={stream.cancel} data-testid="stop">{t('chat.stop')}</Button>
          ) : (
            <Button variant="primary" icon={Send} onClick={() => send()} disabled={!question.trim() || disabled} data-testid="send">
              {t('chat.send')}
            </Button>
          )}
        </div>
        <p className="text-[11px] text-slate-400">{t('chat.hint')}</p>
      </div>
    </Card>
  )
}
