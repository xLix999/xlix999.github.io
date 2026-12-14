/* xLixDex-Weiterleitung (Cloudflare Worker)
   Leitet Preisabfragen an PokemonPriceTracker weiter. Der Schlüssel liegt nur hier als Secret PPT_KEY,
   nicht in der App. Nur xLixDex (xlix999.github.io) darf die Weiterleitung benutzen. */
const ALLOWED = ['https://xlix999.github.io', 'http://localhost:8765'];
const DAY = 86400;

function cors(origin){
  return { 'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS', 'Access-Control-Allow-Headers': 'Content-Type', 'Access-Control-Max-Age': '86400', 'Vary': 'Origin' };
}
function json(obj, status, origin){
  return new Response(JSON.stringify(obj), { status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...cors(origin) } });
}

export default {
  async fetch(req, env, ctx){
    const origin = req.headers.get('Origin') || '';
    const ok = ALLOWED.includes(origin);
    if (req.method === 'OPTIONS') return new Response(null, { status: ok ? 204 : 403, headers: ok ? cors(origin) : {} });
    if (!ok) return json({ error: 'Nur für xLixDex' }, 403, 'null');
    const url = new URL(req.url);

    if (url.pathname === '/ppt'){
      if (!env.PPT_KEY) return json({ error: 'PPT_KEY fehlt (Secret in Cloudflare anlegen)' }, 500, origin);
      const id = (url.searchParams.get('tcgPlayerId') || '').replace(/\D/g, '');
      if (!id) return json({ error: 'tcgPlayerId fehlt' }, 400, origin);
      const lang = url.searchParams.get('language') === 'japanese' ? '&language=japanese' : '';
      /* Preise je Zustand gibt es nur mit includeHistory (2 Abrufe pro Karte, also 50 Karten am Tag gratis) */
      const target = 'https://www.pokemonpricetracker.com/api/v2/cards?tcgPlayerId=' + id + lang + '&includeHistory=true&days=3';
      /* 3 Tage zwischenspeichern – spart Abrufe (Gratis-Tarif: 100 pro Tag) */
      const cache = caches.default, key = new Request('https://cache.xlixdex/ppt2/' + id + lang);
      let res = await cache.match(key);
      if (!res){
        const r = await fetch(target, { headers: { Authorization: 'Bearer ' + env.PPT_KEY, Accept: 'application/json' } });
        const body = await r.text();
        res = new Response(body, { status: r.status, headers: { 'Content-Type': 'application/json; charset=utf-8', 'Cache-Control': 'max-age=' + 3 * DAY } });
        if (r.ok) ctx.waitUntil(cache.put(key, res.clone()));
      }
      return new Response(res.body, { status: res.status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...cors(origin) } });
    }
    /* PokéWallet: Schlüssel liegt als Secret PW_KEY nur hier */
    if (url.pathname.startsWith('/pw/')){
      if (!env.PW_KEY) return json({ error: 'PW_KEY fehlt (Secret in Cloudflare anlegen)' }, 500, origin);
      const r = await fetch('https://api.pokewallet.io/' + url.pathname.slice(4) + url.search, { headers: { 'X-API-Key': env.PW_KEY } });
      return new Response(r.body, { status: r.status, headers: { 'Content-Type': r.headers.get('Content-Type') || 'application/json', ...cors(origin) } });
    }
    /* Google Gemini (Gratis-Tarif): Schlüssel als Secret GEMINI_KEY; die App schickt den fertigen generateContent-Body */
    if (url.pathname === '/gemini' && req.method === 'POST'){
      if (!env.GEMINI_KEY) return json({ error: 'GEMINI_KEY fehlt (Secret in Cloudflare anlegen)' }, 500, origin);
      const model = (url.searchParams.get('model') || 'gemini-3.8-flash').replace(/[^a-z0-9.-]/gi, '');
      if (!/^gemini-[a-z0-9.-]+$/i.test(model)) return json({ error: 'Modell nicht erlaubt' }, 400, origin);
      const r = await fetch('https://generativelanguage.googleapis.com/v1beta/models/' + model + ':generateContent', { method: 'POST', headers: { 'x-goog-api-key': env.GEMINI_KEY, 'Content-Type': 'application/json' }, body: await req.text() });
      return new Response(r.body, { status: r.status, headers: { 'Content-Type': 'application/json; charset=utf-8', ...cors(origin) } });
    }
    if (url.pathname === '/' || url.pathname === '/status') return json({ ok: true, ppt: !!env.PPT_KEY, pw: !!env.PW_KEY, gemini: !!env.GEMINI_KEY }, 200, origin);
    return json({ error: 'Unbekannter Pfad' }, 404, origin);
  }
};
