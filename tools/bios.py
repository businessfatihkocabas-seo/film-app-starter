"""Lebensdaten für alle Personen (Besetzung + Regie) aus Wikidata, per IMDb-nm-ID.

Holt Geburtstag, Todestag, Geburtsort (+ Land), Größe und die Wikipedia-Titel (de/tr/en).
Die "facts" (coole Fakten) schreibt Claude von Hand in data/bios.json; dieses Skript behält sie.

Aufruf: python3 -I tools/bios.py
Schreibt data/bios.json ({nm: {born, died, place, country, height, wiki: {de, tr, en}, facts?}}).
"""
import json, time, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "bios.json"
UA = {"User-Agent": "Filmmediathek/1.0 (private use)"}
# Wikidata nennt manchmal Krankenhaus oder Stadtteil statt Stadt (von Hand geprüft 2026-11-06)
PLACE_FIX = {"St Olave's Hospital": "London", "13. Arrondissement von Paris": "Paris", "Finsbury Park (Stadtteil)": "London",
             "City of Westminster": "London", "Kingston Hospital": "London", "HC Marbella International Hospital": "Marbella"}


def sparql(q):
    req = urllib.request.Request("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q), headers=UA)
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=90) as r:
                return json.load(r)["results"]["bindings"]
        except Exception:
            if attempt == 2:
                raise
            time.sleep(3 + attempt * 4)


def main():
    nms = set()
    for v in json.loads((ROOT / "data" / "faces.json").read_text()).values():
        if v.get("nm"):
            nms.add(v["nm"])
    for v in json.loads((ROOT / "data" / "people.json").read_text()).values():
        nms.add(v["nm"])
    old = json.loads(OUT.read_text()) if OUT.exists() else {}
    out = {}
    ids = sorted(nms)
    for i in range(0, len(ids), 60):
        chunk = ids[i:i + 60]
        vals = " ".join(f'"{n}"' for n in chunk)
        q = f'''SELECT ?nm ?born ?died ?placeDe ?placeEn ?countryDe ?height ?unit ?de ?tr ?en WHERE {{
  VALUES ?nm {{ {vals} }}
  ?p wdt:P345 ?nm .
  OPTIONAL {{ ?p wdt:P569 ?born }}
  OPTIONAL {{ ?p wdt:P570 ?died }}
  OPTIONAL {{ ?p wdt:P19 ?pl . OPTIONAL {{ ?pl rdfs:label ?placeDe FILTER(lang(?placeDe)="de") }} OPTIONAL {{ ?pl rdfs:label ?placeEn FILTER(lang(?placeEn)="en") }}
             OPTIONAL {{ ?pl wdt:P17 ?c . ?c rdfs:label ?countryDe FILTER(lang(?countryDe)="de") }} }}
  OPTIONAL {{ ?p p:P2048/psv:P2048 [ wikibase:quantityAmount ?height ; wikibase:quantityUnit ?unit ] }}
  OPTIONAL {{ ?de schema:about ?p ; schema:isPartOf <https://de.wikipedia.org/> }}
  OPTIONAL {{ ?tr schema:about ?p ; schema:isPartOf <https://tr.wikipedia.org/> }}
  OPTIONAL {{ ?en schema:about ?p ; schema:isPartOf <https://en.wikipedia.org/> }}
}}'''
        for r in sparql(q):
            nm = r["nm"]["value"]
            e = out.setdefault(nm, {})
            val = lambda k: r[k]["value"] if k in r else None
            if val("born") and "born" not in e:
                e["born"] = val("born")[:10]
            if val("died") and "died" not in e:
                e["died"] = val("died")[:10]
            if (val("placeDe") or val("placeEn")) and "place" not in e:
                e["place"] = PLACE_FIX.get(val("placeDe") or val("placeEn"), val("placeDe") or val("placeEn"))
            if val("countryDe") and "country" not in e:
                e["country"] = val("countryDe")
            if val("height") and "height" not in e:
                h, unit = float(val("height")), val("unit") or ""
                cm = h * 100 if unit.endswith("Q11573") else h if unit.endswith("Q174728") else None  # Meter / Zentimeter
                if cm and 140 < cm < 220:
                    e["height"] = round(cm)
            wiki = e.setdefault("wiki", {})
            for lang in ("de", "tr", "en"):
                if val(lang) and lang not in wiki:
                    wiki[lang] = urllib.parse.unquote(val(lang).rsplit("/", 1)[1]).replace("_", " ")
        time.sleep(1)
    for nm, e in out.items():  # von Hand geschriebene Fakten behalten
        if old.get(nm, {}).get("facts"):
            e["facts"] = old[nm]["facts"]
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True))
    print(len(nms), "Personen ·", len(out), "bei Wikidata ·", sum(1 for e in out.values() if e.get("born")), "mit Geburtstag ·",
          sum(1 for e in out.values() if e.get("place")), "mit Geburtsort")


if __name__ == "__main__":
    main()
