import { newPage } from './mock.mjs'

export default async function ui({ browser, url, fixture, check, screenshots }) {
  // Lista de días
  {
    const { page, context, external } = await newPage(browser, url, fixture)
    await page.getByTestId('day-list').waitFor()
    const items = await page.getByTestId('day-list').locator('li').count()
    check(items === 3, 'la vista Turnos lista los 3 días')
    const first = await page.getByTestId('day-2026-12-16').innerText()
    check(/3 casos/.test(first) && /4 consultas/.test(first) && /Sin análisis/.test(first), 'cada día muestra casos, consultas y estado del análisis')
    check(/Con análisis/.test(await page.getByTestId('day-2026-12-15').innerText()), 'día con análisis marcado')
    check((await page.getByTestId('root-path').innerText()).includes('Turnos'), 'muestra la carpeta raíz')
    if (screenshots) await page.screenshot({ path: `${screenshots}/turnos.png` })

    // Navegación a un día y a un caso
    await page.getByTestId('day-2026-12-16').click()
    await page.getByTestId('case-list').waitFor()
    check((await page.getByTestId('case-list').locator('li').count()) === 3, 'la vista del día lista sus casos')
    if (screenshots) await page.screenshot({ path: `${screenshots}/dia.png` })
    await page.getByText('caso_01_dolor_toracico').click()
    await page.getByText('Hombre de 58 años').waitFor()
    check(true, 'abre el texto del caso')
    await page.getByRole('button', { name: 'Turnos' }).click()
    await page.getByTestId('day-list').waitFor()
    check(true, 'la miga de pan vuelve a Turnos')

    // Tema oscuro persistido en las preferencias (backend), no en el perfil del navegador
    await page.getByTestId('theme-toggle').click()
    const prefs = await page.evaluate(() => JSON.parse(localStorage.getItem('__mock_prefs_json')))
    check(prefs.theme === 'dark', 'el tema se guarda vía set_pref')
    if (screenshots) await page.screenshot({ path: `${screenshots}/turnos-oscuro.png` })
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }

  // Carpeta raíz inexistente
  {
    const { page, context } = await newPage(browser, url, { ...fixture, root_exists: false })
    await page.getByTestId('root-missing').waitFor()
    check(true, 'avisa si la carpeta de turnos no existe')
    if (screenshots) await page.screenshot({ path: `${screenshots}/sin-carpeta.png` })
    await page.getByRole('button', { name: 'Crear carpeta' }).click()
    await page.getByTestId('day-list').waitFor()
    check(true, 'crear la carpeta muestra los días')
    await context.close()
  }
}
