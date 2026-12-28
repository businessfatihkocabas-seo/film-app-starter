// Cloudflare Pages Function: /api/lookup
// Sofort-Suche beim Hinzufügen (Knopf „+“): sucht Filme und Serien bei TMDB und liefert sie gleich vollständig,
// damit ein neuer Titel nicht erst nach dem Nachtlauf Poster, Jahr, Besetzung usw. hat.
//
// Aufruf: GET /api/lookup?q=<Titel>  (Jahreszahl erlaubt: „Herr der Ringe 2001“; Tippfehler über IMDb-Vorschläge)
// Antwort: {items: [{id: tt…, imdb, title, label?, year, type, genres, runtime, cast, director, country,
//           plot, plotDe, plotTr, poster|null, trailer, tmdbRating, rating?, seasons?, aka: [Namen in DE/EN/TR/Original]}]}
//   höchstens 6: zuerst die nach functions/_lib/search.js passenden (Jahr zählt mit), dann der Rest in TMDB-Reihenfolge
//   rating  = IMDb-Wertung (Cinemeta, wie im Nachtlauf), seasons = ausgestrahlte Folgen je Staffel (wie tools/seasons.py)
// Reihenfolge = Relevanz bei TMDB, Filme und Serien gemischt: die Art-Auswahl im Formular sortiert bewusst NICHT um
// (Test 2026-11-15: mit Vorrang „Film“ fiel die Serie „Breaking Bad“ aus den ersten 6 Treffern).
// Titel ohne IMDb-ID fallen weg (die App arbeitet mit IMDb-IDs). Login-Prüfung wie bei /api/discover.
import { verifyFirebase, tmdb, json, card } from "./discover.js";
import { parse, withoutYear, scoreTitle } from "../_lib/search.js";

// Namen eines Titels in mehreren Sprachen (wie tools/aka.py): Deutsch, Englisch, Türkisch, Original, alternative Titel DE/AT/TR/US/GB
function akaOf(d, kind) {
  const tv = kind === "tv", tr = (d.translations && d.translations.translations) || [], out = [];
  for (const lang of ["de", "en", "tr"]) tr.filter(t => t.iso_639_1 === lang).forEach(t => out.push(((t.data || {})[tv ? "name" : "title"] || "").trim()));
  out.push(d[tv ? "original_name" : "original_title"] || "", d[tv ? "name" : "title"] || "");
  const alts = (d.alternative_titles && (d.alternative_titles[tv ? "results" : "titles"])) || [];
  for (const c of ["DE", "AT", "TR", "US", "GB"]) alts.filter(a => a.iso_3166_1 === c).forEach(a => out.push(a.title || ""));
  const seen = new Set();
  return out.map(x => x.trim()).filter(x => { const k = x.toLowerCase(); return x && !seen.has(k) && seen.add(k); }).slice(0, 10);
}
// IMDb-Vorschläge (ohne Schlüssel, verzeihen Tippfehler): nur Filme und Serien, höchstens 6 IMDb-IDs
async function imdbSuggest(q) {
  const s = q.toLowerCase().trim();
  if (!s) return [];
  try {
    const r = await fetch(`https://v3.sg.media-imdb.com/suggestion/${encodeURIComponent(s[0])}/${encodeURIComponent(s)}.json`, { cf: { cacheTtl: 21600, cacheEverything: true } });
    if (!r.ok) return [];
    const d = await r.json();
    return (d.d || []).filter(x => /^tt\d+$/.test(x.id || "") && /^(movie|tvSeries|tvMiniSeries|tvMovie)$/.test(x.qid || "")).map(x => x.id).slice(0, 6);
  } catch (e) { return []; }
}

const CINEMETA = "https://v3-cinemeta.strem.io/meta/";

async function cinemeta(kind, tt) {
  try {
    const r = await fetch(`${CINEMETA}${kind}/${tt}.json`, { cf: { cacheTtl: 21600, cacheEverything: true } });
    return r.ok ? ((await r.json()).meta || {}) : {};
  } catch (e) { return {}; }
}
// wie tools/seasons.py: nur schon ausgestrahlte Folgen, Staffel 0 (Specials) zählt nicht
function seasonsOf(meta) {
  const now = Date.now(), count = {};
  for (const v of meta.videos || []) {
    const s = v.season;
    if (!Number.isInteger(s) || s < 1) continue;
    if (v.released && Date.parse(v.released) > now) continue;
    count[s] = (count[s] || 0) + 1;
  }
  const max = Math.max(0, ...Object.keys(count).map(Number));
  return Array.from({ length: max }, (_, i) => count[i + 1] || 0);
}

