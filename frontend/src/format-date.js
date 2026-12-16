// Fechas de las carpetas de turnos (AAAA-MM-DD) en formato legible, sin desfases de zona horaria.
export function parseDay(day) {
  const [y, m, d] = day.split('-').map(Number)
  return new Date(y, m - 1, d)
}

export function formatDay(day, lang, style = 'long') {
  const options =
    style === 'long'
      ? { weekday: 'long', day: 'numeric', month: 'long', year: 'numeric' }
      : { weekday: 'short', day: 'numeric', month: 'short' }
  const text = new Intl.DateTimeFormat(lang, options).format(parseDay(day))
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function todayKey(now = new Date()) {
  const pad = (n) => String(n).padStart(2, '0')
  return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`
}

export function formatTime(seconds, lang) {
  return new Intl.DateTimeFormat(lang, { hour: '2-digit', minute: '2-digit' }).format(new Date(seconds * 1000))
}
