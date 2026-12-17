import { BookOpenCheck, ChevronRight, Languages, Moon, Settings, Sun } from 'lucide-react'
import { UI_LANGUAGES, useI18n } from '../i18n.jsx'

// crumbs: [{ label, onClick? }] — el último es la vista actual.
export default function Header({ theme, onToggleTheme, version, crumbs = [], onOpenSettings }) {
  const { t, lang, setLang } = useI18n()
  return (
    <header className="flex items-center justify-between gap-4 border-b border-slate-200 bg-white/80 px-5 py-3 backdrop-blur dark:border-slate-800 dark:bg-slate-900/80">
      <div className="flex min-w-0 items-center gap-3">
        <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-indigo-600 text-white shadow-sm dark:bg-indigo-500">
          <BookOpenCheck className="h-5 w-5" aria-hidden />
        </div>
        <div className="min-w-0">
          <h1 className="truncate text-base font-semibold leading-tight text-slate-900 dark:text-white">
            Estudio Turnos
            {version && <span className="ml-2 text-xs font-normal text-slate-600 dark:text-slate-400">v{version}</span>}
          </h1>
          {crumbs.length > 0 ? (
            <nav aria-label="breadcrumb" className="flex min-w-0 items-center gap-1 text-xs text-slate-500 dark:text-slate-400">
              {crumbs.map((c, i) => (
                <span key={i} className="flex min-w-0 items-center gap-1">
                  {i > 0 && <ChevronRight className="h-3 w-3 shrink-0" aria-hidden />}
                  {c.onClick ? (
                    <button type="button" onClick={c.onClick} className="truncate hover:text-indigo-600 hover:underline dark:hover:text-indigo-300">
                      {c.label}
                    </button>
                  ) : (
                    <span className="truncate font-medium text-slate-700 dark:text-slate-200" aria-current="page">{c.label}</span>
                  )}
                </span>
              ))}
            </nav>
          ) : (
            <p className="truncate text-xs text-slate-500 dark:text-slate-400">{t('appSubtitle')}</p>
          )}
        </div>
      </div>

      <div className="flex items-center gap-2">
        <button
          type="button"
          onClick={onOpenSettings}
          data-testid="open-settings"
          title={t('settings.open')}
          aria-label={t('settings.open')}
          className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
        >
          <Settings className="h-4 w-4" />
        </button>
        <label className="flex items-center gap-1.5 rounded-lg border border-slate-200 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-800">
          <Languages className="h-4 w-4 text-slate-500" aria-hidden />
          <span className="sr-only">{t('uiLanguage')}</span>
          <select
            value={lang}
            onChange={(e) => setLang(e.target.value)}
            className="cursor-pointer bg-transparent pr-1 text-sm text-slate-700 outline-none dark:text-slate-200"
          >
            {UI_LANGUAGES.map((l) => (
              <option key={l.code} value={l.code} className="text-slate-900">
                {l.label}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={onToggleTheme}
          data-testid="theme-toggle"
          title={t('themeToggle')}
          aria-label={t('themeToggle')}
          className="rounded-lg border border-slate-200 bg-white p-1.5 text-slate-600 hover:bg-slate-50 dark:border-slate-700 dark:bg-slate-800 dark:text-slate-300 dark:hover:bg-slate-700"
        >
          {theme === 'dark' ? <Sun className="h-4 w-4" /> : <Moon className="h-4 w-4" />}
        </button>
      </div>
    </header>
  )
}
