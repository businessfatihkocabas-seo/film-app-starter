"""Titel in mehreren Sprachen für die Suche: data/aka.json {tt: ["Der Pate", "Baba", "The Godfather", …]}.

Damit findet die Suche einen Titel bei euch und in den Empfehlungen auch unter seinem deutschen, türkischen,
englischen oder Original-Namen – ohne Netz, ohne TMDB-Anfrage beim Tippen.

Quelle: TMDB (/find per IMDb-ID, dann /movie|tv/{id} mit translations + alternative_titles).
  - Übersetzungen: Deutsch, Englisch, Türkisch
  - Originaltitel
  - alternative Titel aus DE, AT, TR, US, GB (z. B. „Yüzüklerin Efendisi: Yüzük Kardeşliği“)
Höchstens 10 Namen je Titel, doppelte (gleich nach fold) fallen weg.
Schlüssel: Umgebungsvariable TMDB_API_KEY oder ~/.config/filmmediathek/tmdb.key (nie ins Repo).

Titel: Bibliothek (data/live-titles.json) + Empfehlungen (data/people.json, recs).
Titel, die TMDB nicht kennt, bekommen [] (werden mit --only-missing nicht erneut gefragt).

Aufruf
  python3 -I tools/aka.py                 # alle Titel neu
  python3 -I tools/aka.py --only-missing  # nur Titel ohne Eintrag (nächtlicher Abgleich)
"""
import json, os, re, sys, time, unicodedata, urllib.error, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
OUT = D / "aka.json"
TMDB = "https://api.themoviedb.org/3"
LANGS = ("de", "en", "tr")
ALT_COUNTRIES = ("DE", "AT", "TR", "US", "GB")
MAX = 10


def key():
    k = os.environ.get("TMDB_API_KEY") or ""
    p = Path.home() / ".config/filmmediathek/tmdb.key"
    if not k and p.exists():
        k = p.read_text().strip()
    if not k:
        sys.exit("kein TMDB-Schlüssel (TMDB_API_KEY oder ~/.config/filmmediathek/tmdb.key)")
    return k


KEY = None


def tmdb(path, **params):
    headers = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
    if KEY.startswith("eyJ"):
        headers["Authorization"] = "Bearer " + KEY
    else:
        params["api_key"] = KEY
    url = TMDB + path + "?" + urllib.parse.urlencode(params)
    for attempt in range(4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(2 + attempt * 4)
                continue
            raise
        except (urllib.error.URLError, TimeoutError):
            if attempt < 3:
                time.sleep(2 + attempt * 4)
                continue
            raise


def fold(s):
    s = str(s or "").replace("ı", "i").replace("İ", "I")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def names_for(tt):
    f = tmdb(f"/find/{tt}", external_source="imdb_id") or {}
    hit, kind = None, None
    for k, res in (("movie", "movie_results"), ("tv", "tv_results")):
        if f.get(res):
            hit, kind = f[res][0], k
            break
    if not hit:
        return []
    d = tmdb(f"/{kind}/{hit['id']}", append_to_response="translations,alternative_titles") or {}
    tv = kind == "tv"
    out = []
    trs = (d.get("translations") or {}).get("translations") or []
    for lang in LANGS:
        for t in trs:
            if t.get("iso_639_1") == lang:
                n = ((t.get("data") or {}).get("name" if tv else "title") or "").strip()
                if n:
                    out.append(n)
    out.append(d.get("original_name" if tv else "original_title") or "")
    out.append(d.get("name" if tv else "title") or "")
    alts = (d.get("alternative_titles") or {}).get("results" if tv else "titles") or []
    for c in ALT_COUNTRIES:
        out += [a.get("title") or "" for a in alts if a.get("iso_3166_1") == c]
    seen, res = set(), []
    for n in out:
        n = n.strip()
        if n and fold(n) and fold(n) not in seen:
            seen.add(fold(n))
            res.append(n)
    return res[:MAX]


def main():
    global KEY
    KEY = key()
    only_missing = "--only-missing" in sys.argv
    ids = []
    lt = D / "live-titles.json"
    if lt.exists():
        ids += [t.get("imdb") or t.get("id") for t in json.loads(lt.read_text())]
    for p in json.loads((D / "people.json").read_text()).values():
        ids += [r.get("imdb") for r in p.get("recs") or []]
    ids = [i for i in dict.fromkeys(ids) if i and re.match(r"^tt\d+$", i)]
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    todo = [i for i in ids if not (only_missing and i in old)]
    print(f"{len(ids)} Titel, {len(todo)} zu holen")
    res = dict(old)
    for n, tt in enumerate(todo, 1):
        try:
            res[tt] = names_for(tt)
        except Exception as e:  # einzelne Fehler nicht abbrechen, im nächsten Lauf neu
            print(f"  {tt}: {e}")
            res.pop(tt, None) if tt not in old else None
        if n % 50 == 0:
            print(f"  {n}/{len(todo)}")
            OUT.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
        time.sleep(0.05)
    OUT.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":"), sort_keys=True))
    empty = sum(1 for i in ids if not res.get(i))
    print(f"fertig: {len(res)} Einträge, {empty} ohne Namen, {OUT.stat().st_size // 1024} KB")


if __name__ == "__main__":
    main()
