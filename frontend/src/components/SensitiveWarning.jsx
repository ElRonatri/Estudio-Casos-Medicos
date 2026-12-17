import { useState } from 'react'
import { PencilLine, Send, ShieldAlert, X } from 'lucide-react'
import { useI18n } from '../i18n.jsx'
import { Button } from './ui.jsx'

// Control previo: el backend bloqueó el envío. El usuario edita o confirma ESE texto exacto.
export default function SensitiveWarning({ findings, onEditQuestion, onEditCase, onOpenCase, onConfirm, onCancel }) {
  const { t } = useI18n()
  const [checked, setChecked] = useState(false)
  const inQuestion = onEditQuestion && findings.some((f) => f.segment === 'question')
  const inCase = onEditCase && findings.some((f) => f.segment === 'case')

  return (
    <div role="alertdialog" aria-labelledby="sensitive-title" data-testid="sensitive-warning"
      className="rounded-xl border border-amber-300 bg-amber-50 p-4 text-sm text-amber-950 dark:border-amber-700 dark:bg-amber-950/40 dark:text-amber-100">
      <div className="flex items-start gap-2">
        <ShieldAlert className="mt-0.5 h-5 w-5 shrink-0 text-amber-600 dark:text-amber-400" aria-hidden />
        <div className="min-w-0 flex-1">
          <h3 id="sensitive-title" className="font-semibold">{t('sensitive.title')}</h3>
          <p className="mt-0.5 text-amber-900/80 dark:text-amber-100/80">{t('sensitive.body')}</p>
          <ul className="mt-3 space-y-1.5">
            {findings.map((f, i) => (
              <li key={i} className="rounded-lg bg-white/70 px-2.5 py-1.5 dark:bg-slate-900/50">
                <span className="mr-2 text-xs font-semibold uppercase tracking-wide text-amber-700 dark:text-amber-300">
                  {t(`sensitive.kind.${f.kind}`)} · {t(`sensitive.segment.${f.segment}`)}
                </span>
                {f.case && (
                  <span className="mr-2 text-xs font-medium text-amber-800 dark:text-amber-200">«{f.case.replace(/\.md$/i, '')}»</span>
                )}
                {f.case && onOpenCase && (
                  <button type="button" onClick={() => onOpenCase(f.case)}
                    className="mr-2 text-xs font-medium text-indigo-700 underline hover:text-indigo-900 dark:text-indigo-300">
                    {t('sensitive.openCase')}
                  </button>
                )}
                <span className="break-words font-mono text-xs text-slate-700 dark:text-slate-200">
                  …{f.before}<mark className="finding">{f.match}</mark>{f.after}…
                </span>
              </li>
            ))}
          </ul>
          <div className="mt-3 flex flex-wrap gap-2">
            {inQuestion && <Button icon={PencilLine} onClick={onEditQuestion}>{t('sensitive.editQuestion')}</Button>}
            {inCase && <Button icon={PencilLine} onClick={onEditCase}>{t('sensitive.editCase')}</Button>}
            <Button variant="ghost" icon={X} onClick={onCancel}>{t('cancel')}</Button>
          </div>
          <div className="mt-3 flex flex-wrap items-center gap-3 border-t border-amber-200 pt-3 dark:border-amber-800">
            <label className="flex cursor-pointer items-center gap-2">
              <input type="checkbox" checked={checked} onChange={(e) => setChecked(e.target.checked)}
                data-testid="sensitive-confirm-check" className="h-4 w-4 accent-amber-600" />
              <span>{t('sensitive.confirmCheck')}</span>
            </label>
            <Button variant="primary" icon={Send} disabled={!checked} onClick={onConfirm} data-testid="sensitive-confirm"
              className="bg-amber-600 hover:bg-amber-700 disabled:bg-amber-300 dark:bg-amber-600 dark:hover:bg-amber-500">
              {t('sensitive.sendAnyway')}
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}