export async function onRequestGet({ request, env }) {
  const local = env.DEV_NO_AUTH === "1" && new URL(request.url).hostname === "localhost"; // nur für `wrangler pages dev` am Mac
  const uid = local ? "dev" : await verifyFirebase((request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "")).catch(() => null);
  if (!uid) return json({ error: "login" }, 401);
  if (!env.TMDB_KEY) return json({ error: "no-key" }, 500);
  const q = (new URL(request.url).searchParams.get("q") || "").trim().slice(0, 120);
  if (q.length < 2) return json({ items: [] });

  const cacheKey = new Request(`https://cache.filmmediathek/lookup?v=3&q=${encodeURIComponent(q.toLowerCase())}`);
  const hit = await caches.default.match(cacheKey);
  if (hit) return json(await hit.json());

  // Jahreszahl („Herr der Ringe 2001“): TMDB kennt kein Jahr in der Suche → ohne Jahr suchen, das Jahr hebt passende Titel hoch.
  // Die volle Anfrage läuft mit, falls die Zahl zum Titel gehört („2001: Odyssee im Weltraum“).
  const p = parse(q), bare = withoutYear(q, p.year);
  const queries = [...new Set([bare, q].filter(x => x.length >= 2))];
  const multi = query => tmdb(env, "/search/multi", { query, language: "de-DE", include_adult: "false", page: 1 })
    .then(r => (r.results || []).filter(x => x.media_type === "movie" || x.media_type === "tv")).catch(() => []);
  const seen = new Set(), hits = [];
  const add = list => list.forEach(r => { const k = r.media_type + r.id; if (!seen.has(k)) { seen.add(k); hits.push(r); } });
  (await Promise.all(queries.map(multi))).forEach(add);

  // vorsortieren nach dem, was die Suchtreffer schon mitbringen (deutscher + Originaltitel, Jahr); TMDB-Reihenfolge bei Gleichstand
  const pre = r => scoreTitle([r.title, r.name, r.original_title, r.original_name], p, (r.release_date || r.first_air_date || "").slice(0, 4));
  const ranked = hits.map((r, i) => ({ r, i, s: pre(r) })).sort((a, b) => b.s - a.s || a.i - b.i).map(x => x.r).slice(0, 8);

  const detail = async (kind, id) => {
    const d = await tmdb(env, `/${kind}/${id}`, { language: "en-US", append_to_response: `external_ids,${kind === "tv" ? "aggregate_credits" : "credits"},translations,videos,alternative_titles` }).catch(() => null);
    const c = d && card(d, kind, null, "lookup", false);
    if (!c) return null;
    const m = await cinemeta(kind === "tv" ? "series" : "movie", c.imdb);
    const out = { ...c, aka: akaOf(d, kind) };
    delete out.wp; delete out.pv; delete out.src; delete out.live;
    if (m.imdbRating) out.rating = m.imdbRating;
    if (kind === "tv") { const s = seasonsOf(m); if (s.length) out.seasons = s; }
    if (!out.poster && m.poster) out.poster = m.poster; // Cinemeta hat manchmal ein Poster, wo TMDB keins hat
    return out;
  };
  let items = (await Promise.all(ranked.map(r => detail(r.media_type, r.id)))).filter(Boolean);
  const score = t => scoreTitle([t.label, t.title, ...(t.aka || [])], p, t.year);

  // Tippfehler („intersteller“, „herr der rnge“): TMDB findet dann nichts Passendes → IMDb-Vorschläge verzeihen Tippfehler,
  // die IMDb-IDs gehen über TMDB /find zurück in dieselben vollständigen Karten
  if (!items.some(t => score(t) > 0)) {
    const ids = await imdbSuggest(bare.length >= 2 ? bare : q);
    const have = new Set(items.map(t => t.imdb));
    const found = await Promise.all(ids.filter(tt => !have.has(tt)).slice(0, 6).map(async tt => {
      const f = await tmdb(env, `/find/${tt}`, { external_source: "imdb_id" }).catch(() => null);
      const r = f && ((f.movie_results || [])[0] ? { kind: "movie", id: f.movie_results[0].id } : (f.tv_results || [])[0] ? { kind: "tv", id: f.tv_results[0].id } : null);
      return r ? detail(r.kind, r.id) : null;
    }));
    items = [...items, ...found.filter(Boolean)];
  }
  // passende Titel nach Punkten (Jahr zählt mit), der Rest in der Reihenfolge von TMDB dahinter
  items = items.map((t, i) => ({ t, i, s: score(t) })).sort((a, b) => b.s - a.s || a.i - b.i).map(x => x.t).slice(0, 6);

  const body = { items };
  await caches.default.put(cacheKey, new Response(JSON.stringify(body), { headers: { "cache-control": "public, max-age=21600" } }));
  return json(body);
}
