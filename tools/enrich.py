"""Reichert data/seed.json mit IMDb-ID, Cinemeta-Metadaten und Postern an.

Quellen (ohne API-Schlüssel):
  - IMDb-Suche:  https://v2.sg.media-imdb.com/suggestion/<x>/<query>.json  -> IMDb-ID, Poster-URL
  - Cinemeta:    https://v3-cinemeta.strem.io/meta/<movie|series>/<tt>.json -> Rating, Genres, Cast, Regie, Laufzeit, Plot, Trailer

Aufruf: python3 -I tools/enrich.py   (schreibt data/titles.json und posters/<tt>.jpg)
"""
import json, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SEED = ROOT / "data" / "seed.json"
OUT = ROOT / "data" / "titles.json"
POSTERS = ROOT / "posters"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek)"}
SERIES_QIDS = {"tvSeries", "tvMiniSeries"}


def get(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        data = r.read()
    return data if binary else json.loads(data)


def slug(q):
    s = unicodedata.normalize("NFKD", q).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", "_", s).strip("_")


def search(entry):
    s = slug(entry["q"])
    hits = get(f"https://v2.sg.media-imdb.com/suggestion/{s[0]}/{urllib.parse.quote(s)}.json").get("d", [])
    want = entry["type"]
    def ok(h):
        if not h.get("id", "").startswith("tt"):
            return False
        qid = h.get("qid")
        if want == "movie":
            return qid in ("movie", "tvMovie")
        if want == "series":
            return qid in SERIES_QIDS
        return qid in SERIES_QIDS | {"movie", "tvMovie"}
    cands = [h for h in hits if ok(h)]
    if entry.get("y"):
        cands.sort(key=lambda h: abs((h.get("y") or 0) - entry["y"]))
    return cands[0] if cands else None


def main():
    seed = json.loads(SEED.read_text())
    old = {t["seedQ"]: t for t in json.loads(OUT.read_text())} if OUT.exists() else {}
    POSTERS.mkdir(exist_ok=True)
    out = []
    for status in ("watchlist", "seen"):
        for e in seed[status]:
            if e["q"] in old and old[e["q"]].get("imdb"):
                t = old[e["q"]]
                t.update(status=status, seen=e.get("seen"), note=e.get("note"), must=e.get("must", False), label=e.get("label"))
                out.append(t)
                continue
            hit = search(e)
            t = {"seedQ": e["q"], "status": status, "seen": e.get("seen"), "note": e.get("note"),
                 "must": e.get("must", False), "label": e.get("label")}
            if not hit:
                print("KEIN TREFFER:", e["q"], file=sys.stderr)
                t.update(title=e.get("label") or e["q"], type=e["type"] if e["type"] != "any" else "movie")
                out.append(t)
                continue
            kind = "series" if hit.get("qid") in SERIES_QIDS else "movie"
            t.update(imdb=hit["id"], type=kind, title=hit["l"], year=hit.get("y"), yearLabel=hit.get("yr") or hit.get("y"))
            try:
                m = get(f"https://v3-cinemeta.strem.io/meta/{kind}/{hit['id']}.json").get("meta") or {}
            except Exception as ex:
                print("cinemeta fehlt:", hit["id"], ex, file=sys.stderr)
                m = {}
            t.update(
                rating=m.get("imdbRating") or None,
                genres=m.get("genres") or [],
                runtime=m.get("runtime"),
                cast=(m.get("cast") or [])[:4] or [x.strip() for x in (hit.get("s") or "").split(",") if x.strip()],
                director=(m.get("director") or [])[:2],
                plot=m.get("description"),
                country=m.get("country"),
                trailer=next((x.get("source") for x in m.get("trailers") or [] if x.get("source")), None),
                releaseInfo=m.get("releaseInfo"),
            )
            img = (hit.get("i") or {}).get("imageUrl")
            if img:
                url = img.replace("._V1_.jpg", "._V1_QL72_UX480_.jpg")
                (POSTERS / f"{hit['id']}.jpg").write_bytes(get(url, binary=True))
                t["poster"] = f"posters/{hit['id']}.jpg"
            out.append(t)
            print(f"{status:9} {t['title'][:40]:40} {t.get('year')} {kind:6} {t.get('rating')} {hit['id']}")
            time.sleep(0.15)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))
    print(len(out), "Titel ->", OUT)


if __name__ == "__main__":
    main()
