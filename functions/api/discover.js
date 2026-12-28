// Cloudflare Pages Function: GET /api/discover – neue Swipe-Karten live von TMDB.
//
// Nur für Person 1 und Person 2: verlangt das Firebase-Login-Token (Authorization: Bearer …) und prüft es selbst
// (Signatur mit Googles öffentlichen Schlüsseln, Projekt, Ablauf, Nutzer-ID). Der TMDB-Schlüssel liegt als
// Cloudflare-Secret TMDB_KEY auf dem Server und erreicht nie den Browser.
//
// Parameter: src=pop|kino|bald|stream|trend, type=movie|series, page=1…, from=JJJJ, to=JJJJ, mood=<MOODS-id aus app/index.html>
//   pop    beliebt und gut bewertet (TMDB discover); ohne from/to nur die letzten 12 Jahre
//   kino   läuft gerade in deutschen Kinos (Start in den letzten 7 Wochen bis in 2 Wochen), nur Filme
//   bald   startet bald in deutschen Kinos (in 15 Tagen bis 4 Monaten), nur Filme
//   kino/bald bringen start = deutscher Kinostart (JJJJ-MM-TT) mit
//   stream Streaming-Hits: beliebt im Abo bei den großen Diensten in Deutschland, ohne Jahresfilter dieses und die 2 Jahre davor;
//          prov=8|9 grenzt auf bestimmte Dienste ein
//   trend  diese Woche angesagt (TMDB trending); Jahr/Genre filtert die App selbst
// Antwort:   {items: [{id: tt…, imdb, title, label?, year, type, genres, runtime, cast, director, country,
//             plot, plotDe, plotTr, poster, trailer, tmdbRating, wp: [{n, l}], pv: [Anbieter-IDs], src, live: 1,
//             faces?: {Name: Porträt-URL}, start?/fsk? nur bei kino/bald}], page, pages}
//   wp = wo es gerade im Abo läuft (Deutschland, höchstens 3, mit Logo-Pfad von TMDB)
// Titel ohne IMDb-ID oder ohne Poster fallen weg (die App arbeitet mit IMDb-IDs).

import { PROJECT, UIDS } from "../_lib/config.js"; // erzeugt tools/build.py aus config.json
const USERS = new Set(UIDS); // wie firestore.rules
const JWKS_URL = "https://www.googleapis.com/service_accounts/v1/jwk/securetoken@system.gserviceaccount.com";
const TMDB = "https://api.themoviedb.org/3";
const IMG = "https://image.tmdb.org/t/p/w500";
const REGION = "DE";
// TMDB-Anbieter in DE: Netflix 8, Prime Video 9, Disney+ 337, Apple TV 350, Paramount+ 531, WOW 30, RTL+ 2750,
// Joyn 304 / Joyn Plus 421, MagentaTV 178 / Magenta TV+ 2412, HBO Max 1899 (dieselbe Liste steht als SERVICES in der App)
const STREAM_PROVIDERS = "8|9|337|350|531|30|2750|304|421|178|2412|1899";

// TMDB-Genre-ID → Genre-Name wie bei IMDb/Cinemeta (danach filtert die App)
const GENRE = { 28: ["Action"], 12: ["Adventure"], 16: ["Animation"], 35: ["Comedy"], 80: ["Crime"], 99: ["Documentary"], 18: ["Drama"],
  10751: ["Family"], 14: ["Fantasy"], 36: ["History"], 27: ["Horror"], 10402: ["Music"], 9648: ["Mystery"], 10749: ["Romance"],
  878: ["Sci-Fi"], 53: ["Thriller"], 10752: ["War"], 37: ["Western"], 10759: ["Action", "Adventure"], 10765: ["Sci-Fi", "Fantasy"],
  10768: ["War"], 10762: ["Family"] };
