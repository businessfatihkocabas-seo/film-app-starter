"""Firestore-Werkzeug für die Film-App (Dienstkonto, REST, ohne firebase-admin).

  python3 tools/firestore.py count                 Anzahl Dokumente je Sammlung
  python3 tools/firestore.py get titles/tt0114369  Ein Dokument als JSON
  python3 tools/firestore.py export DIR            Alle Sammlungen nach DIR/<sammlung>.json (+ _meta.json)
  python3 tools/firestore.py import DIR [--wipe]   DIR/<sammlung>.json einspielen (Format wie export bzw. Artefakt-Backup)

Für den nächtlichen Abgleich:
  python3 tools/firestore.py live-titles [OUT]     titles → data/live-titles.json (Felder wie bisher für sync.py prepare)
  python3 tools/firestore.py apply-patches [FILE] [--dry-run]
                                                   data/.sync-patches.json einspielen: nur die genannten Felder, null = Feld löschen,
                                                   ein vorhandenes label nie überschreiben, mit Versionsprüfung (bei Konflikt neu lesen)
  python3 tools/firestore.py backup [DIR]          Export nach backups/db/JJJJ-MM-TT, übersprungen wenn identisch mit dem letzten Backup

Der Schlüssel liegt außerhalb des Repos: ~/.config/filmmediathek/service-account.json
(anderer Ort per Umgebungsvariable FILM_SA). Er wird nie ausgegeben.
"""
import json, os, re, sys, urllib.request, urllib.error, datetime, warnings, tempfile, shutil
warnings.filterwarnings("ignore")  # google-auth warnt vor Python 3.9
from google.oauth2 import service_account
import google.auth.transport.requests as gr

COLLECTIONS = ["titles", "duel", "state", "hidden"]
KEY = os.environ.get("FILM_SA", os.path.expanduser("~/.config/filmmediathek/service-account.json"))
PROJECT = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json")))["firebase"]["projectId"]
ROOT = f"projects/{PROJECT}/databases/(default)/documents"
API = "https://firestore.googleapis.com/v1/"

_cred = None
def token():
    global _cred
    if _cred is None:
        _cred = service_account.Credentials.from_service_account_file(KEY, scopes=["https://www.googleapis.com/auth/datastore"])
    if not _cred.valid:
        _cred.refresh(gr.Request())
    return _cred.token

def call(method, url, body=None, soft=False):
    """soft=True: gibt (status, antwort) zurück statt bei Fehlern abzubrechen."""
    req = urllib.request.Request(API + url, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Authorization": "Bearer " + token(), "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req) as r:
            out = json.loads(r.read() or b"{}")
            return (r.status, out) if soft else out
    except urllib.error.HTTPError as e:
        text = e.read().decode()
        if soft:
            return e.code, text
        if e.code == 404 and method == "GET":
            return None
        raise SystemExit(f"{method} {url}: {e.code} {text[:300]}")

# --- Umwandlung JSON <-> Firestore-Werte ---
def to_value(v):
    if v is None: return {"nullValue": None}
    if isinstance(v, bool): return {"booleanValue": v}
    if isinstance(v, int): return {"integerValue": str(v)}
    if isinstance(v, float): return {"doubleValue": v}
    if isinstance(v, str): return {"stringValue": v}
    if isinstance(v, list): return {"arrayValue": {"values": [to_value(x) for x in v]}} if v else {"arrayValue": {}}
    if isinstance(v, dict): return {"mapValue": {"fields": {k: to_value(x) for k, x in v.items()}}}
    raise TypeError(type(v))

def from_value(v):
    (k, x), = v.items()
    if k == "nullValue": return None
    if k == "booleanValue": return x
    if k == "integerValue": return int(x)
    if k == "doubleValue": return float(x)
    if k in ("stringValue", "timestampValue", "referenceValue", "bytesValue"): return x
    if k == "arrayValue": return [from_value(y) for y in x.get("values", [])]
    if k == "mapValue": return {a: from_value(b) for a, b in x.get("fields", {}).items()}
    if k == "geoPointValue": return x
    raise ValueError(k)

def list_docs(col):
    out, page = [], ""
    while True:
        r = call("GET", f"{ROOT}/{col}?pageSize=300" + (f"&pageToken={page}" if page else "")) or {}
        for d in r.get("documents", []):
            out.append({"id": d["name"].rsplit("/", 1)[1], "data": {k: from_value(v) for k, v in d.get("fields", {}).items()}, "updatedAt": d.get("updateTime")})
        page = r.get("nextPageToken")
        if not page: return out

def commit(writes):
    for i in range(0, len(writes), 400):
        call("POST", f"projects/{PROJECT}/databases/(default)/documents:commit", {"writes": writes[i:i + 400]})

LIVE_FIELDS = ["imdb", "title", "label", "type", "year", "status", "cast", "director", "needsSync", "poster", "country",
               "seasons", "aiInfo", "rating", "genres", "runtime", "plot", "plotDe", "plotTr", "trailer"]
REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

def live_titles(out):
    docs = sorted(list_docs("titles"), key=lambda d: d["id"])
    arr = [dict(id=d["id"], **{k: d["data"][k] for k in LIVE_FIELDS if k in d["data"]}) for d in docs]
    with open(out, "w") as f:
        json.dump(arr, f, ensure_ascii=False, indent=1)
    print(len(arr), "Titel ->", out)

def field_path(k):
    return k if re.fullmatch(r"[A-Za-z_][A-Za-z_0-9]*", k) else "`" + k.replace("\\", "\\\\").replace("`", "\\`") + "`"

