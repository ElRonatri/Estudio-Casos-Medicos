import { AlertTriangle, Settings } from 'lucide-react'
import { useI18n } from '../i18n.jsx'
import { Button } from './ui.jsx'

// Errores de conexión con Claude, con los pasos para resolverlos.
export const CLAUDE_SETUP_ERRORS = new Set(['cli_not_found', 'not_logged_in', 'auth_failed', 'api_key_missing'])

export default function ClaudeError({ code, onOpenSettings }) {
  const { t } = useI18n()
  if (!code) return null
  const key = `claude.errors.${code}`
  const text = t(key) === key ? t('claude.errors.generic') : t(key)
  return (
    <div role="alert" data-testid="claude-error"
      className="rounded-xl border border-red-200 bg-red-50 p-3 text-sm text-red-900 dark:border-red-900 dark:bg-red-950/50 dark:text-red-100">
      <div className="flex items-start gap-2">
        <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden />
        <div className="min-w-0 flex-1 whitespace-pre-line">{text}</div>
      </div>
      {CLAUDE_SETUP_ERRORS.has(code) && onOpenSettings && (
        <div className="mt-2 flex justify-end">
          <Button icon={Settings} onClick={onOpenSettings}>{t('settings.title')}</Button>
        </div>
      )}
    </div>
  )
}