// Genre-Filter der App → TMDB discover (movie / tv). null = gibt es bei TMDB für diese Art nicht → leere Liste
const MOOD = {
  action: { movie: { with_genres: "28" }, tv: { with_genres: "10759" } },
  abenteuer: { movie: { with_genres: "12" }, tv: { with_genres: "10759" } },
  komoedie: { movie: { with_genres: "35" }, tv: { with_genres: "35" } },
  drama: { movie: { with_genres: "18" }, tv: { with_genres: "18" } },
  krimi: { movie: { with_genres: "80" }, tv: { with_genres: "80" } },
  thriller: { movie: { with_genres: "53" }, tv: { with_genres: "9648|80" }, tag: "Thriller" },
  mystery: { movie: { with_genres: "9648" }, tv: { with_genres: "9648" } },
  horror: { movie: { with_genres: "27" }, tv: null },
  scifi: { movie: { with_genres: "878" }, tv: { with_genres: "10765" } },
  fantasy: { movie: { with_genres: "14" }, tv: { with_genres: "10765" } },
  romantik: { movie: { with_genres: "10749" }, tv: null },
  biografie: { movie: { with_keywords: "5565" }, tv: null, tag: "Biography" }, // TMDB hat kein Genre „Biografie“, nur das Stichwort
  geschichte: { movie: { with_genres: "36|10752|37" }, tv: { with_genres: "10768|37" } },
  familie: { movie: { with_genres: "16|10751" }, tv: { with_genres: "16|10751" } },
};

const json = (body, status = 200, extra = {}) => new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store", ...extra } });
const b64url = s => Uint8Array.from(atob(s.replace(/-/g, "+").replace(/_/g, "/").padEnd(Math.ceil(s.length / 4) * 4, "=")), c => c.charCodeAt(0));

