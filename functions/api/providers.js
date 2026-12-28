// Cloudflare Pages Function: GET /api/providers?ids=tt1,tt2,… (höchstens 10) [&full=1]
// Wo laufen diese Titel gerade im Abo (Deutschland)? Antwort {tt: [{n: Dienst, l: Logo-Pfad}], …}, höchstens 3 je Titel.
// full=1 (Titelblatt): {tt: {abo: [...], gratis: [...], leihen: [...], kaufen: [...]}} – je höchstens 4 Dienste.
// Für die eigenen Tipps im Swipe-Stapel; TMDB-Karten bringen das schon mit. Login-Prüfung wie bei /api/discover.
import { verifyFirebase, tmdb, json, providersOf, providersFull } from "./discover.js";

export async function onRequestGet({ request, env }) {
  const local = env.DEV_NO_AUTH === "1" && new URL(request.url).hostname === "localhost";
  const uid = local ? "dev" : await verifyFirebase((request.headers.get("authorization") || "").replace(/^Bearer\s+/i, "")).catch(() => null);
  if (!uid) return json({ error: "login" }, 401);
  if (!env.TMDB_KEY) return json({ error: "no-key" }, 500);
  const ids = [...new Set((new URL(request.url).searchParams.get("ids") || "").split(",").filter(id => /^tt\d+$/.test(id)))].slice(0, 10);
  const out = {}, full = new URL(request.url).searchParams.get("full") === "1";
  await Promise.all(ids.map(async tt => {
    const key = new Request("https://cache.filmmediathek/providers/" + (full ? "full/" : "") + tt), hit = await caches.default.match(key);
    if (hit) { out[tt] = await hit.json(); return; }
    try {
      const f = await tmdb(env, `/find/${tt}`, { external_source: "imdb_id" });
      const m = (f.movie_results || [])[0], t = (f.tv_results || [])[0];
      const wp = m || t ? await tmdb(env, `/${m ? "movie" : "tv"}/${(m || t).id}/watch/providers`) : null;
      out[tt] = full ? providersFull(wp) : providersOf(wp);
      await caches.default.put(key, new Response(JSON.stringify(out[tt]), { headers: { "cache-control": "public, max-age=86400" } }));
    } catch (e) { out[tt] = null; }
  }));
  return json(out);
}
