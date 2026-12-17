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
      read_case: async (day, name) => ({ ok: true, day, name, text: D.texts[name] ?? '', consultas: [...(D.consultas[name] ?? [])] }),
      save_case: async (day, name, text) => { D.texts[name] = text; return { ok: true } },
      claude_status: async () => D.claude_status,
      // Control previo simulado: sólo el RUT de prueba 12.345.678-5 y el teléfono +56 9 8765 4321.
      check_text: async (text) => ({ ok: true, findings: findAll(text, 'question') }),
      start_consulta: async (day, name, question, token) => {
        if (D.start_error) return { ok: false, error: D.start_error };
        const findings = [...findAll(D.texts[name] ?? '', 'case'), ...findAll(question, 'question')];
        const expected = 'tok:' + question + ':' + (D.texts[name] ?? '').length;
        if (findings.length && token !== expected) return { ok: false, error: 'sensitive', findings, token: expected };
        const id = 's' + (++streams);
        S[id] = { chunks: D.answer_chunks.slice(), text: '', question, name, day, error: D.stream_error };
        return { ok: true, stream_id: id };
      },
      get_stream: async (id, offset) => {
        const s = S[id];
        if (!s) return { ok: false, error: 'stream_not_found' };
        if (s.chunks.length && !s.error) s.text += s.chunks.shift();
        const done = s.cancelled || !!s.error || s.chunks.length === 0;
        if (done && s.sala && !s.cancelled && !s.error && !s.result) {
          const c = D.sala[s.sala];
          if (s.analysis) {
            c.analysis = '# Análisis del caso — ' + s.sala + '\\n\\n' + s.text;
            c.has_analysis = true;
            s.result = { analysis: c.analysis };
          } else {
            const record = { hora: '2026-12-16T22:40:00', pregunta: s.question, respuesta: s.text };
            c.consultas.push(record);
            s.result = { record };
          }
        }
        if (done && s.analysis && !s.cancelled && !s.result) {
          D.analyses[s.day] = '# Análisis del turno\\n\\n' + s.text;
          s.result = { analysis: D.analyses[s.day] };
        }
        if (done && !s.analysis && !s.cancelled && !s.error && !s.result) {
          const record = { hora: '2026-12-16T10:15:00', archivo: s.name, pregunta: s.question, respuesta: s.text };
          (D.consultas[s.name] ??= []).push(record);
          s.result = { record };
        }
        const result = done ? (s.result ?? null) : null;
        return { ok: true, text: s.text.slice(offset), offset: s.text.length, done,
                 error: s.cancelled ? 'cancelled' : (s.error ?? null), result };
      },
      cancel_stream: async (id) => { if (S[id]) S[id].cancelled = true; return { ok: true } },
      get_analysis: async (day) => ({ ok: true, day, text: D.analyses[day] ?? null }),
      export_analysis: async (day, fmt) => ({ ok: true, path: 'C:/Users/medico/Documents/Turnos/' + day + '/analisis_' + day + '.' + fmt }),
      start_analisis: async (day, token) => {
        const names = (D.cases[day] ?? []).map((c) => c.name);
        const findings = names.flatMap((n) => findAll(D.texts[n] ?? '', 'case').map((f) => ({ ...f, case: n })));
        const expected = 'tok-dia:' + day;
        if (findings.length && token !== expected) return { ok: false, error: 'sensitive', findings, token: expected };
        const id = 's' + (++streams);
        S[id] = { chunks: D.analysis_chunks.slice(), text: '', day, analysis: true };
        return { ok: true, stream_id: id, cases: names.length };
      },
      // Sala: casos que se siguen varios días (D.sala[id] = { estado, alta, parts: {clave: texto}, ... }).
      list_sala: async () => ({ ok: true, root_exists: D.root_exists, cases: Object.keys(D.sala).map(summary)
        .sort((a, b) => (a.estado === 'alta') - (b.estado === 'alta') || (b.ultimo ?? '').localeCompare(a.ultimo ?? '')) }),
      choose_history_file: async () => structuredClone(D.history),
      compare_import: async (id, parts) => {
        if (!/^[A-Za-z0-9_ -]{1,80}$/.test(id)) return { ok: false, error: 'invalid_case' };
        const saved = D.sala[id]?.parts ?? {};
        const items = parts.map((p) => ({ key: p.key, status: !(p.key in saved) ? 'new' : norm(saved[p.key]) === norm(p.text) ? 'same' : 'changed' }));
        return { ok: true, exists: id in D.sala, items, id_findings: findAll(id, 'name') };
      },
      apply_import: async (id, parts, replace) => {
        const c = (D.sala[id] ??= { estado: 'en_curso', alta: null, consultas: [], has_analysis: false, parts: {} });
        const counts = { added: 0, replaced: 0, same: 0, kept: 0 };
        for (const p of parts) {
          if (!(p.key in c.parts)) { c.parts[p.key] = p.text; counts.added++ }
          else if (norm(c.parts[p.key]) === norm(p.text)) counts.same++
          else if (replace.includes(p.key)) { c.parts[p.key] = p.text; counts.replaced++ }
          else counts.kept++
        }
        return { ok: true, counts };
      },
      read_sala_case: async (id) => D.sala[id] ? { ok: true, case: summary(id), consultas: [...D.sala[id].consultas],
        parts: keysOf(D.sala[id]).map((k) => ({ key: k, text: D.sala[id].parts[k] })) } : { ok: false, error: 'case_not_found' },
      save_sala_part: async (id, key, text) => { D.sala[id].parts[key] = text; return { ok: true } },
      set_sala_state: async (id, estado, alta) => {
        if (estado === 'alta' && !alta) return { ok: false, error: 'invalid_day' };
        Object.assign(D.sala[id], { estado, alta: estado === 'alta' ? alta : null });
        return { ok: true, case: summary(id) };
      },
      open_sala_folder: async () => ({ ok: true }),
      start_sala_consulta: async (id, question, token) => {
        const c = D.sala[id];
        const findings = [...keysOf(c).flatMap((k) => findAll(c.parts[k], 'case').map((f) => ({ ...f, case: k }))),
                          ...findAll(question, 'question')];
        const expected = 'tok-sala:' + question + ':' + JSON.stringify(c.parts).length;
        if (findings.length && token !== expected) return { ok: false, error: 'sensitive', findings, token: expected, omitted: [] };
        const id2 = 's' + (++streams);
        S[id2] = { chunks: D.answer_chunks.slice(), text: '', question, sala: id };
        return { ok: true, stream_id: id2, omitted: [] };
      },
      start_sala_analisis: async (id, token) => {
        const c = D.sala[id];
        const findings = keysOf(c).flatMap((k) => findAll(c.parts[k], 'case').map((f) => ({ ...f, case: k })));
        const expected = 'tok-sala-analisis:' + JSON.stringify(c.parts).length;
        if (findings.length && token !== expected) return { ok: false, error: 'sensitive', findings, token: expected, omitted: [] };
        const id2 = 's' + (++streams);
        S[id2] = { chunks: D.sala_analysis_chunks.slice(), text: '', sala: id, analysis: true };
        return { ok: true, stream_id: id2, omitted: [] };
      },
      get_sala_analysis: async (id) => ({ ok: true, id, text: D.sala[id].analysis ?? null }),
      export_sala_analysis: async (id, fmt) => ({ ok: true, path: 'C:/Users/medico/Documents/Turnos/Sala/' + id + '/analisis_' + id + '.' + fmt }),
    };
    const norm = (t) => t.split('\\n').map((l) => l.trim().split(' ').filter(Boolean).join(' ')).filter(Boolean).join('\\n');
    const keysOf = (c) => Object.keys(c.parts).sort((a, b) => (a === 'encabezado' ? -1 : b === 'encabezado' ? 1 : a.localeCompare(b)));
    function summary(id) {
      const c = D.sala[id];
      const days = keysOf(c).filter((k) => k !== 'encabezado');
      const first = days[0] ?? null, last = days.at(-1) ?? null;
      const span = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 86400000) + 1;
      return { id, estado: c.estado, alta: c.alta, dias: days.length, primero: first, ultimo: last,
        estadia: first ? span(first, c.alta ?? last) : 0, consultas: c.consultas.length, has_analysis: c.has_analysis, modified: 0 };
    }
    const S = {};
    let streams = 0;
    function findAll(text, segment) {
      const out = [];
      for (const [kind, re] of [['rut', /12\\.345\\.678-5/g], ['phone', /\\+56 9 8765 4321/g]]) {
        for (const m of text.matchAll(re)) out.push({ kind, segment, start: m.index, end: m.index + m[0].length,
          match: m[0], before: text.slice(Math.max(0, m.index - 20), m.index), after: text.slice(m.index + m[0].length, m.index + m[0].length + 20) });
      }
      return out.sort((a, b) => a.start - b.start);
    }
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
