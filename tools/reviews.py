"""Kritiken für die aktuellen Kino- und Streaming-Titel: data/reviews.json {tt: [{"k": "plus"|"minus", "t": Deutsch, "tr": Türkisch}]}.

Die App zeigt höchstens 2 Zeilen (Lob/Kritik) im Titelblatt neben der Wertung. Geschrieben werden sie von Claude,
NUR aus dem Text der Rezeptions-Abschnitte der Wikipedia (en/de/tr) – keine Daten erfinden.

  python3 -I tools/reviews.py todo         # -> data/.reviews-todo.json: aktuelle Kino-/Streaming-Titel ohne Kritik,
                                           #    mit Wikipedia-Artikeln (en/de/tr); Anzahl auf stdout
  python3 -I tools/reviews.py merge DATEI  # DATEI = {tt: [ {k, t, tr}, … ] | null}; null = keine Rezeption gefunden
                                           #    (wird 7 Tage nicht erneut vorgeschlagen, data/.reviews-skip.json)
  python3 -I tools/reviews.py check

Die Listen entsprechen denen der App (functions/api/discover.js): Kino = deutsche Kinostarts der letzten 7 bis
nächsten 2 Wochen, Streaming-Hits = Abo-Titel der großen Dienste in Deutschland aus diesem und den 2 Jahren davor,
je Liste die erste Seite (Filme und Serien). TMDB-Schlüssel: ~/.config/filmmediathek/tmdb.key (nie ins Repo).
"""
import datetime, json, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
OUT = D / "reviews.json"
SKIP = D / ".reviews-skip.json"
TODO = D / ".reviews-todo.json"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
STREAM_PROVIDERS = "8|9|337|350|531|30|2750|304|421|178|2412|1899"  # wie in functions/api/discover.js
PAGES = 1  # wie die erste Seite der App-Listen (Start zeigt 12, „Alle“ beginnt mit 20)
SKIP_DAYS = 7


def load(p, default):
    try:
        return json.loads(Path(p).read_text())
    except FileNotFoundError:
        return default


def get(url):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3 + attempt * 4)


def tmdb(path, **params):
    key = (Path.home() / ".config" / "filmmediathek" / "tmdb.key").read_text().strip()
    return get(f"https://api.themoviedb.org/3{path}?" + urllib.parse.urlencode({**params, "api_key": key}))


def current_titles():
    today = datetime.date.today()
    day = lambda n: (today + datetime.timedelta(days=n)).isoformat()
    lists = []
    for page in range(1, PAGES + 1):
        lists.append(("movie", tmdb("/discover/movie", region="DE", with_release_type="3|2", **{"release_date.gte": day(-49), "release_date.lte": day(14)},
                                    sort_by="popularity.desc", include_adult="false", page=page)))
        for kind, dk in (("movie", "primary_release_date"), ("tv", "first_air_date")):
            lists.append((kind, tmdb(f"/discover/{kind}", watch_region="DE", with_watch_providers=STREAM_PROVIDERS, with_watch_monetization_types="flatrate",
                                     sort_by="popularity.desc", include_adult="false", page=page, **{"vote_count.gte": 40, f"{dk}.gte": f"{today.year - 2}-01-01"})))
    out, seen = [], set()
    for kind, res in lists:
        for r in res.get("results", []):
            if (kind, r["id"]) in seen:
                continue
            seen.add((kind, r["id"]))
            ext = tmdb(f"/{kind}/{r['id']}/external_ids")
            tt = ext.get("imdb_id")
            if tt and tt.startswith("tt"):
                out.append({"tt": tt, "title": r.get("title") or r.get("name"), "year": (r.get("release_date") or r.get("first_air_date") or "")[:4],
                            "type": "series" if kind == "tv" else "movie"})
            time.sleep(0.05)
    return out


def wiki_links(tts):
    links = {}
    for i in range(0, len(tts), 40):
        vals = " ".join(f'"{t}"' for t in tts[i:i + 40])
        q = f"""SELECT ?tt ?lang ?name WHERE {{ VALUES ?tt {{ {vals} }} ?f wdt:P345 ?tt .
  ?a schema:about ?f ; schema:isPartOf ?wiki ; schema:name ?name . VALUES (?wiki ?lang) {{ (<https://en.wikipedia.org/> "en") (<https://de.wikipedia.org/> "de") (<https://tr.wikipedia.org/> "tr") }} }}"""
        for b in get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]:
            links.setdefault(b["tt"]["value"], {})[b["lang"]["value"]] = f"https://{b['lang']['value']}.wikipedia.org/wiki/" + urllib.parse.quote(b["name"]["value"].replace(" ", "_"))
        time.sleep(1)
    return links


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    have, skip = load(OUT, {}), load(SKIP, {})
    today = datetime.date.today()
    if cmd == "todo":
        fresh = lambda tt: tt in skip and (today - datetime.date.fromisoformat(skip[tt])).days < SKIP_DAYS
        todo = [t for t in current_titles() if t["tt"] not in have and not fresh(t["tt"])]
        links = wiki_links([t["tt"] for t in todo])
        for t in todo:
            t["wiki"] = links.get(t["tt"], {})
        TODO.write_text(json.dumps(todo, ensure_ascii=False, indent=1))
        print(f"{len(todo)} Titel ohne Kritik ({sum(1 for t in todo if t['wiki'])} mit Wikipedia-Artikel) -> data/.reviews-todo.json")
    elif cmd == "merge":
        new, added, skipped = load(sys.argv[2], {}), 0, 0
        for tt, lines in new.items():
            if lines:
                ok = [l for l in lines if l.get("k") in ("plus", "minus") and l.get("t") and l.get("tr")][:2]
                if ok and tt not in have:
                    have[tt] = ok
                    added += 1
            else:
                skip[tt] = today.isoformat()
                skipped += 1
        OUT.write_text(json.dumps(have, ensure_ascii=False, indent=1) + "\n")
        SKIP.write_text(json.dumps(dict(sorted(skip.items())), ensure_ascii=False, indent=1) + "\n")
        print(f"{added} Kritiken ergänzt, {skipped} ohne Rezeption vermerkt, {len(have)} Titel in data/reviews.json")
    else:
        print(f"{len(have)} Titel mit Kritik, {len(skip)} ohne Rezeption vermerkt")


if __name__ == "__main__":
    main()
