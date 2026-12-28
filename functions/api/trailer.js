// Cloudflare Pages Function: GET /api/trailer?id=tt…&lang=tr
// Trailer in einer Sprache von TMDB (YouTube-Schlüssel), z. B. der türkische Trailer für Person 2.
// Antwort {key: "YouTube-ID"} oder {key: null}, wenn es keinen gibt. Login-Prüfung wie bei /api/discover.
import { verifyFirebase, tmdb, json } from "./discover.js";

export async function onRequestGet({ request, env }) {
  const local = env.DEV_NO_AUTH === "1" && new URL(request.url).hostname === "localhost";
  const uid = local ? "dev" : await verifyFirebase((request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "")).catch(() => null);
  if (!uid) return json({ error: "login" }, 401);
  if (!env.TMDB_KEY) return json({ error: "no-key" }, 500);
  const q = new URL(request.url).searchParams, tt = q.get("id") || "", lang = q.get("lang") || "tr";
  if (!/^tt\d+$/.test(tt) || !/^[a-z]{2}$/.test(lang)) return json({ error: "id" }, 400);
  const key = new Request(`https://cache.filmmediathek/trailer/${lang}/${tt}`), hit = await caches.default.match(key);
  if (hit) return json(await hit.json());
  let out = { key: null };
  try {
    const f = await tmdb(env, `/find/${tt}`, { external_source: "imdb_id" });
    const m = (f.movie_results || [])[0], t = (f.tv_results || [])[0];
    if (m || t) {
      const v = await tmdb(env, `/${m ? "movie" : "tv"}/${(m || t).id}/videos`, { language: lang, include_video_language: lang });
      const yt = (v.results || []).filter(x => x.site === "YouTube" && x.iso_639_1 === lang);
      const pick = yt.find(x => x.type === "Trailer" && x.official) || yt.find(x => x.type === "Trailer") || yt.find(x => x.type === "Teaser");
      out = { key: pick ? pick.key : null };
    }
  } catch (e) { return json({ key: null }); } // nicht zwischenspeichern, beim nächsten Öffnen neu versuchen
  await caches.default.put(key, new Response(JSON.stringify(out), { headers: { "cache-control": "public, max-age=604800" } }));
  return json(out);
}
