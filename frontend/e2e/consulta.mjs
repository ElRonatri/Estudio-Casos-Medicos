import { newPage } from './mock.mjs'

async function openCase(page, name) {
  await page.getByTestId('day-2026-12-16').click()
  await page.getByText(name).click()
  await page.getByTestId('question').waitFor()
}

export default async function consulta({ browser, url, fixture, check, screenshots }) {
  // Caso con Markdown renderizado, historial y respuesta nueva en streaming
  {
    const { page, context, external } = await newPage(browser, url, structuredClone(fixture))
    await openCase(page, 'caso_01_dolor_toracico')
    check(await page.getByTestId('case-body').locator('table').count() === 1, 'el caso se muestra como Markdown (tabla)')
    check(await page.getByTestId('chat-log').getByText('¿Cómo estratifico el riesgo?').count() === 1, 'muestra las consultas previas del caso')
    await page.getByTestId('question').fill('¿Qué indico de entrada?')
    await page.getByTestId('send').click()
    await page.getByTestId('chat-log').getByText('Consulta a cardiología.').waitFor({ timeout: 5000 })
    const strong = await page.getByTestId('chat-log').locator('strong', { hasText: 'AAS' }).count()
    check(strong === 1, 'la respuesta llega en streaming y se renderiza como Markdown')
    check((await page.getByTestId('question').inputValue()) === '', 'la pregunta se limpia al terminar')
    const calls = await page.evaluate(() => window.__calls.filter(([m]) => m === 'start_consulta'))
    check(calls.length === 1 && calls[0][1][3] === null, 'envía sin token de confirmación cuando no hay hallazgos')
    if (screenshots) await page.screenshot({ path: `${screenshots}/caso-chat.png` })
    check(external.length === 0, `sin peticiones externas ni errores (${external.join(', ')})`)
    await context.close()
  }

  // Hallazgo en la pregunta: aviso en vivo, bloqueo y confirmación explícita
  {
    const { page, context } = await newPage(browser, url, structuredClone(fixture))
    await openCase(page, 'caso_01_dolor_toracico')
    await page.getByTestId('question').fill('El RUT 12.345.678-5 ¿cambia algo?')
    await page.getByTestId('live-findings').waitFor()
    check(true, 'resalta en vivo un RUT escrito en la pregunta')
    await page.getByTestId('send').click()
    await page.getByTestId('sensitive-warning').waitFor()
    const marked = await page.getByTestId('sensitive-warning').locator('mark').innerText()
    check(marked === '12.345.678-5', 'el envío se bloquea y el hallazgo aparece resaltado')
    check(await page.getByTestId('sensitive-confirm').isDisabled(), 'confirmar exige marcar la casilla')
    if (screenshots) await page.screenshot({ path: `${screenshots}/caso-bloqueado.png` })
    await page.getByTestId('sensitive-confirm-check').check()
    await page.getByTestId('sensitive-confirm').click()
    await page.getByTestId('chat-log').getByText('Consulta a cardiología.').waitFor({ timeout: 5000 })
    const calls = await page.evaluate(() => window.__calls.filter(([m]) => m === 'start_consulta'))
    check(calls.length === 2 && calls[1][1][3]?.startsWith('tok:'), 'tras confirmar se reenvía con el token de ese texto')
    await context.close()
  }

  // Hallazgo en el caso: editar el caso lo desbloquea
  {
    const { page, context } = await newPage(browser, url, structuredClone(fixture))
    await openCase(page, 'caso_02_fiebre_lactante')
    await page.getByTestId('question').fill('¿Punción lumbar?')
    await page.getByTestId('send').click()
    await page.getByTestId('sensitive-warning').waitFor()
    await page.getByTestId('case-body').locator('mark').first().waitFor({ timeout: 2000 }).catch(() => {})
    check(await page.getByTestId('case-body').locator('mark').count() === 1, 'el hallazgo se resalta en el caso')
    await page.getByRole('button', { name: 'Editar caso' }).click()
    const editor = page.getByTestId('case-editor')
    await editor.fill((await editor.inputValue()).replace(' Contacto: +56 9 8765 4321.', ''))
    await page.getByTestId('save-case').click()
    await page.getByTestId('case-editor').waitFor({ state: 'detached' })
    await page.getByTestId('send').click()
    await page.getByTestId('chat-log').getByText('Consulta a cardiología.').waitFor({ timeout: 5000 })
    const saved = await page.evaluate(() => window.__calls.filter(([m]) => m === 'save_case').length)
    check(saved === 1, 'tras editar y guardar el caso, la consulta se envía')
    await context.close()
  }

  // Error de configuración con pasos + ajustes
  {
    const { page, context } = await newPage(browser, url, { ...structuredClone(fixture), start_error: 'cli_not_found' })
    await openCase(page, 'caso_01_dolor_toracico')
    await page.getByTestId('question').fill('Hola')
    await page.getByTestId('send').click()
    const error = await page.getByTestId('claude-error').innerText()
    check(/install\.ps1/.test(error) && /iniciar? sesión|inicia sesión/.test(error), 'sin CLI muestra los pasos para instalarlo e iniciar sesión')
    if (screenshots) await page.screenshot({ path: `${screenshots}/caso-sin-cli.png` })
    await page.getByTestId('claude-error').getByRole('button', { name: 'Conexión con Claude' }).click()
    await page.getByTestId('settings-dialog').waitFor()
    await page.getByTestId('check-connection').click()
    await page.getByTestId('connection-ok').waitFor()
    check(/sesión de Claude Code/.test(await page.getByTestId('connection-ok').innerText()), 'verificar conexión informa la sesión')
    await page.getByLabel('Clave API (variable ANTHROPIC_API_KEY)').check()
    const prefs = await page.evaluate(() => JSON.parse(localStorage.getItem('__mock_prefs_json')))
    check(prefs.authMode === 'api_key', 'el modo de autenticación se guarda en las preferencias')
    if (screenshots) await page.screenshot({ path: `${screenshots}/ajustes.png` })
    await context.close()
  }
}
