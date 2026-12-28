"""Abgleich: reichert neue Titel an (Poster, Besetzung, Gesichter, Eckdaten, Filmografien). Nur macOS (nutzt `sips`).

  python3 tools/firestore.py live-titles   # vorher: Datenbank nach data/live-titles.json lesen
  python3 -I tools/sync.py                 # alles vorbereiten (dauert einige Minuten)
  python3 tools/firestore.py apply-patches # danach: data/.sync-patches.json einspielen

Schreibt data/.sync-patches.json {docId: {feld: wert}} und data/.sync-report.json (was neu ist, was noch fehlt).
Der ganze Ablauf steht in .claude/skills/abgleich/SKILL.md.
"""
import json, subprocess, sys, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
sys.path.insert(0, str(ROOT / "tools"))


def get(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                raw = r.read()
            return raw if binary else json.loads(raw)
        except Exception:
            if attempt == 2:
                raise
            time.sleep(2 + attempt * 3)


def run(script, *args, timeout=1800):
    print(f"\n== {script} {' '.join(args)}", flush=True)
    try:
        r = subprocess.run([sys.executable, "-I", str(ROOT / "tools" / script), *args], cwd=ROOT, timeout=timeout,
                           capture_output=True, text=True)
        print((r.stdout or "")[-1500:], (r.stderr or "")[-800:], flush=True)
        return r.returncode == 0
    except subprocess.TimeoutExpired:
        print("Zeitlimit erreicht (nächster Lauf macht weiter)", flush=True)
        return False


def tr_title(tt):
    q = f'SELECT ?t WHERE {{ ?i wdt:P345 "{tt}" . ?i wdt:P1476 ?t FILTER(LANG(?t) = "tr") }} LIMIT 1'
    try:
        rows = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]
        return rows[0]["t"]["value"] if rows else None
    except Exception:
        return None


def enrich(titles):
    import enrich as E
    patches = {}
    for t in titles:
        has_poster = t.get("imdb") and (ROOT / "posters" / f"{t['imdb']}.jpg").exists()
        if not (t.get("needsSync") or not t.get("imdb") or not has_poster):
            continue
        tt, hit = t.get("imdb"), None
        if not tt:
            hit = E.search({"q": t.get("title") or t.get("label") or "", "type": t.get("type") or "any", "y": t.get("year")})
            if not hit:
                print("kein IMDb-Treffer:", t.get("title"), flush=True)
                continue
            tt = hit["id"]
        kind = "series" if t.get("type") == "series" or (hit and hit.get("qid") in E.SERIES_QIDS) else "movie"
        try:
            m = get(f"https://v3-cinemeta.strem.io/meta/{kind}/{tt}.json").get("meta") or {}
        except Exception:
            m = {}
        p = {"imdb": tt, "type": kind, "needsSync": False, "poster": f"posters/{tt}.jpg"}
        for k, v in (("rating", m.get("imdbRating")), ("genres", m.get("genres")), ("runtime", m.get("runtime")),
                     ("plot", m.get("description")), ("country", m.get("country")), ("releaseInfo", m.get("releaseInfo"))):
            if v and not t.get(k):
                p[k] = v
        if m.get("cast") and not t.get("cast"):
            p["cast"] = m["cast"][:4]
        if m.get("director") and not t.get("director"):
            p["director"] = m["director"][:2]
        tr = next((x.get("source") for x in m.get("trailers") or [] if x.get("source")), None)
        if tr and not t.get("trailer"):
            p["trailer"] = tr
        if m.get("year") and not t.get("year"):
            p["year"] = int(str(m["year"])[:4]) if str(m["year"])[:4].isdigit() else None
        if "Turkey" in (p.get("country") or t.get("country") or "") and not t.get("label"):
            lab = tr_title(tt)
            if lab and lab != (t.get("title") or ""):
                p["label"] = lab
        if t.get("aiInfo"):
            p["aiInfo"] = None
        patches[t["id"]] = p
        t.update({k: v for k, v in p.items() if v is not None})
        print("angereichert:", t.get("title"), tt, flush=True)
        time.sleep(0.2)
    return patches


def seasons(titles, patches):
    import seasons as S
    for t in titles:
        if t.get("type") != "series" or not t.get("imdb"):
            continue
        try:
            s = S.seasons(t["imdb"])
        except Exception:
            continue
        if s and s != t.get("seasons"):
            patches.setdefault(t["id"], {})["seasons"] = s
            print("Staffeln neu:", t.get("title"), s, flush=True)
        time.sleep(0.15)


def prepare():
    titles = json.loads((D / "live-titles.json").read_text())
    before = {"people": set(json.loads((D / "people.json").read_text()))}
    patches = enrich(titles)
    seasons(titles, patches)
    (D / "live-titles.json").write_text(json.dumps(titles, ensure_ascii=False, indent=1))
    (D / ".sync-patches.json").write_text(json.dumps(patches, ensure_ascii=False, indent=1))
    run("posters.py")
    run("castall.py")
    run("faces.py", str(D / "live-titles.json"))
    run("people.py")
    run("posters.py")  # Poster für Tipps neuer Stammgesichter
    run("bios.py")
    run("filmography_tmdb.py", timeout=900)  # TMDB, neue Personen + alle 30 Tage neu; Wikidata-filmography.py nur noch Altbestand
    run("portraits_xl.py")
    run("bundle_faces.py")
    people = json.loads((D / "people.json").read_text())
    bios = json.loads((D / "bios.json").read_text())
    faces = json.loads((D / "faces.json").read_text())
    report = {
        "neue_titel_angereichert": [t.get("title") for t in titles if t["id"] in patches and "imdb" in patches[t["id"]]],
        "staffel_updates": [t.get("title") for t in titles if "seasons" in patches.get(t["id"], {})],
        "neue_stammgesichter": sorted(set(people) - before["people"]),
        "stammgesichter_ohne_fakten": sorted(n for n, p in people.items() if not (bios.get(p["nm"]) or {}).get("facts")),
        "gesichter_ohne_foto": sorted(n for n, f in faces.items() if not f.get("image")),
    }
    (D / ".sync-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
    print(json.dumps(report, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    prepare()
