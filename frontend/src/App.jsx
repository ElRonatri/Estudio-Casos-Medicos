import { useEffect, useState } from 'react'
import { BedDouble, CalendarDays } from 'lucide-react'
import { backend } from './api.js'
import { useI18n } from './i18n.jsx'
import { loadPref, savePref } from './storage.js'
import { formatDay } from './format-date.js'
import Header from './components/Header.jsx'
import TurnosView from './views/TurnosView.jsx'
import DayView from './views/DayView.jsx'
import CaseView from './views/CaseView.jsx'
import SalaView from './views/SalaView.jsx'
import SalaImportView from './views/SalaImportView.jsx'
import SalaCaseView from './views/SalaCaseView.jsx'
import { cx } from './components/ui.jsx'
import SettingsDialog from './components/SettingsDialog.jsx'

function initialTheme() {
  const saved = loadPref('theme')
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

function Tabs({ current, onChange }) {
  const { t } = useI18n()
  const tabs = [['turnos', CalendarDays, t('nav.turnos')], ['sala', BedDouble, t('nav.sala')]]
  return (
    <div role="tablist" className="mx-auto mb-4 flex w-full max-w-4xl gap-1 rounded-xl bg-slate-100 p-1 dark:bg-slate-800/60">
      {tabs.map(([key, Icon, label]) => (
        <button
          key={key}
          type="button"
          role="tab"
          aria-selected={current === key}
          onClick={() => onChange(key)}
          data-testid={`tab-${key}`}
          className={cx('flex flex-1 items-center justify-center gap-2 rounded-lg px-3 py-1.5 text-sm font-medium transition-colors',
            current === key ? 'bg-white text-indigo-700 shadow-sm dark:bg-slate-900 dark:text-indigo-300' : 'text-slate-600 hover:text-slate-900 dark:text-slate-300 dark:hover:text-white')}
        >
          <Icon className="h-4 w-4" aria-hidden />
          {label}
        </button>
      ))}
    </div>
  )
}

// Navegación: { view: 'turnos' } | { view: 'day', day } | { view: 'case', day, name }
//           | { view: 'sala' } | { view: 'salaCase', id } | { view: 'salaImport', id? }
export default function App() {
  const { t, lang } = useI18n()
  const [theme, setTheme] = useState(initialTheme)
  const [route, setRoute] = useState({ view: 'turnos' })
  const [version, setVersion] = useState(null)
  const [settingsOpen, setSettingsOpen] = useState(false)

  useEffect(() => {
    document.documentElement.classList.toggle('dark', theme === 'dark')
    savePref('theme', theme)
  }, [theme])

  useEffect(() => {
    backend.info().then((res) => res.ok && setVersion(res.version))
  }, [])

  const goTurnos = () => setRoute({ view: 'turnos' })
  const goDay = (day) => setRoute({ view: 'day', day })

  const goSala = () => setRoute({ view: 'sala' })
  const goSalaCase = (id) => setRoute({ view: 'salaCase', id })
  const goImport = (id = null) => setRoute({ view: 'salaImport', id })
  const inSala = route.view.startsWith('sala')

  const crumbs = inSala
    ? [{ label: t('nav.sala'), onClick: route.view === 'sala' ? null : goSala }]
    : [{ label: t('nav.turnos'), onClick: route.view === 'turnos' ? null : goTurnos }]
  if (route.day) crumbs.push({ label: formatDay(route.day, lang, 'short'), onClick: route.view === 'case' ? () => goDay(route.day) : null })
  if (route.view === 'case') crumbs.push({ label: route.name.replace(/\.md$/i, '') })
  if (route.view === 'salaCase') crumbs.push({ label: route.id })
  if (route.view === 'salaImport') {
    if (route.id) crumbs.push({ label: route.id, onClick: () => goSalaCase(route.id) })
    crumbs.push({ label: t('import.title') })
  }

  return (
    <div className="flex h-full flex-col">
      <Header theme={theme} onToggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')} version={version} crumbs={crumbs.length > 1 ? crumbs : []} onOpenSettings={() => setSettingsOpen(true)} />
      <main className="min-h-0 flex-1 overflow-y-auto px-5 py-5">
        {(route.view === 'turnos' || route.view === 'sala') && (
          <Tabs current={route.view} onChange={(v) => setRoute({ view: v })} />
        )}
        {route.view === 'turnos' && <TurnosView onOpenDay={goDay} />}
        {route.view === 'sala' && <SalaView onOpenCase={goSalaCase} onImport={goImport} />}
        {route.view === 'salaImport' && (
          <SalaImportView caseId={route.id} onBack={() => (route.id ? goSalaCase(route.id) : goSala())} onDone={goSalaCase} />
        )}
        {route.view === 'salaCase' && <SalaCaseView id={route.id} onBack={goSala} onImport={goImport} onOpenSettings={() => setSettingsOpen(true)} />}
        {route.view === 'day' && (
          <DayView day={route.day} onBack={goTurnos} onOpenCase={(name) => setRoute({ view: 'case', day: route.day, name })} onOpenSettings={() => setSettingsOpen(true)} />
        )}
        {route.view === 'case' && (
          <CaseView day={route.day} name={route.name} onBack={() => goDay(route.day)} onOpenSettings={() => setSettingsOpen(true)} />
        )}
      </main>
      <SettingsDialog open={settingsOpen} onClose={() => setSettingsOpen(false)} />
    </div>
  )
}
