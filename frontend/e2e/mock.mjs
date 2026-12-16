// Mock de window.pywebview.api (el backend de Python) con una carpeta de turnos ficticia.
// Registra las llamadas en window.__calls. Las preferencias persisten entre recargas (prefs.json).
export function mockBackend(fixture, { prefs = null } = {}) {
  return `(() => {
    const D = ${JSON.stringify(fixture)};
    const KEY = '__mock_prefs_json';
    ${prefs ? `localStorage.setItem(KEY, ${JSON.stringify(JSON.stringify(prefs))});` : ''}
    const load = () => JSON.parse(localStorage.getItem(KEY) || '{}');
    window.__calls = [];
    window.__mock = D;
    const base = {
      get_app_info: async () => ({ ok: true, version: D.version, root: D.root, root_exists: D.root_exists }),
      get_prefs: async () => ({ ok: true, prefs: load() }),
      set_pref: async (k, v) => { const p = load(); p[k] = v; localStorage.setItem(KEY, JSON.stringify(p)); return { ok: true } },
      list_days: async () => ({ ok: true, root: D.root, root_exists: D.root_exists, days: D.root_exists ? D.days : [] }),
      create_root_folder: async () => { D.root_exists = true; return { ok: true } },
      list_cases: async (day) => D.cases[day] ? { ok: true, day, cases: D.cases[day], has_analysis: false } : { ok: false, error: 'day_not_found' },
      read_case: async (day, name) => ({ ok: true, day, name, text: D.texts[name] ?? '', consultas: [] }),
    };
    const api = new Proxy(base, { get(t, k) {
      if (k === 'then') return undefined;
      return async (...a) => { window.__calls.push([String(k), a]); return t[k] ? t[k](...a) : { ok: true } };
    }});
    window.pywebview = { api };
  })()`
}

export async function newPage(browser, url, fixture, options = {}) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 820 }, locale: 'es-CL' })
  await context.addInitScript(mockBackend(fixture, options))
  const page = await context.newPage()
  const external = []
  page.on('request', (req) => {
    if (!req.url().startsWith(url)) external.push(req.url())
  })
  page.on('pageerror', (err) => external.push('pageerror: ' + err.message))
  await page.goto(url)
  return { page, context, external }
}
