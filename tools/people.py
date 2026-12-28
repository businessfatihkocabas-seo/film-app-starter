"""Holt für eure wiederkehrenden Schauspieler/Regisseure Foto + Filmografie-Empfehlungen.

Quellen (ohne Schlüssel):
  - IMDb-Suche   -> nm-ID + Foto
  - Wikidata     -> Filme/Serien der Person (Besetzung P161, Regie P57) mit IMDb-ID, Bekanntheit = Anzahl Wikipedia-Sprachen
  - Cinemeta     -> IMDb-Rating, Jahr, Genres, Laufzeit, Plot, Trailer
Nur Titel, die weder auf der Watchlist noch gesehen sind, werden Empfehlungen.

Aufruf: python3 -I tools/people.py  (schreibt data/people.json, people/<nm>.jpg, posters/<tt>.jpg)
"""
import collections, json, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
MIN_SEEN = 2          # Person taucht in mind. 2 gesehenen Titeln auf
CANDIDATES = 14       # bekannteste Titel je Person, die bei Cinemeta nachgeschlagen werden
RECS = 6              # Empfehlungen je Person


def get(url, binary=False, data=None):
    req = urllib.request.Request(url, headers=UA, data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        raw = r.read()
    return raw if binary else json.loads(raw)


def slug(q):
    s = unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def find_person(name, known_title_ids):
    hits = get(f"https://v2.sg.media-imdb.com/suggestion/{slug(name)[0]}/{urllib.parse.quote(slug(name))}.json").get("d", [])
    people = [h for h in hits if h.get("id", "").startswith("nm")]
    return people[0] if people else None


def filmography(nm):
    q = f"""SELECT ?imdb ?type (MAX(?links) AS ?pop) WHERE {{
      ?p wdt:P345 "{nm}" .
      {{ ?item wdt:P161 ?p }} UNION {{ ?item wdt:P57 ?p }}
      ?item wdt:P345 ?imdb ; wdt:P31 ?type ; wikibase:sitelinks ?links .
      VALUES ?type {{ wd:Q11424 wd:Q5398426 wd:Q1259759 }}
    }} GROUP BY ?imdb ?type ORDER BY DESC(?pop) LIMIT {CANDIDATES * 2}"""
    url = "https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q)
    rows = get(url)["results"]["bindings"]
    out = []
    for r in rows:
        kind = "movie" if r["type"]["value"].endswith("Q11424") else "series"
        out.append((r["imdb"]["value"], kind, int(r["pop"]["value"])))
    return out


def fold(s):
    s = unicodedata.normalize("NFD", str(s or "").lower())
    return "".join(c for c in s if unicodedata.category(c) != "Mn").replace("ı", "i")


def main():
    # library: live DB dump (data/live-titles.json) if there, else the seed list
    live = ROOT / "data" / "live-titles.json"
    titles = json.loads((live if live.exists() else ROOT / "data" / "titles.json").read_text())
    ours = {t.get("imdb") for t in titles}
    seen = [t for t in titles if t["status"] == "seen"]
    # full cast from Wikidata (tools/castall.py), so supporting roles count too
    ca_path = ROOT / "data" / "castall.json"
    castall = json.loads(ca_path.read_text()) if ca_path.exists() else {}
    total, lead, show, roles_of = collections.Counter(), collections.Counter(), {}, {}
    for t in seen:
        x = castall.get(t.get("imdb")) or {}
        leads = {fold(n) for n in (t.get("cast") or []) + (t.get("director") or [])}
        names = {}
        for k in ("cast", "director"):
            for n in (t.get(k) or []) + (x.get(k) or []):
                names.setdefault(fold(n), n)
                roles_of.setdefault(fold(n), set()).add("Regie" if k == "director" else "Schauspiel")
        for f, n in names.items():
            total[f] += 1
            if f in leads:
                lead[f] += 1
                show[f] = n  # Cinemeta spelling, like the titles
            show.setdefault(f, n)
    # regular = in 3+ seen titles, or in 2+ and at least once in a lead role (keeps out bit parts from long series)
    wanted = {show[f]: roles_of[f] for f, n in total.items() if n >= 3 or (n >= MIN_SEEN and lead[f] >= 1)}
    # keep everyone already in people.json as is (photos, labels, recs); only add new regulars
    pj = ROOT / "data" / "people.json"
    result = json.loads(pj.read_text()) if pj.exists() else {}
    have = {fold(n) for n in result}
    wanted = {n: r for n, r in wanted.items() if fold(n) not in have}
    print(len(wanted), "neue Personen:", ", ".join(wanted))
    counts = {"all": collections.Counter({show[f]: n for f, n in total.items()})}
    (ROOT / "people").mkdir(exist_ok=True)
    (ROOT / "posters").mkdir(exist_ok=True)
    cinemeta_cache = {}
    for name, roles in sorted(wanted.items(), key=lambda kv: -counts["all"][kv[0]]):
        p = find_person(name, ours)
        if not p:
            print("keine Person:", name, file=sys.stderr)
            continue
        nm = p["id"]
        entry = {"nm": nm, "name": name, "imdbName": p.get("l"), "roles": sorted(roles), "image": None, "recs": []}
        img = (p.get("i") or {}).get("imageUrl")
        if img:
            (ROOT / "people" / f"{nm}.jpg").write_bytes(get(img.replace("._V1_.jpg", "._V1_QL75_UX240_.jpg"), binary=True))
            entry["image"] = f"people/{nm}.jpg"
        try:
            films = filmography(nm)
        except Exception as ex:
            print("wikidata fehlt:", name, ex, file=sys.stderr)
            films = []
        cands = [(tt, kind) for tt, kind, _ in films if tt not in ours][:CANDIDATES]
        recs = []
        for tt, kind in cands:
            if tt not in cinemeta_cache:
                try:
                    cinemeta_cache[tt] = get(f"https://v3-cinemeta.strem.io/meta/{kind}/{tt}.json").get("meta") or {}
                except Exception:
                    cinemeta_cache[tt] = {}
                time.sleep(0.1)
            m = cinemeta_cache[tt]
            if not m.get("name") or not m.get("imdbRating"):
                continue
            year = m.get("year") or m.get("releaseInfo")
            recs.append({"imdb": tt, "type": kind, "title": m["name"], "year": int(str(year)[:4]) if year and str(year)[:4].isdigit() else None,
                         "rating": m.get("imdbRating"), "genres": m.get("genres") or [], "runtime": m.get("runtime"),
                         "cast": (m.get("cast") or [])[:4], "director": (m.get("director") or [])[:2], "plot": m.get("description"),
                         "country": m.get("country"),
                         "trailer": next((x.get("source") for x in m.get("trailers") or [] if x.get("source")), None)})
        recs.sort(key=lambda r: -float(r["rating"] or 0))
        recs = recs[:RECS]
        for r in recs:  # poster for each recommendation (same source as the main titles)
            pf = ROOT / "posters" / f"{r['imdb']}.jpg"
            if not pf.exists():
                try:
                    hits = get(f"https://v2.sg.media-imdb.com/suggestion/t/{r['imdb']}.json").get("d", [])
                    u = next(((h.get("i") or {}).get("imageUrl") for h in hits if h.get("id") == r["imdb"]), None)
                    if u:
                        pf.write_bytes(get(u.replace("._V1_.jpg", "._V1_QL72_UX480_.jpg"), binary=True))
                except Exception as ex:
                    print("poster fehlt:", r["imdb"], ex, file=sys.stderr)
            r["poster"] = f"posters/{r['imdb']}.jpg" if pf.exists() else None
        entry["recs"] = recs
        result[name] = entry
        print(f"{name:22} {nm:11} {'Foto' if entry['image'] else '----'}  {len(films):3} Titel  -> {', '.join(r['title'] for r in recs)}")
        time.sleep(0.5)
    (ROOT / "data" / "people.json").write_text(json.dumps(result, ensure_ascii=False, indent=1))
    print(len(result), "Personen")


if __name__ == "__main__":
    main()
