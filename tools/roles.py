"""Rollennamen je Titel und Person: data/roles.json {tt: {nm: "Rolle"}}.

Die App zeigt sie im Personenblatt unter jedem Titel der Reihen „Gesehen“ und „Auf eurer Watchlist“
(nur Schauspiel, bei Regie nichts).

Quellen
  1. Wikidata: Qualifier P4633 (Name der Rolle) bzw. P453 (Rolle als Objekt) an P161 (Besetzung).
     Ohne Schlüssel, deckt aber nur etwa ein Viertel der Rollen ab.
  2. TMDB (wenn ein Schlüssel da ist): /find per IMDb-ID, dann /movie/{id}/credits bzw.
     /tv/{id}/aggregate_credits (Rolle mit den meisten Folgen). Liefert fast alle Rollen und hat Vorrang.
     Schlüssel: Umgebungsvariable TMDB_API_KEY oder Datei ~/.config/filmmediathek/tmdb.key
     (v3-API-Key oder v4-Lesetoken „eyJ…“). Nie ins Repo, nie in die Web-App.

Personen werden über den Namen (fold) auf die nm-IDs aus data/faces.json abgebildet – nur dort
geführte Personen können in der App überhaupt ein Personenblatt haben.

Aufruf
  python3 -I tools/roles.py                 # alle Titel der Bibliothek (data/live-titles.json)
  python3 -I tools/roles.py --only-missing  # nur Titel ohne Eintrag (für den nächtlichen Abgleich)
Sobald der TMDB-Schlüssel da ist, einmal OHNE --only-missing laufen lassen (füllt alle Titel auf).
"""
import html, json, os, re, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
OUT = D / "roles.json"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
SKIP = re.compile(r"^(self|himself|herself|themselves|kendisi|narrator \(voice\))$", re.I)


def fold(s):
    s = html.unescape(str(s or "")).replace("ı", "i").replace("İ", "I")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def get(url, headers=None):
    req = urllib.request.Request(url, headers={**UA, **(headers or {})})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=40) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503) and attempt < 3:
                time.sleep(3 + attempt * 5)
                continue
            raise
        except Exception:
            if attempt == 3:
                raise
            time.sleep(3)


def clean(role):
    role = re.sub(r"\s+", " ", str(role or "")).strip()
    role = re.sub(r"\s*\((voice|uncredited|as .+?)\)\s*", " ", role, flags=re.I).strip()
    return None if not role or SKIP.match(role) else role


def titles(only_missing, have):
    out = []
    for t in json.loads((D / "live-titles.json").read_text()):
        tt = t.get("imdb") or t.get("id")
        if tt and str(tt).startswith("tt") and tt not in out and not (only_missing and tt in have):
            out.append(tt)
    return out


def wikidata(tts):
    res = {}
    for i in range(0, len(tts), 30):
        vals = " ".join(f'"{t}"' for t in tts[i:i + 30])
        q = f"""SELECT ?tt ?nm ?name ?charLabel (LANG(?charLabel) AS ?lang) WHERE {{
  VALUES ?tt {{ {vals} }} ?f wdt:P345 ?tt; p:P161 ?st. ?st ps:P161 ?p. ?p wdt:P345 ?nm.
  {{ ?st pq:P4633 ?name }} UNION {{ ?st pq:P453 ?char. ?char rdfs:label ?charLabel FILTER(LANG(?charLabel) IN ("de", "en", "tr", "mul")) }}
}}"""
        rows = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]
        rank = {"": 0, "en": 1, "mul": 2, "de": 3, "tr": 4}  # Rollenname > englisch (wie TMDB) > mul > de > tr
        best = {}
        for r in rows:
            role = clean((r.get("name") or r.get("charLabel") or {}).get("value"))
            if not role:
                continue
            k, rk = (r["tt"]["value"], r["nm"]["value"]), rank.get((r.get("lang") or {}).get("value", "") if "charLabel" in r else "", 5)
            if k not in best or rk < best[k][0]:
                best[k] = (rk, role)
        for (tt, nm), (_, role) in best.items():
            res.setdefault(tt, {})[nm] = role
        time.sleep(1)
    return res


def tmdb_key():
    k = os.environ.get("TMDB_API_KEY")
    p = Path.home() / ".config" / "filmmediathek" / "tmdb.key"
    if not k and p.exists():
        k = p.read_text().strip()
    return k or None


def tmdb(tts, key, nm_by_name):
    bearer = key.startswith("eyJ")
    def api(path, **q):
        if not bearer:
            q["api_key"] = key
        return get(f"https://api.themoviedb.org/3{path}?" + urllib.parse.urlencode(q),
                   {"Authorization": f"Bearer {key}", "accept": "application/json"} if bearer else None)
    res, unmatched = {}, 0
    for n, tt in enumerate(tts, 1):
        found = api(f"/find/{tt}", external_source="imdb_id") or {}
        roles = {}
        if found.get("movie_results"):
            for c in (api(f"/movie/{found['movie_results'][0]['id']}/credits") or {}).get("cast", []):
                roles.setdefault(fold(c.get("name")), clean(c.get("character")))
        elif found.get("tv_results"):
            for c in (api(f"/tv/{found['tv_results'][0]['id']}/aggregate_credits") or {}).get("cast", []):
                best = max(c.get("roles") or [{}], key=lambda r: r.get("episode_count") or 0)
                roles.setdefault(fold(c.get("name")), clean(best.get("character")))
        for name, role in roles.items():
            nm = nm_by_name.get(name)
            if nm and role:
                res.setdefault(tt, {})[nm] = role
            elif role:
                unmatched += 1
        if n % 25 == 0:
            print(f"  TMDB {n}/{len(tts)}", flush=True)
        time.sleep(0.12)
    return res


def main():
    only_missing = "--only-missing" in sys.argv
    have = json.loads(OUT.read_text()) if OUT.exists() else {}
    faces = json.loads((D / "faces.json").read_text())
    nm_by_name = {fold(n): f["nm"] for n, f in faces.items() if f.get("nm")}
    tts = titles(only_missing, have)
    print(f"{len(tts)} Titel", flush=True)
    if not tts:
        return
    wd = wikidata(tts)
    key = tmdb_key()
    tm = tmdb(tts, key, nm_by_name) if key else {}
    known = set(nm_by_name.values())
    for tt in tts:
        merged = {nm: r for nm, r in (wd.get(tt) or {}).items() if nm in known}
        merged.update(tm.get(tt) or {})  # TMDB hat Vorrang
        if merged:
            have[tt] = dict(sorted(merged.items()))
        elif key:
            have.setdefault(tt, {})  # mit TMDB geprüft, keine Rolle: nicht jede Nacht neu fragen
    OUT.write_text(json.dumps(dict(sorted(have.items())), ensure_ascii=False, indent=1) + "\n")
    n_roles = sum(len(v) for v in have.values())
    print(f"Wikidata: {sum(len(v) for v in wd.values())} Rollen, TMDB: {'kein Schlüssel' if not key else sum(len(v) for v in tm.values())}"
          f" -> data/roles.json: {len(have)} Titel, {n_roles} Rollen")


if __name__ == "__main__":
    main()
