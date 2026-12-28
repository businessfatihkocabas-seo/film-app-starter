"""Inhaltsangaben auf Deutsch und Türkisch: data/plots.json {imdbId: {"de": ..., "tr": ...}}.

Quelle ist die englische Inhaltsangabe (`plot`, Cinemeta) der Bibliothek (data/live-titles.json) und der
Empfehlungen (data/people.json). Die App zeigt je nach Sprachschalter DE oder TR, fehlt eine Übersetzung, Englisch.

  python3 -I tools/plots.py todo          # -> data/.plots-todo.json {tt: {title, year, country, en, [de], [tr]}}
                                          #    nur Titel, denen de oder tr fehlt; Anzahl auf stdout. Vorher werden
                                          #    plotDe/plotTr aus der Datenbank übernommen (Sofort-Suche /api/lookup
                                          #    bringt sie von TMDB mit), die muss niemand mehr übersetzen.
  python3 -I tools/plots.py merge DATEI   # DATEI = {tt: {de, tr}}: ergänzt nur Fehlendes, überschreibt nie
  python3 -I tools/plots.py check         # Abdeckung ausgeben

Übersetzen (im nächtlichen Abgleich macht das Claude): sinngemäß, nichts hinzuerfinden, Eigennamen wie im
Original, bei türkischen Produktionen türkische Schreibweise; abgeschnittene Texte („...“) nicht weiterdichten.
"""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
D = ROOT / "data"
OUT = D / "plots.json"
DB_PLOTS = {}  # tt -> {de, tr} aus der Datenbank (plotDe/plotTr), gefüllt von sources()


def load(p, default):
    try:
        return json.loads(Path(p).read_text())
    except FileNotFoundError:
        return default


def sources():
    src = {}
    for t in load(D / "live-titles.json", []):
        tt = t.get("imdb") or t.get("id")
        if tt and t.get("plot"):
            src[tt] = {"title": t.get("label") or t.get("title"), "year": t.get("year"), "country": t.get("country"), "en": t["plot"]}
        if tt and (t.get("plotDe") or t.get("plotTr")):
            DB_PLOTS[tt] = {"de": (t.get("plotDe") or "").strip(), "tr": (t.get("plotTr") or "").strip()}
    for p in load(D / "people.json", {}).values():
        for r in p.get("recs", []):
            if r.get("imdb") and r.get("plot") and r["imdb"] not in src:
                src[r["imdb"]] = {"title": r.get("title"), "year": r.get("year"), "country": r.get("country"), "en": r["plot"]}
    return src


def save(plots):
    OUT.write_text(json.dumps(dict(sorted(plots.items())), ensure_ascii=False, indent=1) + "\n")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    plots, src = load(OUT, {}), sources()
    if cmd == "todo":
        taken = 0
        for tt, v in DB_PLOTS.items():  # vorhandene Texte aus der Datenbank übernehmen, nie überschreiben
            cur = plots.setdefault(tt, {})
            for k in ("de", "tr"):
                if v.get(k) and not cur.get(k):
                    cur[k] = v[k]; taken += 1
        if taken:
            save(plots)
            print(f"{taken} Texte aus der Datenbank übernommen (plotDe/plotTr)")
        todo = {}
        for tt, s in src.items():
            have = plots.get(tt, {})
            if not (have.get("de") and have.get("tr")):
                todo[tt] = {**s, **{k: v for k, v in have.items() if v}}
        (D / ".plots-todo.json").write_text(json.dumps(todo, ensure_ascii=False, indent=1))
        print(f"{len(todo)} Inhaltsangaben fehlen (data/.plots-todo.json)")
    elif cmd == "merge":
        new, added = load(sys.argv[2], {}), 0
        for tt, v in new.items():
            cur = plots.setdefault(tt, {})
            for k in ("de", "tr"):
                text = (v.get(k) or "").strip()
                if text and not cur.get(k):
                    cur[k] = text
                    added += 1
        save(plots)
        print(f"{added} Texte ergänzt, {len(plots)} Titel in data/plots.json")
    else:
        full = sum(1 for tt in src if plots.get(tt, {}).get("de") and plots.get(tt, {}).get("tr"))
        print(f"{full}/{len(src)} Titel mit DE und TR, {len(plots)} Einträge in data/plots.json")


if __name__ == "__main__":
    main()
