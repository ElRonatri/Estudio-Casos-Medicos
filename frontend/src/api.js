// Puente hacia el backend de Python expuesto por PyWebView en `window.pywebview.api`.

let apiPromise = null

export function getApi(timeoutMs = 4000) {
  if (!apiPromise) {
    apiPromise = new Promise((resolve) => {
      if (window.pywebview?.api) return resolve(window.pywebview.api)
      const onReady = () => resolve(window.pywebview?.api ?? null)
      window.addEventListener('pywebviewready', onReady, { once: true })
      setTimeout(() => {
        window.removeEventListener('pywebviewready', onReady)
        resolve(window.pywebview?.api ?? null)
      }, timeoutMs)
    })
  }
  return apiPromise
}

async function call(method, ...args) {
  const api = await getApi()
  if (!api || typeof api[method] !== 'function') {
    return { ok: false, error: 'no_backend' }
  }
  try {
    const result = await api[method](...args)
    return result ?? { ok: false, cancelled: true }
  } catch (err) {
    return { ok: false, error: 'generic', detail: String(err?.message ?? err) }
  }
}

export const backend = {
  info: () => call('get_app_info'),
  // Carpeta de turnos
  chooseRoot: () => call('choose_root_folder'),
  resetRoot: () => call('reset_root_folder'),
  createRoot: () => call('create_root_folder'),
  openFolder: (day = null) => call('open_folder', day),
  // Días y casos
  listDays: () => call('list_days'),
  listCases: (day) => call('list_cases', day),
  readCase: (day, name) => call('read_case', day, name),
  saveCase: (day, name, text) => call('save_case', day, name, text),
  // Claude
  claudeStatus: () => call('claude_status'),
  checkText: (text) => call('check_text', text),
  // Sin hallazgos (o con el token que confirma ese texto exacto) devuelve { stream_id }.
  // Con hallazgos: { ok: false, error: 'sensitive', findings, token }.
  startConsulta: (day, name, question, token = null) => call('start_consulta', day, name, question, token),
  getStream: (id, offset) => call('get_stream', id, offset),
  cancelStream: (id) => call('cancel_stream', id),
  openUrl: (url) => call('open_url', url),
  // Análisis de la jornada
  startAnalisis: (day, token = null) => call('start_analisis', day, token),
  getAnalysis: (day) => call('get_analysis', day),
  exportAnalysis: (day, fmt) => call('export_analysis', day, fmt),
  // Sala (hospitalizados): un caso que se sigue varios días
  listSala: () => call('list_sala'),
  chooseHistory: () => call('choose_history_file'),
  previewHistory: (text) => call('preview_history', text),
  compareImport: (id, parts) => call('compare_import', id, parts),
  applyImport: (id, parts, replace = []) => call('apply_import', id, parts, replace),
  readSalaCase: (id) => call('read_sala_case', id),
  saveSalaPart: (id, key, text) => call('save_sala_part', id, key, text),
  setSalaState: (id, estado, alta = null) => call('set_sala_state', id, estado, alta),
  openSalaFolder: (id) => call('open_sala_folder', id),
  startSalaConsulta: (id, question, token = null) => call('start_sala_consulta', id, question, token),
  startSalaAnalisis: (id, token = null) => call('start_sala_analisis', id, token),
  getSalaAnalysis: (id) => call('get_sala_analysis', id),
  exportSalaAnalysis: (id, fmt) => call('export_sala_analysis', id, fmt),
}
