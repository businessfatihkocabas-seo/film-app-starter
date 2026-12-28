"""Große Porträts für die Foto-Bühne der Personen-Karte (people-xl/<nm>.jpg).

Die kleinen Porträts (people/<nm>.jpg, UX240) reichen für Kreise, auf voller Breite
werden sie unscharf. Quelle hier: TMDB (Profilfoto in Originalgröße über die IMDb-nm-ID),
heruntergerechnet auf 600 px Breite (scharf genug für die Bühne, klein genug für ~400 Personen).
Ausgelassen: Fotos, die der Nutzer selbst geliefert hat (USER_IMAGE in tools/faces.py),
Querformat-Bilder und Personen ohne TMDB-Foto – dort bleibt das kleine Porträt.

Aufruf: python3 -I tools/portraits_xl.py [nm …]
TMDB-Schlüssel: ~/.config/filmmediathek/tmdb.key (nie ins Repo).
Schreibt people-xl/<nm>.jpg und data/portrait-xl.json (Liste der nm mit großem Porträt).
"""
import json, re, subprocess, sys, tempfile, time, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KEY = (Path.home() / ".config/filmmediathek/tmdb.key").read_text().strip()
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}
WIDTH, QUALITY = 600, 60
# TMDB-Fotos, die nicht zur Person passen (nm-IDs): kleines Porträt behalten
XL_SKIP = set()

src = (ROOT / "tools/faces.py").read_text()
skip = set()
for var in ("USER_IMAGE", "NO_IMAGE"):
    block = re.search(var + r" = \{(.*?)\}", src, re.S).group(1)
    skip |= set(re.findall(r'"(nm\d+)"', block))


def get(url, binary=False):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        data = r.read()
    return data if binary else json.loads(data)


def dims(path):
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True).stdout
    return tuple(int(re.search(k + r": (\d+)", out).group(1)) for k in ("pixelWidth", "pixelHeight"))


def main():
    out_dir = ROOT / "people-xl"
    out_dir.mkdir(exist_ok=True)
    wanted = sys.argv[1:] or sorted(p.stem for p in (ROOT / "people").glob("nm*.jpg"))
    done, none = [], []
    for nm in wanted:
        dst = out_dir / f"{nm}.jpg"
        if nm in skip or nm in XL_SKIP:
            (out_dir / f"{nm}.jpg").unlink(missing_ok=True)
            continue
        if dst.exists():
            done.append(nm)
            continue
        try:
            hits = get(f"https://api.themoviedb.org/3/find/{nm}?api_key={KEY}&external_source=imdb_id").get("person_results", [])
        except Exception as e:  # noqa: BLE001
            print(f"{nm}: Fehler {e}")
            continue
        path = hits[0].get("profile_path") if hits else None
        if not path:
            none.append(nm)
            print(f"{nm}: kein TMDB-Foto")
            time.sleep(0.1)
            continue
        with tempfile.TemporaryDirectory() as tmp:
            raw = Path(tmp) / "raw.jpg"
            raw.write_bytes(get("https://image.tmdb.org/t/p/original" + path, binary=True))
            w, h = dims(raw)
            if w > h:
                none.append(nm)
                print(f"{nm}: Querformat, ausgelassen")
                continue
            args = ["sips", "-s", "format", "jpeg", "-s", "formatOptions", str(QUALITY)]
            if w > WIDTH:
                args += ["--resampleWidth", str(WIDTH)]
            subprocess.run(args + [str(raw), "--out", str(dst)], capture_output=True, check=True)
        done.append(nm)
        print(f"{nm}: {dst.stat().st_size // 1024} KB")
        time.sleep(0.1)
    have = sorted(p.stem for p in out_dir.glob("nm*.jpg"))
    (ROOT / "data/portrait-xl.json").write_text(json.dumps(have))
    print(f"{len(have)} große Porträts, {len(none)} ohne TMDB-Foto/Querformat")


if __name__ == "__main__":
    main()
