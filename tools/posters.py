"""Poster in hoher Qualität (720 px breit, JPEG-Qualität 85) für alle Titel der Bibliothek und alle Tipps.

Quelle: IMDb-Suche (Bild-URL je tt), wie bisher – nur größer gerechnet.
Lädt neu, wenn die Datei fehlt oder schmaler als 720 px ist. Schreibt posters/<tt>.jpg.
Setzt in data/people.json bei Tipps "poster": "posters/<tt>.jpg", sobald die Datei da ist.

Aufruf: python3 -I tools/posters.py   (Liste der geänderten Dateien: data/.posters-changed.json)
"""
import json, subprocess, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
WIDTH = 720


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


def width(p):
    try:
        out = subprocess.run(["sips", "-g", "pixelWidth", str(p)], capture_output=True, text=True).stdout.split()
        return int(out[-1])
    except Exception:
        return 0


def main():
    live = ROOT / "data" / "live-titles.json"
    titles = json.loads((live if live.exists() else ROOT / "data" / "titles.json").read_text())
    people = json.loads((ROOT / "data" / "people.json").read_text())
    tts = [t["imdb"] for t in titles if t.get("imdb")]
    for p in people.values():
        tts += [r["imdb"] for r in p.get("recs") or []]
    tts = list(dict.fromkeys(tts))
    changed, failed = [], []
    for tt in tts:
        f = ROOT / "posters" / f"{tt}.jpg"
        if f.exists() and width(f) >= WIDTH:
            continue
        try:
            hits = get(f"https://v2.sg.media-imdb.com/suggestion/t/{tt}.json").get("d", [])
            u = next(((h.get("i") or {}).get("imageUrl") for h in hits if h.get("id") == tt), None)
            if not u:
                failed.append(tt)
                continue
            f.write_bytes(get(u.replace("._V1_.jpg", f"._V1_QL85_UX{WIDTH}_.jpg"), binary=True))
            changed.append(f"posters/{tt}.jpg")
            time.sleep(0.15)
        except Exception as ex:
            failed.append(tt)
            print("Fehler", tt, ex)
    for p in people.values():
        for r in p.get("recs") or []:
            if (ROOT / "posters" / f"{r['imdb']}.jpg").exists():
                r["poster"] = f"posters/{r['imdb']}.jpg"
    (ROOT / "data" / "people.json").write_text(json.dumps(people, ensure_ascii=False, indent=1))
    (ROOT / "data" / ".posters-changed.json").write_text(json.dumps(changed))
    print(len(tts), "Titel,", len(changed), "neu geladen,", len(failed), "ohne Poster:", failed[:20])


if __name__ == "__main__":
    main()
