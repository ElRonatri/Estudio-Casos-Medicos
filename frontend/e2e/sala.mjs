import { newPage } from './mock.mjs'

async function openSala(page) {
  await page.getByTestId('tab-sala').click()
  await page.getByTestId('sala-list-open').waitFor()
}

export default async function sala({ browser, url, fixture, check, screenshots }) {
  // Lista de casos de sala
  {
    const { page, context, external } = await newPage(browser, url, structuredClone(fixture))
    await openSala(page)
    check((await page.getByTestId('tab-sala').getAttribute('aria-selected')) === 'true', 'la pestaña Sala queda seleccionada')
    const open = await page.getByTestId('sala-list-open').innerText()
    check(/cama12_neumonia/.test(open) && /2 días de estadía/.test(open) && /2 días registrados/.test(open), 'la pestaña Sala lista los casos en curso con su estadía')
    const discharged = await page.getByTestId('sala-list-discharged').innerText()
    check(/cama3_pielonefritis/.test(discharged) && /Alta: /.test(discharged) && /4 días de estadía/.test(discharged), 'los casos de alta van aparte, con la fecha de alta')
    if (screenshots) await page.screenshot({ path: `${screenshots}/sala.png` })
    await page.getByTestId('tab-turnos').click()
    await page.getByTestId('day-list').waitFor()
    check(true, 'la pestaña Turnos sigue igual')
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }

  // Importar una historia como caso nuevo, corrigiendo una separación
  {
    const { page, context, external } = await newPage(browser, url, structuredClone(fixture))
    await openSala(page)
    await page.getByTestId('sala-import').click()
    await page.getByTestId('choose-history').click()
    await page.getByTestId('part-list').waitFor()
    check((await page.getByTestId('part-list').locator(':scope > li').count()) === 3, 'propone encabezado y un día por fecha')
    check(/1 posible dato identificable/.test(await page.getByTestId('part-0').innerText()), 'marca los posibles datos identificables de cada parte')
    check(/historia_anonimizada\.md/.test(await page.getByTestId('history-file').innerText()), 'muestra el archivo elegido')

    // Un nombre que ya existe no se puede usar como caso nuevo.
    await page.getByTestId('case-id').fill('cama12_neumonia')
    await page.getByTestId('case-exists').waitFor()
    check(await page.getByTestId('import-save').isDisabled(), 'no deja crear un caso con un nombre que ya existe')

    await page.getByTestId('case-id').fill('cama7_neumonia')
    await page.getByTestId('import-summary').waitFor()
    check(/Se agregarán 3/.test(await page.getByTestId('import-summary').innerText()), 'resume lo que se guardará')

    // Las notas del 15 y del 16 quedaron juntas: cortar en el segundo título.
    const day = page.getByTestId('part-2')
    await day.getByRole('button', { name: 'Ver texto' }).click()
    const line = day.getByTestId('part-text').locator(':scope > div').filter({ hasText: /^## EVOLUCIÓN MÉDICA/ }).nth(1)
    await line.hover()
    await line.getByTestId('cut-here').click()
    check((await page.getByTestId('part-list').locator(':scope > li').count()) === 4, 'cortar aquí separa la nota en una parte nueva')
    await page.getByTestId('needs-date').waitFor()
    check(await page.getByTestId('import-save').isDisabled(), 'una parte sin fecha impide guardar')
    await page.getByTestId('part-3').getByTestId('part-date').fill('2026-12-16')
    await page.getByTestId('import-summary').waitFor()
    check(/Se agregarán 4/.test(await page.getByTestId('import-summary').innerText()), 'con la fecha asignada, se puede guardar')
    if (screenshots) await page.screenshot({ path: `${screenshots}/sala-importar.png`, fullPage: true })

    await page.getByTestId('import-save').click()
    await page.getByTestId('timeline').waitFor()
    check((await page.getByTestId('sala-case-title').innerText()) === 'cama7_neumonia', 'al guardar abre el caso')
    check((await page.getByTestId('timeline').locator('li').count()) === 4, 'la línea de tiempo muestra encabezado y días')
    check(/Mejor\. Alta probable\./.test(await page.getByTestId('part-body').innerText()), 'muestra el último día')
    check(/Día 3/.test(await page.getByTestId('timeline-2026-12-16').innerText()), 'numera los días de hospitalización')
    await page.getByTestId('timeline-2026-12-15').click()
    const body15 = await page.getByTestId('part-body').innerText()
    check(/Buena respuesta/.test(body15) && !/Alta probable/.test(body15), 'cada día queda con su propia nota')
    check(/3 días de estadía/.test(await page.getByTestId('sala-stay').innerText()), 'muestra la estadía')
    if (screenshots) await page.screenshot({ path: `${screenshots}/sala-caso.png` })
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }

  // Reimportar sobre un caso existente, alta, reapertura y edición
  {
    const { page, context, external } = await newPage(browser, url, structuredClone(fixture))
    await openSala(page)
    await page.getByTestId('sala-cama12_neumonia').click()
    await page.getByTestId('timeline').waitFor()
    await page.getByTestId('import-update').click()
    await page.getByTestId('choose-history').click()
    await page.getByTestId('import-summary').waitFor()
    check(await page.getByTestId('target-existing').isChecked(), 'desde el caso, la importación apunta a ese caso')
    const statuses = await Promise.all([0, 1, 2].map((i) => page.getByTestId(`part-${i}`).innerText()))
    check(/Sin cambios/.test(statuses[0]) && /Sin cambios/.test(statuses[1]) && /Cambió/.test(statuses[2]), 'distingue partes sin cambios y partes que cambiaron')
    check(/Se agregarán 0, se reemplazarán 0 y se conservarán 3/.test(await page.getByTestId('import-summary').innerText()), 'por defecto no reemplaza nada')
    check(await page.getByTestId('import-save').isDisabled(), 'sin nada nuevo no hay qué guardar')
    await page.getByTestId('part-replace').check()
    check(/se reemplazarán 1/.test(await page.getByTestId('import-summary').innerText()), 'marcar «reemplazar» cuenta la parte')
    await page.getByTestId('import-save').click()
    await page.getByTestId('timeline').waitFor()
    await page.getByTestId('timeline-2026-12-15').click()
    check(/Buena respuesta/.test(await page.getByTestId('part-body').innerText()), 'reemplaza el día que cambió')

    // Alta y reapertura
    await page.getByTestId('discharge').click()
    check((await page.getByTestId('discharge-date').inputValue()) === '2026-12-15', 'propone como alta el último día registrado')
    await page.getByTestId('discharge-date').fill('2026-12-17')
    await page.getByTestId('confirm-discharge').click()
    await page.getByTestId('reopen').waitFor()
    check(/4 días de estadía/.test(await page.getByTestId('sala-stay').innerText()), 'el alta cierra la estadía en su fecha')
    await page.getByTestId('reopen').click()
    await page.getByTestId('discharge').waitFor()
    check(true, 'se puede reabrir un caso')

    // Editar un día: avisa de datos identificables mientras se escribe
    await page.getByTestId('edit-part').click()
    await page.getByTestId('part-editor').fill('## EVOLUCIÓN\n\nAfebril. RUT 12.345.678-5\n')
    await page.getByText('Aún queda 1 posible dato identificable').waitFor()
    await page.getByTestId('part-editor').fill('## EVOLUCIÓN\n\nAfebril, sin datos.\n')
    await page.getByTestId('save-part').click()
    await page.getByText('Afebril, sin datos.').waitFor()
    check(true, 'edita y guarda un día del caso')
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }
}
