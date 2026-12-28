"""Volle Besetzung + Regie je Titel aus Wikidata (P161 Besetzung, P57 Regie), nur zum Zuordnen von Personen.

Cinemeta liefert nur die ersten 3–4 Namen; Nebenrollen (z. B. Cillian Murphy in „The Dark Knight“) fehlen dort.
Diese Datei ergänzt sie, damit Personenblatt, „Eure Gesichter“, „Mehr mit“ und Tipps sie finden.

Eingabe: data/live-titles.json (Live-DB, Feld imdb) + data/titles.json + Empfehlungen aus data/people.json
Ausgabe: data/castall.json  {tt: {"cast": [...], "director": [...]}}  (Wikidata-Namen: englisch, sonst türkisch, sonst deutsch)
Aufruf:  python3 -I tools/castall.py
"""
import json, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
BATCH = 40


def sparql(q):
    req = urllib.request.Request("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q), headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read())["results"]["bindings"]


def ids():
    out = []
    def add(tt):
        if tt and str(tt).startswith("tt") and tt not in out:
            out.append(tt)
    for f in ["live-titles.json", "titles.json"]:
        p = ROOT / "data" / f
        if p.exists():
            for t in json.loads(p.read_text()):
                add(t.get("imdb") or (t.get("id") if str(t.get("id", "")).startswith("tt") else None))
    people = json.loads((ROOT / "data" / "people.json").read_text())
    for person in people.values():
        for r in person.get("recs") or []:
            add(r.get("imdb"))
    return out


def main():
    tts = ids()
    old = {}
    p = ROOT / "data" / "castall.json"
    if p.exists():
        old = json.loads(p.read_text())
    todo = [tt for tt in tts if tt not in old]
    print(len(tts), "Titel,", len(todo), "neu")
    res = dict(old)
    for i in range(0, len(todo), BATCH):
        part = todo[i:i + BATCH]
        vals = " ".join(f'"{tt}"' for tt in part)
        q = f"""SELECT ?imdb ?role ?name WHERE {{
          VALUES ?imdb {{ {vals} }}
          ?item wdt:P345 ?imdb .
          {{ ?item wdt:P161 ?p . BIND("cast" AS ?role) }} UNION {{ ?item wdt:P57 ?p . BIND("director" AS ?role) }}
          OPTIONAL {{ ?p rdfs:label ?en FILTER(LANG(?en) = "en") }}
          OPTIONAL {{ ?p rdfs:label ?tr FILTER(LANG(?tr) = "tr") }}
          OPTIONAL {{ ?p rdfs:label ?de FILTER(LANG(?de) = "de") }}
          BIND(COALESCE(?en, ?tr, ?de) AS ?name)
        }}"""
        for tries in range(3):
            try:
                rows = sparql(q)
                break
            except Exception as ex:
                print("Fehler, neuer Versuch:", ex)
                time.sleep(5)
        else:
            continue
        got = {tt: {"cast": [], "director": []} for tt in part}
        for r in rows:
            tt, role, name = r["imdb"]["value"], r["role"]["value"], r.get("name", {}).get("value")
            if name and name not in got[tt][role] and not name.startswith("Q"):
                got[tt][role].append(name)
        res.update(got)
        print(f"{i + len(part)}/{len(todo)}")
        time.sleep(1)
    p.write_text(json.dumps(res, ensure_ascii=False, separators=(",", ":")))
    empty = [tt for tt in tts if not (res.get(tt) or {}).get("cast")]
    print(len(res), "gespeichert,", len(empty), "ohne Besetzung in Wikidata")


if __name__ == "__main__":
    main()
