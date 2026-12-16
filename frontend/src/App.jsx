import { useEffect, useState } from 'react'
import { backend } from './api.js'
import { useI18n } from './i18n.jsx'
import { loadPref, savePref } from './storage.js'
import { formatDay } from './format-date.js'
import Header from './components/Header.jsx'
import TurnosView from './views/TurnosView.jsx'
import DayView from './views/DayView.jsx'
import CaseView from './views/CaseView.jsx'
import SettingsDialog from './components/SettingsDialog.jsx'

function initialTheme() {
  const saved = loadPref('theme')
  if (saved === 'light' || saved === 'dark') return saved
  return window.matchMedia?.('(prefers-color-scheme: dark)').matches ? 'dark' : 'light'
}

// Navegación: { view: 'turnos' } | { view: 'day', day } | { view: 'case', day, name }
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

  const crumbs = [{ label: t('nav.turnos'), onClick: route.view === 'turnos' ? null : goTurnos }]
  if (route.day) crumbs.push({ label: formatDay(route.day, lang, 'short'), onClick: route.view === 'case' ? () => goDay(route.day) : null })
  if (route.view === 'case') crumbs.push({ label: route.name.replace(/\.md$/i, '') })

  return (
    <div className="flex h-full flex-col">
      <Header theme={theme} onToggleTheme={() => setTheme(theme === 'dark' ? 'light' : 'dark')} version={version} crumbs={crumbs.length > 1 ? crumbs : []} onOpenSettings={() => setSettingsOpen(true)} />
      <main className="min-h-0 flex-1 overflow-y-auto px-5 py-5">
        {route.view === 'turnos' && <TurnosView onOpenDay={goDay} />}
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
