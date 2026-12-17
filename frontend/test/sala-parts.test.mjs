// Edición de la propuesta de separación (node --test, sin navegador).
import { test } from 'node:test'
import assert from 'node:assert/strict'
import { HEADER_KEY, cutAt, dateInLine, dayNumber, mergeWithPrevious, problems, setDate, sortParts, toPayload, validDay, withUid } from '../src/sala-parts.js'

const make = () => [
  withUid({ key: HEADER_KEY, text: '# Datos\n' }),
  withUid({ key: '2026-12-14', text: '## INGRESO 14/12/2026\nA\n', notes: 1 }),
  withUid({ key: '2026-12-15', text: '## EVOLUCIÓN 15/12/2026\nB\n## EVOLUCIÓN 16/12/2026\nC\n', notes: 2, findings: 1 }),
]

test('validDay y dateInLine', () => {
  assert.ok(validDay('2026-12-15'))
  for (const bad of ['2026-02-30', '2026-13-01', '15/12/2026', '', null]) assert.ok(!validDay(bad))
  assert.equal(dateInLine('**Fecha:** 16/12/2026 09:00'), '2026-12-16')
  assert.equal(dateInLine('16-12-26'), '2026-12-16')
  assert.equal(dateInLine('2026-12-16 control'), '2026-12-16')
  assert.equal(dateInLine('31/02/2026'), '')
  assert.equal(dateInLine('sin fecha'), '')
})

test('cortar una parte en una línea toma la fecha de esa línea', () => {
  const parts = make()
  const out = cutAt(parts, parts[2].uid, 2)
  assert.deepEqual(out.map((p) => p.key), [HEADER_KEY, '2026-12-14', '2026-12-15', '2026-12-16'])
  assert.equal(out[2].text, '## EVOLUCIÓN 15/12/2026\nB\n')
  assert.equal(out[3].text, '## EVOLUCIÓN 16/12/2026\nC\n')
  assert.equal(out[3].title, 'EVOLUCIÓN 16/12/2026')
  assert.equal(out[2].notes, 1)
  // Cortes que dejarían una parte vacía no hacen nada.
  assert.equal(cutAt(parts, parts[2].uid, 0), parts)
  assert.equal(cutAt(parts, parts[1].uid, 99), parts)
})

test('un corte sin fecha queda pendiente de fecha', () => {
  const parts = [withUid({ key: '2026-12-14', text: 'A\nB sin fecha\n' })]
  const out = cutAt(parts, parts[0].uid, 1)
  assert.equal(out[1].key, '')
  assert.deepEqual(problems(out), [out[1].uid])
})

test('unir con la anterior', () => {
  const parts = make()
  const out = mergeWithPrevious(parts, parts[2].uid)
  assert.deepEqual(out.map((p) => p.key), [HEADER_KEY, '2026-12-14'])
  assert.ok(out[1].text.startsWith('## INGRESO') && out[1].text.includes('\n\n## EVOLUCIÓN 15/12/2026'))
  assert.equal(out[1].notes, 3)
  assert.equal(out[1].findings, 1)
  assert.equal(mergeWithPrevious(parts, parts[0].uid), parts)
})

test('cambiar la fecha reordena, y si coincide con otra parte las junta', () => {
  const parts = make()
  let out = setDate(parts, parts[1].uid, '2026-12-17')
  assert.deepEqual(out.map((p) => p.key), [HEADER_KEY, '2026-12-15', '2026-12-17'])
  out = setDate(parts, parts[2].uid, '2026-12-14')
  assert.deepEqual(out.map((p) => p.key), [HEADER_KEY, '2026-12-14'])
  assert.ok(out[1].text.indexOf('INGRESO') < out[1].text.indexOf('EVOLUCIÓN'))
  assert.equal(out[1].notes, 3)
  // Una fecha incompleta (mientras se escribe) no junta nada.
  out = setDate(parts, parts[2].uid, '')
  assert.deepEqual(out.map((p) => p.key), [HEADER_KEY, '2026-12-14', ''])
})

test('orden, carga útil y número de día', () => {
  const parts = [withUid({ key: '' }), withUid({ key: '2026-12-15', text: 'x' }), withUid({ key: HEADER_KEY, text: ' ' })]
  assert.deepEqual(sortParts(parts).map((p) => p.key), [HEADER_KEY, '2026-12-15', ''])
  assert.deepEqual(toPayload(parts.map((p) => ({ ...p, text: p.text ?? '' }))), [{ key: '2026-12-15', text: 'x' }])
  assert.equal(dayNumber('2026-12-14', '2026-12-14'), 1)
  assert.equal(dayNumber('2026-12-30', '2027-01-02'), 4)
  assert.equal(dayNumber(null, '2026-12-14'), null)
})
