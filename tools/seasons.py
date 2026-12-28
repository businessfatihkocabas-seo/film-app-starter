"""Folgen je Staffel für Serien (Cinemeta, ohne Key).

Aufruf: python3 tools/seasons.py tt123 tt456 …   (ohne IDs: alle Serien aus data/titles.json)
Schreibt data/seasons.json: {"tt…": [10, 10, 8]} = Anzahl bereits ausgestrahlter Folgen je Staffel
(Staffel 0 = Specials wird ignoriert). Die App liest das Feld `seasons` aus der Datenbank;
die Werte von hier werden per db_write in titles/<id>.seasons geschrieben.
"""
import json
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "seasons.json"
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek)"}


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read())


def seasons(tt):
    meta = get(f"https://v3-cinemeta.strem.io/meta/series/{tt}.json").get("meta") or {}
    now = datetime.now(timezone.utc)
    count = {}
    for v in meta.get("videos") or []:
        s, rel = v.get("season"), v.get("released")
        if not isinstance(s, int) or s < 1:
            continue
        if rel:  # only episodes that already aired
            try:
                if datetime.fromisoformat(rel.replace("Z", "+00:00")) > now:
                    continue
            except ValueError:
                pass
        count[s] = count.get(s, 0) + 1
    return [count.get(s, 0) for s in range(1, max(count) + 1)] if count else []


def main():
    ids = sys.argv[1:] or [t["imdb"] for t in json.loads((ROOT / "data" / "titles.json").read_text()) if t.get("type") == "series" and t.get("imdb")]
    out = json.loads(OUT.read_text()) if OUT.exists() else {}
    for tt in ids:
        try:
            out[tt] = seasons(tt)
            print(tt, out[tt])
        except Exception as e:  # keep going, report at the end
            print(tt, "FEHLER", e)
        time.sleep(0.2)
    OUT.write_text(json.dumps(out, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