let jwks = { keys: null, until: 0 };
async function verifyFirebase(token) {
  const parts = (token || "").split(".");
  if (parts.length !== 3) return null;
  const head = JSON.parse(new TextDecoder().decode(b64url(parts[0])));
  const body = JSON.parse(new TextDecoder().decode(b64url(parts[1])));
  if (head.alg !== "RS256") return null;
  if (!jwks.keys || Date.now() > jwks.until) {
    const r = await fetch(JWKS_URL, { cf: { cacheTtl: 3600 } });
    jwks = { keys: (await r.json()).keys, until: Date.now() + 3600e3 };
  }
  const jwk = jwks.keys.find(k => k.kid === head.kid);
  if (!jwk) return null;
  const key = await crypto.subtle.importKey("jwk", jwk, { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" }, false, ["verify"]);
  const ok = await crypto.subtle.verify("RSASSA-PKCS1-v1_5", key, b64url(parts[2]), new TextEncoder().encode(parts[0] + "." + parts[1]));
  const now = Date.now() / 1000;
  if (!ok || body.aud !== PROJECT || body.iss !== "https://securetoken.google.com/" + PROJECT || !(body.exp > now) || !(body.iat < now + 300)) return null;
  return USERS.has(body.sub) ? body.sub : null;
}

export { verifyFirebase, tmdb, json, providersOf, providersFull, card };
// nur die eigentlichen Dienste: „… Amazon Channel“, „… Apple TV channel“, „… with Ads“ sind Varianten desselben Angebots
const providersOf = wp => { const all = (((wp && wp.results && wp.results[REGION]) || {}).flatrate || []).sort((a, b) => (a.display_priority || 99) - (b.display_priority || 99));
  const main = all.filter(p => !/channel|with ads|standard with/i.test(p.provider_name));
  return (main.length ? main : all.slice(0, 1)).slice(0, 3).map(p => ({ n: p.provider_name, l: p.logo_path })); };
// for the title sheet: what is included in a subscription, what can be rented or bought, what is free with ads (Germany)
const providersFull = wp => {
  const r = (wp && wp.results && wp.results[REGION]) || {};
  const pick = list => { const seen = new Set(); return (list || []).sort((a, b) => (a.display_priority || 99) - (b.display_priority || 99))
    .filter(p => !/channel|with ads|standard with/i.test(p.provider_name) && !seen.has(p.provider_id) && seen.add(p.provider_id))
    .slice(0, 4).map(p => ({ n: p.provider_name, l: p.logo_path })); };
  return { abo: pick(r.flatrate), gratis: pick([...(r.free || []), ...(r.ads || [])]), leihen: pick(r.rent), kaufen: pick(r.buy) };
};
async function tmdb(env, path, params = {}) {
  const u = new URL(TMDB + path);
  Object.entries({ ...params, api_key: env.TMDB_KEY }).forEach(([k, v]) => v != null && u.searchParams.set(k, v));
  const r = await fetch(u, { cf: { cacheTtl: 21600, cacheEverything: true } });
  if (!r.ok) throw new Error("TMDB " + r.status + " " + path);
  return r.json();
}

const FACE = "https://image.tmdb.org/t/p/w185";
// FSK der deutschen Kinofassung ("0", "6", "12", "16", "18"), sonst null
const fskOf = d => { const de = (((d.release_dates || {}).results || []).find(r => r.iso_3166_1 === REGION) || {}).release_dates || [];
  const c = (de.find(r => (r.type === 3 || r.type === 2) && r.certification) || de.find(r => r.certification) || {}).certification;
  return /^(0|6|12|16|18)$/.test(c || "") ? c : null; };
// deutscher Kinostart (Kino oder limitiert), sonst null
const kinoStart = d => { const de = (((d.release_dates || {}).results || []).find(r => r.iso_3166_1 === REGION) || {}).release_dates || [];
  const ds = de.filter(r => r.type === 3 || r.type === 2).map(r => (r.release_date || "").slice(0, 10)).filter(Boolean).sort();
  return ds[0] || null; };
function card(d, kind, tag, src, needPoster = true) { // needPoster = false: /api/lookup nimmt auch Titel ohne TMDB-Poster (der Nachtlauf holt eins)
  const tv = kind === "tv", imdb = d.external_ids && d.external_ids.imdb_id;
  if (!imdb || !/^tt\d+$/.test(imdb) || (needPoster && !d.poster_path)) return null;
  const date = tv ? d.first_air_date : d.release_date, year = date ? +date.slice(0, 4) : null;
  const tr = (d.translations && d.translations.translations) || [];
  const over = lang => { const t = tr.find(x => x.iso_639_1 === lang && x.data && x.data.overview); return t ? t.data.overview.trim() : null; };
  const genres = [...new Set([...(d.genres || []).flatMap(g => GENRE[g.id] || []), ...(tag ? [tag] : [])])];
  const credits = tv ? d.aggregate_credits : d.credits;
  const castL = ((credits && credits.cast) || []).slice(0, 4), dirL = tv ? (d.created_by || []).slice(0, 2) : ((credits && credits.crew) || []).filter(c => c.job === "Director").slice(0, 2);
  const cast = castL.map(c => c.name), director = dirL.map(c => c.name);
  const faces = Object.fromEntries([...castL, ...dirL].filter(c => c.profile_path).map(c => [c.name, FACE + c.profile_path])); // Porträts für das Titelblatt (Stammgesichter haben eigene)
  const run = tv ? (d.episode_run_time || [])[0] : d.runtime;
  const vids = ((d.videos && d.videos.results) || []).filter(v => v.site === "YouTube");
  const trailer = (vids.find(v => v.type === "Trailer" && v.official) || vids.find(v => v.type === "Trailer") || {}).key || null;
  const title = (tv ? d.name : d.title) || "", orig = tv ? d.original_name : d.original_title;
  return {
    id: imdb, imdb, title, ...(d.original_language === "tr" && orig && orig !== title ? { label: orig } : {}), // türkische Titel heißen türkisch
    year, type: tv ? "series" : "movie", genres, runtime: run ? run + " min" : null, cast, director,
    country: (d.production_countries || d.origin_country || []).map(c => (typeof c === "string" ? c : c.name)).join(", ") || null,
    plot: (d.overview || "").trim() || over("en"), plotDe: over("de"), plotTr: over("tr"),
    poster: d.poster_path ? IMG + d.poster_path : null, trailer, tmdbRating: d.vote_average ? Math.round(d.vote_average * 10) / 10 : null,
    ...(src === "kino" || src === "bald" ? { start: kinoStart(d) || d.release_date || null, fsk: fskOf(d) } : {}), ...(Object.keys(faces).length ? { faces } : {}),
    wp: providersOf(d["watch/providers"]), pv: ((((d["watch/providers"] || {}).results || {})[REGION] || {}).flatrate || []).map(p => p.provider_id), src, live: 1,
  };
}

export async function onRequestGet({ request, env }) {
  const local = env.DEV_NO_AUTH === "1" && new URL(request.url).hostname === "localhost"; // nur für `wrangler pages dev` am Mac
  const uid = local ? "dev" : await verifyFirebase((request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "")).catch(() => null);
  if (!uid) return json({ error: "login" }, 401);
  if (!env.TMDB_KEY) return json({ error: "no-key" }, 500);
  const q = new URL(request.url).searchParams;
  const src = ["kino", "bald", "stream", "trend"].includes(q.get("src")) ? q.get("src") : "pop";
  const kind = src === "kino" || src === "bald" ? "movie" : q.get("type") === "series" ? "tv" : "movie", page = Math.min(Math.max(+q.get("page") || 1, 1), 500);
  const from = +q.get("from") || null, to = +q.get("to") || null, mood = MOOD[q.get("mood") || ""];
  const prov = /^\d+(\|\d+){0,15}$/.test(q.get("prov") || "") ? q.get("prov") : null;
  if (mood && mood[kind] === null && src !== "trend") return json({ items: [], page, pages: 0 });

  // geteilter Zwischenspeicher (öffentliche Daten, ohne Token im Schlüssel): 6 Stunden
  const cacheKey = new Request(`https://cache.filmmediathek/discover?v=6&s=${src}&k=${kind}&p=${page}&pv=${prov || ""}&f=${from || ""}&t=${to || ""}&m=${q.get("mood") || ""}`);
  const hit = await caches.default.match(cacheKey);
  if (hit) return json(await hit.json());

  const day = n => new Date(Date.now() + n * 864e5).toISOString().slice(0, 10), year = new Date().getUTCFullYear();
  const dk = kind === "tv" ? "first_air_date" : "primary_release_date";
  const range = (lo, hi) => ({ ...(lo ? { [dk + ".gte"]: lo } : {}), ...(hi ? { [dk + ".lte"]: hi } : {}) });
  const years = range(from && from + "-01-01", to && to + "-12-31");
  const genre = mood && mood[kind] ? mood[kind] : {};
  let list;
  if (src === "trend") list = await tmdb(env, `/trending/${kind}/week`, { language: "en-US", page });
  else if (src === "kino") list = await tmdb(env, "/discover/movie", { region: REGION, with_release_type: "3|2", "release_date.gte": day(-49), "release_date.lte": day(14),
    sort_by: "popularity.desc", include_adult: "false", language: "en-US", page, ...years, ...genre });
  else if (src === "bald") list = await tmdb(env, "/discover/movie", { region: REGION, with_release_type: "3|2", "release_date.gte": day(15), "release_date.lte": day(120),
    sort_by: "popularity.desc", include_adult: "false", language: "en-US", page, ...genre });
  else if (src === "stream") list = await tmdb(env, "/discover/" + kind, { watch_region: REGION, with_watch_providers: prov || STREAM_PROVIDERS, with_watch_monetization_types: "flatrate",
    sort_by: "popularity.desc", "vote_count.gte": 40, include_adult: "false", language: "en-US", page, ...(from || to ? years : range((year - 2) + "-01-01", null)), ...genre }); // wie STREAM_YEARS in der App
  else list = await tmdb(env, "/discover/" + kind, { sort_by: "popularity.desc", "vote_count.gte": kind === "tv" ? 150 : 300, "vote_average.gte": 6.3, include_adult: "false", language: "en-US", page,
    ...(from || to ? years : range((year - 12) + "-01-01", null)), ...genre }); // ohne Jahresfilter nur die letzten 12 Jahre: das Duell soll modern wirken

  const details = await Promise.all((list.results || []).slice(0, 20).map(r =>
    tmdb(env, `/${kind}/${r.id}`, { language: "en-US", append_to_response: `external_ids,${kind === "tv" ? "aggregate_credits" : "credits"},translations,videos,watch/providers${src === "kino" || src === "bald" ? ",release_dates" : ""}` }).catch(() => null)));
  const out = { items: details.filter(Boolean).map(d => card(d, kind, mood && mood.tag, src)).filter(Boolean), page, pages: Math.min(list.total_pages || 0, 500) };
  await caches.default.put(cacheKey, new Response(JSON.stringify(out), { headers: { "cache-control": "public, max-age=21600" } }));
  return json(out);
}
