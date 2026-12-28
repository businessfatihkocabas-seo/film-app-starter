"""Einrichtung Schritt für Schritt (Ablauf: .claude/skills/einrichten/SKILL.md).

  python3 tools/setup.py status                   was ist fertig, was fehlt
  python3 tools/setup.py tmdb                     TMDB-Schlüssel verdeckt eingeben und prüfen (macht der Nutzer selbst)
  python3 tools/setup.py demo                     App lokal ausprobieren, ohne Konten: http://localhost:8788
  python3 tools/setup.py firebase PROJEKT-ID      Projekt, Web-App, Login, Datenbank, Regeln; trägt config.json ein
  python3 tools/setup.py users MAIL1 MAIL2        Nutzer-IDs der zwei Konten holen, Regeln neu veröffentlichen
  python3 tools/setup.py cloudflare NAME          Pages-Projekt anlegen, TMDB-Schlüssel dort hinterlegen

Jeder Schritt darf gefahrlos wiederholt werden. Danach: python3 tools/deploy.py
"""
import getpass, json, os, re, shutil, subprocess, sys, tempfile, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import build

ROOT = build.ROOT
KEY = Path.home() / ".config" / "filmmediathek" / "tmdb.key"
WRANGLER, FIREBASE = "wrangler@4.162.0", "firebase-tools@16.0.1"


def npx(pkg, *args, cwd=None, stdin=None, capture=False, check=True):
    exe = shutil.which("npx") or sys.exit("Node.js fehlt (Version 22 oder neuer): https://nodejs.org")
    r = subprocess.run([exe, "--yes", pkg, *args], cwd=cwd, input=stdin, text=True, encoding="utf-8",
                       stdout=subprocess.PIPE if capture else None, stderr=subprocess.STDOUT if capture == "all" else None)
    if check and r.returncode:
        sys.exit((r.stdout or "") + f"\nAbgebrochen: {pkg} {' '.join(args[:2])}")
    return r


def wrangler(*args, **kw):
    return npx(WRANGLER, *args, **kw)


def firebase(*args, **kw):
    return npx(FIREBASE, *args, "--non-interactive", cwd=ROOT, **kw)


def firebase_json(*args):
    r = firebase(*args, "--json", capture=True, check=False)
    try:
        d = json.loads(r.stdout[r.stdout.index("{"):])
    except ValueError:
        sys.exit(f"Unerwartete Antwort von firebase {args[0]}:\n{r.stdout[:800]}")
    if d.get("status") != "success":
        sys.exit(f"firebase {args[0]}: {d.get('error') or d}")
    return d.get("result")


def missing(c):
    out = []
    if "Person" in c["people"]["first"]["name"] + c["people"]["second"]["name"]:
        out.append("Namen in config.json eintragen")
    if not KEY.exists():
        out.append("TMDB-Schlüssel (setup.py tmdb)")
    if not c["firebase"]["apiKey"]:
        out.append("Firebase (setup.py firebase)")
    if len(set(build.uids(c))) != 2:
        out.append("die zwei Nutzer (setup.py users)")
    if not c["cloudflare"]["url"]:
        out.append("Cloudflare (setup.py cloudflare)")
    return out


def status():
    todo = missing(build.load())
    print("Alles eingerichtet. Veröffentlichen: python3 tools/deploy.py" if not todo else "Es fehlt noch:\n  - " + "\n  - ".join(todo))


def tmdb():
    k = getpass.getpass("TMDB API-Schlüssel (v3, bleibt unsichtbar): ").strip()
    if not re.fullmatch(r"[0-9a-f]{32}", k):
        sys.exit("Das ist nicht der kurze „API-Schlüssel“ (32 Zeichen). Der lange „Lesezugriffstoken“ passt hier nicht.")
    try:
        urllib.request.urlopen(f"https://api.themoviedb.org/3/configuration?api_key={k}", timeout=20).read()
    except Exception as e:
        sys.exit(f"TMDB lehnt den Schlüssel ab oder ist nicht erreichbar ({getattr(e, 'code', type(e).__name__)})")
    KEY.parent.mkdir(parents=True, exist_ok=True)
    os.chmod(KEY.parent, 0o700)
    KEY.write_text(k)
    os.chmod(KEY, 0o600)
    print("Schlüssel geprüft und gespeichert:", KEY)


