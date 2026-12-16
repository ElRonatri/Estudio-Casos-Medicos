import { useEffect, useRef, useState } from 'react'
import { CheckCircle2, Loader2, PlugZap, X } from 'lucide-react'
import { backend } from '../api.js'
import { useI18n } from '../i18n.jsx'
import { loadPref, savePref } from '../storage.js'
import { Button } from './ui.jsx'
import ClaudeError from './ClaudeError.jsx'

export default function SettingsDialog({ open, onClose }) {
  const { t } = useI18n()
  const ref = useRef(null)
  const [authMode, setAuthMode] = useState(() => loadPref('authMode', 'session'))
  const [model, setModel] = useState(() => loadPref('model', ''))
  const [status, setStatus] = useState(null)
  const [checking, setChecking] = useState(false)

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  const check = async () => {
    setChecking(true)
    setStatus(await backend.claudeStatus())
    setChecking(false)
  }

  const changeAuth = (mode) => {
    setAuthMode(mode)
    savePref('authMode', mode)
    setStatus(null)
  }

  const modelValid = model === '' || /^[A-Za-z0-9._[\]-]{1,64}$/.test(model)

  return (
    <dialog ref={ref} onClose={onClose} aria-labelledby="settings-title" data-testid="settings-dialog"
      className="m-auto w-[min(34rem,92vw)] rounded-2xl border border-slate-200 bg-white p-0 text-slate-800 shadow-xl backdrop:bg-slate-950/40 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200">
      <div className="flex items-center justify-between border-b border-slate-100 px-5 py-3 dark:border-slate-800">
        <h2 id="settings-title" className="font-semibold">{t('settings.title')}</h2>
        <Button variant="ghost" icon={X} onClick={onClose} aria-label={t('close')} />
      </div>
      <div className="space-y-5 px-5 py-4 text-sm">
        <fieldset>
          <legend className="mb-2 font-medium">{t('settings.auth')}</legend>
          {['session', 'api_key'].map((mode) => (
            <label key={mode} className="flex cursor-pointer items-start gap-2 py-1">
              <input type="radio" name="authMode" value={mode} checked={authMode === mode}
                onChange={() => changeAuth(mode)} className="mt-1 accent-indigo-600" />
              <span>
                <span className="block">{t(`settings.authMode.${mode}`)}</span>
                <span className="block text-xs text-slate-500 dark:text-slate-400">{t(`settings.authHint.${mode}`)}</span>
              </span>
            </label>
          ))}
        </fieldset>

        <label className="block">
          <span className="mb-1 block font-medium">{t('settings.model')}</span>
          <input value={model} onChange={(e) => setModel(e.target.value.trim())}
            onBlur={() => modelValid && savePref('model', model)} placeholder={t('settings.modelDefault')}
            className="w-full rounded-lg border border-slate-200 bg-white px-3 py-1.5 font-mono text-sm outline-none focus:ring-2 focus:ring-indigo-600 dark:border-slate-700 dark:bg-slate-800" />
          <span className="mt-1 block text-xs text-slate-500 dark:text-slate-400">
            {modelValid ? t('settings.modelHint') : t('settings.modelInvalid')}
          </span>
        </label>

        <div className="space-y-2">
          <Button icon={checking ? Loader2 : PlugZap} onClick={check} disabled={checking} data-testid="check-connection">
            {t('settings.check')}
          </Button>
          {status?.ok && (
            <p className="flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300" data-testid="connection-ok">
              <CheckCircle2 className="h-4 w-4" aria-hidden />
              {t('settings.connected', t(`settings.method.${status.method}`) === `settings.method.${status.method}` ? status.method : t(`settings.method.${status.method}`))}
            </p>
          )}
          {status && !status.ok && <ClaudeError code={status.error} />}
          <p className="text-xs text-slate-500 dark:text-slate-400">{t('settings.privacy')}</p>
        </div>
      </div>
    </dialog>
  )
}
