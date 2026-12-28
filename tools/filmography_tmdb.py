"""Filmografie je Person aus TMDB → data/filmography.json (ersetzt tools/filmography.py / Wikidata).

Ausgabe {"t": {key: [titel, jahr, poster]}, "p": {nm: [anzahl, [[key, "d" oder ""], …]]}}
- Nur Filme und Serien. Weg fallen Talkshows, Nachrichten, Reality, Dokus (TMDB-Genres 10767, 10763,
  10764, 99) und alle Auftritte als man selbst (Rolle „Self“, „Himself“, „Kendisi“, Moderation, Gast …).
  Ebenso Serien ohne Genre und ohne Rollenname (meist Talk- oder Preisshows) und Rollen mit dem eigenen
  Namen, Preisverleihungen und reine Konzertfilme. Regie zählt mit ("d"), sonst nur Schauspiel.
- anzahl = alle so gefilterten Titel mit Datum (Zahl oben in der Personen-Karte),
  Liste = die neuesten 30, jeweils mit TMDB-Posterpfad (App lädt image.tmdb.org/t/p/w154<poster>).
- key = IMDb-tt, wenn der Titel bei euch (data/live-titles.json) oder als Tipp (people.json) vorkommt –
  Zuordnung per TMDB /find, gemerkt in data/.tmdb-ids.json –, sonst "m<id>" (Film) bzw. "s<id>" (Serie).
- Titel: bei türkischen Produktionen der Originaltitel, sonst der deutsche TMDB-Titel.
- Rohdaten je Person in data/.tmdb-credits.json (nicht im Repo). Neu geholt wird, was fehlt oder älter
  als 30 Tage ist; --refresh holt alle neu. Ein Lauf über alle ~410 Personen dauert wenige Minuten.
- Personen ohne TMDB-Treffer behalten die Wikidata-Liste aus data/filmography-wd.json (Stand 2026-11-16).

Schlüssel: Umgebungsvariable TMDB_API_KEY oder ~/.config/filmmediathek/tmdb.key (nie ins Repo/die App).
Aufruf: python3 -I tools/filmography_tmdb.py [--refresh]
"""
import json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
SHOW = 30          # so viele neueste Titel zeigt die App
MAX_AGE = 30       # Tage, danach wird eine Person neu geholt
SKIP_GENRES = {99, 10763, 10764, 10767}  # Doku, News, Reality, Talk
SHOWS = re.compile(r"ödülleri|ödül töreni|\bawards?\b|halftime show|\bgala\b", re.I)  # Preisverleihungen, Auftritte
SELF = re.compile(r"^\W*(self|himself|herself|themselves|kendisi|kendi|host|co-host|guest|presenter|narrator|"
                  r"judge|contestant|interviewee|sunucu|konuk|jüri|anlatıcı)\b|\bself\b|archive footage", re.I)


def fold(s):
    s = str(s or "").replace("ı", "i").replace("İ", "I")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def tmdb_key():
    k = os.environ.get("TMDB_API_KEY")
    p = Path.home() / ".config" / "filmmediathek" / "tmdb.key"
    if not k and p.exists():
        k = p.read_text().strip()
    if not k:
        sys.exit("Kein TMDB-Schlüssel (TMDB_API_KEY oder ~/.config/filmmediathek/tmdb.key)")
    return k


KEY = None


def api(path, **q):
    bearer = KEY.startswith("eyJ")
    if not bearer:
        q["api_key"] = KEY
    url = f"https://api.themoviedb.org/3{path}?" + urllib.parse.urlencode(q)
    req = urllib.request.Request(url, headers={**UA, **({"Authorization": f"Bearer {KEY}"} if bearer else {})})
    for attempt in range(5):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < 4:
                time.sleep(2 + attempt * 4)
                continue
            raise
        except Exception:
            if attempt == 4:
                raise
            time.sleep(3)


def credits(nm):
    """Gefilterte Filme/Serien einer Person: [[tmdbkey, titel, jahr, poster, "d"|""], …] oder None (nicht bei TMDB)."""
    found = (api(f"/find/{nm}", external_source="imdb_id") or {}).get("person_results") or []
    if not found:
        return None
    c = api(f"/person/{found[0]['id']}/combined_credits", language="de-DE") or {}
    me = fold(found[0].get("name"))
    acted, directed, meta = set(), set(), {}
    for kind, rows in (("cast", c.get("cast") or []), ("crew", c.get("crew") or [])):
        for x in rows:
            mt = x.get("media_type")
            gen = set(x.get("genre_ids") or [])
            if mt not in ("movie", "tv") or SKIP_GENRES & gen or gen == {10402}:  # 10402 allein = Konzert
                continue
            if SHOWS.search(x.get("title") or x.get("name") or x.get("original_title") or x.get("original_name") or ""):
                continue
            role = x.get("character") or ""
            if kind == "cast" and (SELF.search(role) or (me and fold(role) == me)):  # spielt sich selbst
                continue
            if kind == "cast" and mt == "tv" and not role.strip() and not x.get("genre_ids"):  # meist Talk-/Preisshow
                continue
            if kind == "crew" and x.get("job") != "Director":
                continue
            k = ("m" if mt == "movie" else "s") + str(x["id"])
            (acted if kind == "cast" else directed).add(k)
            tr = x.get("original_language") == "tr"
            title = (x.get("original_title") or x.get("original_name")) if tr else (x.get("title") or x.get("name"))
            day = x.get("release_date") or x.get("first_air_date") or ""
            meta[k] = [title or x.get("original_title") or x.get("original_name") or "", day, x.get("poster_path") or ""]
    out = [[k, t, day, p, "" if k in acted else "d"] for k, (t, day, p) in meta.items() if day]
    return sorted(out, key=lambda r: r[2], reverse=True)