def demo():
    build.build(demo=True)
    with tempfile.TemporaryDirectory() as tmp:
        shutil.copytree(build.DIST / "functions", Path(tmp) / "functions")
        env = Path(tmp) / ".dev.vars"
        env.touch(0o600)
        env.write_text("DEV_NO_AUTH=1\n" + (f"TMDB_KEY={KEY.read_text().strip()}\n" if KEY.exists() else ""))
        print("Demo: http://localhost:8788  (Ansicht der zweiten Person: http://localhost:8788/?me=second), Ende mit Strg+C", flush=True)
        try:
            wrangler("pages", "dev", str(build.DIST / "site"), "--port", "8788", "--ip", "127.0.0.1", "--compatibility-date", "2026-01-01", cwd=tmp, check=False)
        except KeyboardInterrupt:
            pass


def firebase_setup(pid):
    if not re.fullmatch(r"[a-z][a-z0-9-]{4,28}[a-z0-9]", pid):
        sys.exit("Projekt-ID: 6 bis 30 Zeichen, nur Kleinbuchstaben, Ziffern und Bindestriche, weltweit eindeutig")
    c = build.load()
    if not any(p["projectId"] == pid for p in firebase_json("projects:list")):
        firebase("projects:create", pid, "--display-name", c["app"]["name"])
    apps = firebase_json("apps:list", "WEB", "--project", pid) or []
    app = apps[0] if apps else firebase_json("apps:create", "WEB", c["app"]["name"], "--project", pid)
    sdk = firebase_json("apps:sdkconfig", "WEB", app["appId"], "--project", pid)["sdkConfig"]
    c["firebase"] = {k: sdk.get(k, "") for k in ("projectId", "apiKey", "authDomain", "storageBucket", "messagingSenderId", "appId")}
    build.save(c)
    build.build()
    firebase("deploy", "--only", "auth,firestore", "--project", pid)
    print(f"\nFirebase fertig. Jetzt die zwei Nutzer anlegen:\nhttps://console.firebase.google.com/project/{pid}/authentication/users")


def users(m1, m2):
    c = build.load()
    pid = c["firebase"]["projectId"] or sys.exit("Zuerst: setup.py firebase")
    with tempfile.TemporaryDirectory() as tmp:  # der Export enthält Passwort-Prüfsummen: nur kurz im Temp-Ordner
        f = Path(tmp) / "users.json"
        firebase("auth:export", str(f), "--format=json", "--project", pid, capture="all")
        ids = {u.get("email", "").lower(): u["localId"] for u in json.loads(f.read_text(encoding="utf-8"))["users"]}
    for k, mail in (("first", m1), ("second", m2)):
        c["people"][k]["uid"] = ids.get(mail.strip().lower()) or sys.exit(f"Kein Firebase-Konto mit dieser E-Mail für {c['people'][k]['name']}")
    if m1.strip().lower() == m2.strip().lower():
        sys.exit("Es müssen zwei verschiedene Konten sein")
    build.save(c)
    build.build()
    firebase("deploy", "--only", "firestore:rules", "--project", pid)
    print("Beide Nutzer eingetragen, nur sie haben Zugriff.")


def cloudflare(name):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,56}[a-z0-9]", name):
        sys.exit("Name: nur Kleinbuchstaben, Ziffern und Bindestriche")
    if not KEY.exists():
        sys.exit("Zuerst: setup.py tmdb")
    c = build.load()
    with tempfile.TemporaryDirectory() as tmp:
        if c["cloudflare"]["project"] != name or not c["cloudflare"]["url"]:
            # --force: klassisches Pages-Projekt, sonst legt Wrangler einen Worker an
            r = wrangler("pages", "project", "create", name, "--production-branch", "main", "--force", cwd=tmp, capture="all", check=False)
            print(r.stdout)
            if r.returncode:
                sys.exit("Projekt nicht angelegt (Name schon benutzt? Angemeldet? Test: npx wrangler@4.162.0 whoami)")
            url = re.search(r"https://[a-z0-9.-]+\.pages\.dev", r.stdout)
            c["cloudflare"] = {"project": name, "url": url.group(0) if url else f"https://{name}.pages.dev"}
            build.save(c)
        wrangler("pages", "secret", "put", "TMDB_KEY", "--project-name", name, cwd=tmp, stdin=KEY.read_text().strip())
    print("Cloudflare fertig:", c["cloudflare"]["url"])


if __name__ == "__main__":
    cmds = {"status": (status, 0), "tmdb": (tmdb, 0), "demo": (demo, 0), "firebase": (firebase_setup, 1), "users": (users, 2), "cloudflare": (cloudflare, 1)}
    fn, n = cmds.get(sys.argv[1] if len(sys.argv) > 1 else "", (None, 0))
    if not fn or len(sys.argv) - 2 != n:
        sys.exit(__doc__)
    fn(*sys.argv[2:])
