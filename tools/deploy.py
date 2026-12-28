"""Baut die App und veröffentlicht sie auf Cloudflare Pages:  python3 tools/deploy.py"""
import shutil, sys, tempfile, urllib.error, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build
from setup import missing, wrangler


def main():
    c = build.load()
    todo = missing(c)
    if todo:
        sys.exit("Noch nicht fertig eingerichtet:\n  - " + "\n  - ".join(todo))
    build.build()
    # Wrangler aus einem eigenen Ordner starten: im Projektordner könnte es sonst selbst eine Konfiguration anlegen
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(build.DIST / "functions", Path(tmp) / "functions")
        wrangler("pages", "deploy", str(build.DIST / "site"), "--project-name", c["cloudflare"]["project"], "--branch", "main", "--commit-dirty=true", cwd=tmp)
    url = c["cloudflare"]["url"]
    print("\nLive unter:", url)
    try:
        urllib.request.urlopen(urllib.request.Request(url + "/api/discover", headers={"User-Agent": "film-app-check"}), timeout=20)
        print("WARNUNG: /api/discover antwortet ohne Login. Bitte prüfen.")
    except urllib.error.HTTPError as e:
        print("Server-Funktionen: ok (ohne Login gesperrt)" if e.code == 401 else f"Server-Funktionen antworten mit {e.code}, bitte prüfen")
    except Exception as e:  # neue Adressen brauchen manchmal ein paar Minuten
        print("Adresse noch nicht erreichbar, in ein paar Minuten nochmal öffnen:", e)


if __name__ == "__main__":
    main()
