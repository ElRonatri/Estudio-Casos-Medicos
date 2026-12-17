// Edición de la propuesta de separación de una historia antes de guardarla (sin React).
// Una parte es { uid, key, text, notes, title, findings }; key es 'encabezado' o 'AAAA-MM-DD'.

export const HEADER_KEY = 'encabezado'

let nextUid = 1
export const withUid = (part) => ({ notes: 0, title: '', findings: 0, ...part, uid: nextUid++ })

export function validDay(key) {
  if (typeof key !== 'string' || !/^\d{4}-\d{2}-\d{2}$/.test(key)) return false
  const [y, m, d] = key.split('-').map(Number)
  const date = new Date(y, m - 1, d)
  return date.getFullYear() === y && date.getMonth() === m - 1 && date.getDate() === d
}

const pad = (n) => String(n).padStart(2, '0')

// Primera fecha de una línea (dd/mm/aaaa, dd-mm-aa, aaaa-mm-dd) como clave, o ''.
export function dateInLine(line) {
  let m = /(?<![\d/.-])(\d{1,2})[/.-](\d{1,2})[/.-](\d{4}|\d{2})(?![\d/-])/.exec(line)
  if (m) {
    const year = m[3].length === 2 ? 2000 + Number(m[3]) : Number(m[3])
    const key = `${year}-${pad(m[2])}-${pad(m[1])}`
    if (validDay(key)) return key
  }
  m = /(?<![\d/.-])(\d{4})[/-](\d{1,2})[/-](\d{1,2})(?![\d/-])/.exec(line)
  if (m) {
    const key = `${m[1]}-${pad(m[2])}-${pad(m[3])}`
    if (validDay(key)) return key
  }
  return ''
}

function join(a, b) {
  return a.replace(/\n*$/, '\n') + '\n' + b
}

function plainTitle(line) {
  return line.replace(/^\s*(#{1,6}|>|[-*+])\s+/, '').replaceAll('**', '').trim()
}

// Encabezado primero; después los días en orden; las partes sin fecha al final.
export function sortParts(parts) {
  const rank = (p) => (p.key === HEADER_KEY ? '0' : validDay(p.key) ? '1' + p.key : '2')
  return [...parts].sort((a, b) => (rank(a) < rank(b) ? -1 : rank(a) > rank(b) ? 1 : 0))
}

export function mergeWithPrevious(parts, uid) {
  const i = parts.findIndex((p) => p.uid === uid)
  if (i <= 0) return parts
  const prev = parts[i - 1]
  const cur = parts[i]
  const merged = { ...prev, text: join(prev.text, cur.text), notes: prev.notes + cur.notes, findings: prev.findings + cur.findings }
  return [...parts.slice(0, i - 1), merged, ...parts.slice(i + 1)]
}

// Corta una parte antes de la línea `lineIndex`: la parte nueva toma la fecha que haya en esa línea.
export function cutAt(parts, uid, lineIndex) {
  const i = parts.findIndex((p) => p.uid === uid)
  if (i < 0) return parts
  const lines = parts[i].text.split('\n')
  if (lineIndex <= 0 || lineIndex >= lines.length) return parts
  const before = lines.slice(0, lineIndex).join('\n').replace(/\n*$/, '\n')
  const after = lines.slice(lineIndex).join('\n')
  if (!before.trim() || !after.trim()) return parts
  const line = lines[lineIndex]
  const first = { ...parts[i], text: before, notes: Math.max(1, parts[i].notes - 1) }
  const second = withUid({ key: dateInLine(line), text: after, notes: 1, title: plainTitle(line), findings: 0 })
  return [...parts.slice(0, i), first, second, ...parts.slice(i + 1)]
}

// Cambia la fecha de una parte; si ya hay otra con esa fecha, se juntan (en orden cronológico).
export function setDate(parts, uid, key) {
  const cur = parts.find((p) => p.uid === uid)
  if (!cur) return parts
  const other = validDay(key) ? parts.find((p) => p.uid !== uid && p.key === key) : null
  if (!other) return sortParts(parts.map((p) => (p.uid === uid ? { ...p, key } : p)))
  const [a, b] = parts.indexOf(other) < parts.indexOf(cur) ? [other, cur] : [cur, other]
  const merged = { ...other, text: join(a.text, b.text), notes: other.notes + cur.notes, findings: other.findings + cur.findings }
  return sortParts(parts.filter((p) => p.uid !== uid).map((p) => (p.uid === other.uid ? merged : p)))
}

// Problemas que impiden guardar: partes sin fecha válida.
export function problems(parts) {
  return parts.filter((p) => p.key !== HEADER_KEY && !validDay(p.key)).map((p) => p.uid)
}

export const toPayload = (parts) => parts.filter((p) => p.text.trim()).map((p) => ({ key: p.key, text: p.text }))

// Día N de hospitalización (el primer día registrado es el día 1).
export function dayNumber(first, key) {
  if (!validDay(first) || !validDay(key)) return null
  const [a, b] = [first, key].map((k) => {
    const [y, m, d] = k.split('-').map(Number)
    return Date.UTC(y, m - 1, d)
  })
  return Math.round((b - a) / 86400000) + 1
}