def apply_patches(path, dry=False):
    patches = json.load(open(path))
    done, notes = [], []
    for doc_id, patch in patches.items():
        for attempt in range(4):
            cur = call("GET", f"{ROOT}/titles/{doc_id}")
            if cur is None:
                notes.append(f"{doc_id}: Dokument fehlt (inzwischen gelöscht?)"); break
            data = {k: from_value(v) for k, v in cur.get("fields", {}).items()}
            p = dict(patch)
            if "label" in p and data.get("label"):
                p.pop("label")  # ein label des Nutzers nie überschreiben
            if not p:
                break
            write = {"update": {"name": f"{ROOT}/titles/{doc_id}", "fields": {k: to_value(v) for k, v in p.items() if v is not None}},
                     "updateMask": {"fieldPaths": [field_path(k) for k in p]},  # Feld in der Maske, aber ohne Wert = löschen
                     "currentDocument": {"updateTime": cur["updateTime"]}}
            if dry:
                print("würde schreiben:", doc_id, json.dumps(p, ensure_ascii=False)[:200]); break
            code, body = call("POST", f"{ROOT.rsplit('/documents', 1)[0]}/documents:commit", {"writes": [write]}, soft=True)
            if code == 200:
                done.append(doc_id); break
            if "FAILED_PRECONDITION" in str(body) or code == 409:
                continue  # in der Zwischenzeit geändert → neu lesen
            raise SystemExit(f"{doc_id}: {code} {str(body)[:300]}")
        else:
            notes.append(f"{doc_id}: nach 4 Versuchen weiter Konflikt")
    print(f"Patches: {len(done)} geschrieben" + (" (Probelauf)" if dry else ""), *notes, sep="\n  ")

def snapshot(d):
    return {c: {x["id"]: x["data"] for x in json.load(open(os.path.join(d, c + ".json")))} if os.path.exists(os.path.join(d, c + ".json")) else {}
            for c in COLLECTIONS}

def backup(out=None):
    """Nie ein vorhandenes Backup überschreiben: gleicher Tag mit anderem Stand → Ordner mit Uhrzeit-Zusatz."""
    base = os.path.join(REPO, "backups", "db")
    explicit = out is not None
    out = out or os.path.join(base, datetime.date.today().isoformat())
    tmp = tempfile.mkdtemp()
    try:
        main(["export", tmp])
        prev = sorted(x for x in os.listdir(base) if re.fullmatch(r"\d{4}-\d{2}-\d{2}(-\d{4})?", x)) if os.path.isdir(base) else []
        if prev and snapshot(os.path.join(base, prev[-1])) == snapshot(tmp):
            print("Backup übersprungen: unverändert seit", prev[-1]); return
        if os.path.exists(out):
            if explicit:
                raise SystemExit(f"{out} existiert schon, wird nicht überschrieben")
            out += "-" + datetime.datetime.now().strftime("%H%M")
        shutil.copytree(tmp, out); print("Backup ->", out)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def main(argv):
    if not argv: print(__doc__); return
    cmd = argv[0]
    if cmd == "count":
        for c in COLLECTIONS: print(f"{c:7} {len(list_docs(c))}")
    elif cmd == "get":
        d = call("GET", f"{ROOT}/{argv[1]}")
        print(json.dumps({k: from_value(v) for k, v in d.get("fields", {}).items()} if d else None, ensure_ascii=False, indent=2))
    elif cmd == "export":
        out = argv[1]; os.makedirs(out, exist_ok=True); counts = {}
        for c in COLLECTIONS:
            docs = sorted(list_docs(c), key=lambda d: d["id"]); counts[c] = len(docs)
            json.dump(docs, open(os.path.join(out, c + ".json"), "w"), ensure_ascii=False, indent=1)
        meta = {"quelle": f"firestore:{PROJECT}", "exportiert": datetime.datetime.utcnow().strftime("%Y-%m-%dT%H:%M:%SZ"), "dokumente": counts, "summe": sum(counts.values())}
        json.dump(meta, open(os.path.join(out, "_meta.json"), "w"), ensure_ascii=False, indent=2); print(json.dumps(meta, ensure_ascii=False))
    elif cmd == "import":
        src, wipe = argv[1], "--wipe" in argv
        # update ohne Feldmaske ersetzt ein Dokument vollständig; --wipe löscht zusätzlich alles, was nicht in DIR steht
        writes, n, gone = [], {}, 0
        for c in COLLECTIONS:
            p = os.path.join(src, c + ".json")
            docs = json.load(open(p)) if os.path.exists(p) else []
            n[c] = len(docs)
            writes += [{"update": {"name": f"{ROOT}/{c}/{d['id']}", "fields": {k: to_value(v) for k, v in d["data"].items()}}} for d in docs]
            if wipe:
                keep = {d["id"] for d in docs}
                extra = [d["id"] for d in list_docs(c) if d["id"] not in keep]
                gone += len(extra); writes += [{"delete": f"{ROOT}/{c}/{i}"} for i in extra]
        commit(writes); print("eingespielt:", n, f"| gelöscht: {gone}" if wipe else "")
    elif cmd == "live-titles":
        live_titles(argv[1] if len(argv) > 1 else os.path.join(REPO, "data", "live-titles.json"))
    elif cmd == "apply-patches":
        rest = [a for a in argv[1:] if a != "--dry-run"]
        apply_patches(rest[0] if rest else os.path.join(REPO, "data", ".sync-patches.json"), "--dry-run" in argv)
    elif cmd == "backup":
        backup(argv[1] if len(argv) > 1 else None)
    else:
        print(__doc__)

if __name__ == "__main__":
    main(sys.argv[1:])
