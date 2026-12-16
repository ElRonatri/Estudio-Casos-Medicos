import { newPage } from './mock.mjs'

export default async function jornada({ browser, url, fixture, check, screenshots }) {
  // Sin hallazgos: analizar, ver el resultado y exportar
  {
    const fx = structuredClone(fixture)
    fx.texts['caso_02_fiebre_lactante.md'] = '# Fiebre en lactante\n\nLactante de 2 meses, fiebre de 38,6 °C.\n'
    const { page, context, external } = await newPage(browser, url, fx)
    await page.getByTestId('day-2026-12-16').click()
    await page.getByTestId('analyze').click()
    await page.getByTestId('analysis').waitFor({ timeout: 5000 })
    const analysis = page.getByTestId('analysis')
    check((await analysis.locator('h2').allInnerTexts()).join('|') === 'Resumen del turno|Análisis por caso|Temas a estudiar|Preguntas de repaso|Referencias sugeridas',
      'el análisis llega en streaming y muestra sus secciones')
    check((await analysis.locator('table td').first().innerText()) === 'Alta', 'los temas priorizados se ven como tabla')
    await page.getByTestId('export-docx').click()
    await page.getByTestId('export-ok').waitFor()
    check(/analisis_2026-12-16\.docx/.test(await page.getByTestId('export-ok').innerText()), 'exporta a .docx')
    await page.getByTestId('export-md').click()
    await page.waitForFunction(() => window.__calls.some(([m, a]) => m === 'export_analysis' && a[1] === 'md'))
    check(true, 'exporta a .md')
    if (screenshots) await page.screenshot({ path: `${screenshots}/jornada.png`, fullPage: true })
    // Volver a analizar pide confirmación
    await page.getByTestId('reanalyze').click()
    await page.getByTestId('confirm-replace').waitFor()
    check(true, 'volver a analizar pide confirmar el reemplazo')
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }

  // Con hallazgos en un caso: bloqueo con enlace al caso
  {
    const { page, context } = await newPage(browser, url, structuredClone(fixture))
    await page.getByTestId('day-2026-12-16').click()
    await page.getByTestId('analyze').click()
    await page.getByTestId('sensitive-warning').waitFor()
    const text = await page.getByTestId('sensitive-warning').innerText()
    check(/caso_02_fiebre_lactante/.test(text), 'el aviso del análisis indica en qué caso está el hallazgo')
    if (screenshots) await page.screenshot({ path: `${screenshots}/jornada-bloqueada.png` })
    await page.getByRole('button', { name: 'Abrir caso' }).click()
    await page.getByTestId('question').waitFor()
    check((await page.getByTestId('case-body').innerText()).includes('Fiebre en lactante'), '«Abrir caso» lleva al caso para editarlo')
    await context.close()
  }
}
