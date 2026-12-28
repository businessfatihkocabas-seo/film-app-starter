"""Baut die App aus config.json nach dist/ (site/, functions/, firestore.rules).

  python3 tools/build.py          # für die Veröffentlichung (macht tools/deploy.py von selbst)
  python3 tools/build.py --demo   # ohne Firebase: Datenbank nur im Arbeitsspeicher, zum Ausprobieren
"""
import base64, html, json, re, shutil, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DIST = ROOT / "dist"
CONFIG = ROOT / "config.json"
DATA = "aka bios castall face-img faces filmography people plots portrait-xl reviews roles seasons".split()
HEADERS = "".join(f"/{d}/*\n  Cache-Control: public, max-age={s}\n" for d, s in
                  (("posters", 2592000), ("posters-xl", 2592000), ("people", 604800), ("people-xl", 604800), ("icons", 604800)))
HEADERS += "/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n"


def load():
    return json.loads(CONFIG.read_text(encoding="utf-8"))


def save(c):
    CONFIG.write_text(json.dumps(c, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def js(v):
    return json.dumps(v, ensure_ascii=False).replace("<", "\\u003c")


def uids(c):
    out = [c["people"][k]["uid"] for k in ("first", "second") if c["people"][k]["uid"]]
    bad = [u for u in out if not re.fullmatch(r"[A-Za-z0-9]{6,128}", u)]
    if bad:
        sys.exit(f"Ungültige Nutzer-ID in config.json: {bad}")
    return out


def rules(c):
    who = ", ".join(f"'{u}'" for u in uids(c))  # leer = niemand kommt rein
    cols = "\n".join(f"    match /{x}/{{id}} {{ allow read, write: if isUs(); }}" for x in ("titles", "duel", "state", "hidden"))
    return f"""rules_version = '2';
// Erzeugt von tools/build.py aus config.json. Zugriff nur für die zwei Nutzer, alles andere bleibt gesperrt.
service cloud.firestore {{
  match /databases/{{database}}/documents {{
    function isUs() {{ return request.auth != null && request.auth.uid in [{who}]; }}
{cols}
  }}
}}
"""


def photo(k, name):
    """Eigenes Foto people/us-first.jpg bzw. us-second.jpg, sonst ein Bild mit dem Anfangsbuchstaben."""
    if (ROOT / "people" / f"us-{k}.jpg").exists():
        return f"people/us-{k}.jpg"
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 96 96"><rect width="96" height="96" fill="{ {"first": "#52c6b9", "second": "#ff8ba2"}[k] }"/>'
           f'<text x="48" y="66" text-anchor="middle" font-family="-apple-system,Roboto,Arial,sans-serif" font-weight="800" font-size="52" fill="#0d0a0b">{html.escape((name.strip() or "?")[0].upper())}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode()


def fill(text, values):
    for k, v in values.items():
        text = text.replace(f"%%{k}%%", v)
    left = re.findall(r"%%[A-Z0-9_]+%%", text)
    if left:
        sys.exit(f"Platzhalter ohne Wert: {left}")
    return text


def build(demo=False):
    c = load()
    a, p = c["app"], c["people"]
    if DIST.exists():
        shutil.rmtree(DIST)
    site = DIST / "site"
    (site / "data").mkdir(parents=True)
    title = f"{a['name']} {a['subtitle']}".strip()
    esc = html.escape
    page = {"NAME": esc(a["name"]), "TITLE": esc(title), "SUBTITLE": esc(a["subtitle"]), "TAB_US": esc(a["tabUs"]),
            "PERSON1": esc(p["first"]["name"]), "PERSON2": esc(p["second"]["name"]),
            "CONFIG": js({"tabUs": a["tabUs"], "people": {k: {"name": p[k]["name"], "lang": p[k]["lang"], "img": photo(k, p[k]["name"])} for k in ("first", "second")}})}
    out = lambda name, text: (site / name).write_text(text, encoding="utf-8")
    src = lambda name: (ROOT / "app" / name).read_text(encoding="utf-8")
    out("index.html", fill(src("index.html"), page))
    out("manifest.webmanifest", fill(src("manifest.webmanifest"), {"TITLE_JSON": js(title), "NAME_JSON": js(a["name"])}))
    if demo:
        shutil.copy(ROOT / "tools" / "demo-fb.js", site / "fb.js")
    else:
        out("fb.js", fill(src("fb.js"), {"FIREBASE": js(c["firebase"]), "WHO": js({p[k]["uid"]: k for k in ("first", "second") if p[k]["uid"]})}))
    out("_headers", HEADERS)
    shutil.copytree(ROOT / "app" / "icons", site / "icons")
    for n in DATA:
        shutil.copy(ROOT / "data" / f"{n}.json", site / "data")
    skip = shutil.ignore_patterns(".gitkeep", ".DS_Store")
    for d in ("people", "people-xl", "posters", "posters-xl"):
        shutil.copytree(ROOT / d, site / d, ignore=skip)
    shutil.copytree(ROOT / "functions", DIST / "functions", ignore=skip)
    (DIST / "functions" / "_lib" / "config.js").write_text(
        f"export const PROJECT = {js(c['firebase']['projectId'])};\nexport const UIDS = {js(uids(c))};\n", encoding="utf-8")
    shutil.copy(ROOT / "functions" / "_lib" / "search.js", site / "search.js")  # Suchlogik: eine Quelle für App und /api/lookup
    (DIST / "firestore.rules").write_text(rules(c), encoding="utf-8")
    print(f"dist/ gebaut: {sum(1 for f in site.rglob('*') if f.is_file())} Dateien" + (" (Demo)" if demo else ""))


if __name__ == "__main__":
    build("--demo" in sys.argv)