def map_ids(ids):
    """tt der Bibliothek und Tipps → TMDB-Schlüssel ("m…"/"s…"), gemerkt in data/.tmdb-ids.json."""
    lib = json.loads((D / "live-titles.json").read_text())
    lib = lib if isinstance(lib, list) else list(lib.values())
    people = json.loads((D / "people.json").read_text())
    tts = {t.get("imdb") for t in lib} | {r.get("imdb") for p in people.values() for r in p.get("recs") or []}
    todo = sorted(t for t in tts if t and t.startswith("tt") and t not in ids)

    def one(tt):
        r = api(f"/find/{tt}", external_source="imdb_id") or {}
        m, s = r.get("movie_results") or [], r.get("tv_results") or []
        return tt, f"m{m[0]['id']}" if m else f"s{s[0]['id']}" if s else None

    with ThreadPoolExecutor(6) as ex:
        for tt, k in ex.map(one, todo):
            ids[tt] = k
    print(len(todo), "Titel der Bibliothek/Tipps neu zugeordnet", flush=True)
    return ids


def main():
    global KEY
    KEY = tmdb_key()
    faces = json.loads((D / "faces.json").read_text())
    people = json.loads((D / "people.json").read_text())
    nms = sorted({v["nm"] for v in faces.values() if v.get("nm")} | {v["nm"] for v in people.values()})
    cache_p, ids_p = D / ".tmdb-credits.json", D / ".tmdb-ids.json"
    cache = json.loads(cache_p.read_text()) if cache_p.exists() else {}
    old = (date.today() - timedelta(days=MAX_AGE)).isoformat()
    todo = [n for n in nms if "--refresh" in sys.argv or n not in cache or cache[n]["at"] < old]
    print(len(nms), "Personen,", len(todo), "von TMDB zu holen", flush=True)

    def one(nm):
        try:
            return nm, credits(nm)
        except Exception as ex:
            print("übersprungen:", nm, ex, flush=True)
            return nm, False

    today = date.today().isoformat()
    with ThreadPoolExecutor(6) as ex:
        for i, (nm, items) in enumerate(ex.map(one, todo), 1):
            if items is not False:
                cache[nm] = {"at": today, "items": items}
            if i % 50 == 0:
                print(f"{i}/{len(todo)}", flush=True)
    cache_p.write_text(json.dumps(cache, ensure_ascii=False, separators=(",", ":")))

    ids = map_ids(json.loads(ids_p.read_text()) if ids_p.exists() else {})
    ids_p.write_text(json.dumps(dict(sorted(ids.items())), indent=0))
    to_tt = {k: tt for tt, k in ids.items() if k}

    wd_p = D / "filmography-wd.json"
    wd = json.loads(wd_p.read_text()) if wd_p.exists() else {}
    T, P, fallback = {}, {}, 0
    for nm in nms:
        items = (cache.get(nm) or {}).get("items")
        if items is None:  # nicht bei TMDB: Wikidata-Liste behalten
            rows = wd.get(nm) or []
            if rows:
                fallback += 1
                for tt, title, y, flag in rows[:SHOW]:
                    T.setdefault(tt, [title, y, ""])
                P[nm] = [len(rows), [[tt, flag] for tt, *_ in rows[:SHOW]]]
            continue
        if not items:
            continue
        lst = []
        for k, title, day, poster, flag in items[:SHOW]:
            key = to_tt.get(k, k)
            T.setdefault(key, [title, int(day[:4]), poster])
            lst.append([key, flag])
        P[nm] = [len(items), lst]
    out = D / "filmography.json"
    out.write_text(json.dumps({"t": T, "p": P}, ensure_ascii=False, separators=(",", ":")))
    print(f"{len(P)} Personen mit Filmografie ({fallback} aus Wikidata), {len(T)} Titel, "
          f"{out.stat().st_size // 1024} KB", flush=True)


if __name__ == "__main__":
    main()
