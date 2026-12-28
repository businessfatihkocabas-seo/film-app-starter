"""Holt ein Foto für jede Person (Besetzung + Regie) eurer Titel.

Zuordnung ohne Raten:
  1. Wikidata: Besetzung (P161) und Regie (P57) jedes Titels mit IMDb-nm-ID.
     Der Name aus eurer Liste muss zu einer Person genau dieses Titels passen.
  2. Fallback IMDb-Suche nach Namen: nur übernommen, wenn der Name exakt passt
     und IMDb bei der Person einen eurer Titel als "bekannt für" nennt.
  3. Foto: IMDb-Suche (Bild der nm-ID), klein gerechnet (UX240).
Personen ohne sichere Zuordnung oder ohne Foto bleiben bei den Initialen.

Aufruf: python3 -I tools/faces.py [extra.json]
  extra.json = zusätzliche Titel aus der Live-Datenbank (Liste mit imdb/title/cast/director)
Schreibt data/faces.json ({Name: {"nm", "image"}}) und people/<nm>.jpg.
"""
import html, json, re, subprocess, sys, time, unicodedata, urllib.parse, urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
UA = {"User-Agent": "Mozilla/5.0 (Filmmediathek; private use)"}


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


def fold(s):
    s = html.unescape(str(s or "")).replace("ı", "i").replace("İ", "I")
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


# von Hand geprüft (2026-11-05): eindeutiger IMDb-Treffer mit genau diesem Namen, Rolle passt zum Titel
MANUAL = {
    "Angelina Jolie": "nm0001401", "Colin Farrell": "nm0268199", "Hayley Atwell": "nm2017943",
    "Hugh Jackman": "nm0413168", "J.K. Simmons": "nm0799777", "Jack O'Connell": "nm1925239",
    "Kit Connor": "nm5598573", "Lupita Nyong'o": "nm2143282", "Meghan Markle": "nm1620783",
    "Rachel McAdams": "nm1046097", "Sandra Oh": "nm0644897", "Tom Holland": "nm4043618",
    "Vince Vaughn": "nm0000681", "Veysel Gelin": "nm7194136", "Zerrin Tekindor": "nm1754373",
    "Çagdas Onur Öztürk": "nm2899919", "Kerem Özdoğan": "nm9575019", "Kerem Özdogan": "nm9575019",
}


# Fotos, die nicht zur Person passen (nm-IDs) → lieber Initialen
NO_IMAGE = {
}


# Eigene oder von Hand geprüfte Fotos (nm-IDs): nie überschreiben
USER_IMAGE = {
}


def commons_image(nm):
    """Foto aus Wikidata/Wikimedia Commons (P18), wenn IMDb keins hat."""
    q = f'SELECT ?img WHERE {{ ?p wdt:P345 "{nm}" ; wdt:P18 ?img }} LIMIT 1'
    rows = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]
    if not rows:
        return None
    return rows[0]["img"]["value"].replace("http://", "https://") + "?width=240"


def dims(path):
    out = subprocess.run(["sips", "-g", "pixelWidth", "-g", "pixelHeight", str(path)], capture_output=True, text=True).stdout
    w, h = (int(re.search(k + r": (\d+)", out).group(1)) for k in ("pixelWidth", "pixelHeight"))
    return w, h


def to_jpeg(path):
    subprocess.run(["sips", "-s", "format", "jpeg", "-s", "formatOptions", "75", str(path), "--out", str(path)], capture_output=True)


def slug(q):
    return re.sub(r"[^a-z0-9]+", "_", fold(q)).strip("_")


def wikidata_people(tts):
    """{tt: [(nm, label), ...]} für Besetzung und Regie."""
    out = {}
    for i in range(0, len(tts), 6):
        chunk = " ".join(f'"{t}"' for t in tts[i:i + 6])
        q = f"""SELECT ?tt ?nm ?label WHERE {{
          VALUES ?tt {{ {chunk} }}
          ?item wdt:P345 ?tt .
          {{ ?item wdt:P161 ?p }} UNION {{ ?item wdt:P57 ?p }}
          ?p wdt:P345 ?nm .
          OPTIONAL {{ ?p rdfs:label ?label FILTER(LANG(?label) IN ("en","tr","de")) }}
        }}"""
        rows = get("https://query.wikidata.org/sparql?format=json&query=" + urllib.parse.quote(q))["results"]["bindings"]
        for r in rows:
            nm = r["nm"]["value"]
            if not nm.startswith("nm"):
                continue
            out.setdefault(r["tt"]["value"], set()).add((nm, r.get("label", {}).get("value", "")))
        time.sleep(1)
    return out


def suggest(name):
    s = slug(name)
    if not s:
        return []
    return get(f"https://v2.sg.media-imdb.com/suggestion/{s[0]}/{urllib.parse.quote(s)}.json").get("d", [])


def main():
    titles = json.loads((ROOT / "data" / "titles.json").read_text())
    if len(sys.argv) > 1:
        have = {t.get("imdb") for t in titles}
        titles += [t for t in json.loads(Path(sys.argv[1]).read_text()) if t.get("imdb") not in have]
    names = {}  # Name -> set(tt)
    for t in titles:
        for n in (t.get("cast") or []) + (t.get("director") or []):
            names.setdefault(n, set()).add(t.get("imdb"))
    tts = sorted({t["imdb"] for t in titles if t.get("imdb")})
    title_names = {t["imdb"]: fold(t.get("title")) for t in titles if t.get("imdb")}
    print(len(names), "Personen in", len(tts), "Titeln")

    wd = wikidata_people(tts)
    # vorhandene Zuordnungen aus people.json (dort schon geprüft) übernehmen
    known = {n: p["nm"] for n, p in json.loads((ROOT / "data" / "people.json").read_text()).items()}

    result, unsure = {}, []
    sug_cache, checked_landscape = {}, set()
    for name, ids in sorted(names.items()):
        nm, how = known.get(name), "people.json"
        if not nm and html.unescape(name) in MANUAL:
            nm, how = MANUAL[html.unescape(name)], "von Hand"
        if not nm:
            fn = fold(name)
            cands = {p for tt in ids for p in wd.get(tt, ()) if fold(p[1]) == fn}
            if len({c[0] for c in cands}) == 1:
                nm, how = next(iter(cands))[0], "wikidata"
        hits = None
        if not nm:
            hits = sug_cache.setdefault(name, suggest(name))
            for h in hits:
                if not h.get("id", "").startswith("nm") or fold(h.get("l")) != fold(name):
                    continue
                known_for = fold(h.get("s"))
                if any(title_names.get(tt) and title_names[tt] in known_for for tt in ids):
                    nm, how = h["id"], "imdb-bekannt-für"
                    break
            time.sleep(0.25)
        if not nm:
            unsure.append(name)
            continue
        img_file = ROOT / "people" / f"{nm}.jpg"
        if nm in NO_IMAGE and nm not in USER_IMAGE:  # eigene Fotos haben immer Vorrang
            img_file.unlink(missing_ok=True)
            result[name] = {"nm": nm, "image": None, "via": how}
            print(f"{name:28} {nm:11} ----  {how} (Foto aussortiert)")
            continue
        if nm not in USER_IMAGE and (not img_file.exists() or img_file.stat().st_size > 40000):
            if hits is None:
                hits = sug_cache.setdefault(name, suggest(name))
                time.sleep(0.25)
            url = next(((h.get("i") or {}).get("imageUrl") for h in hits if h.get("id") == nm), None)
            if not url:  # Namenssuche lieferte die Person nicht: über die nm-ID suchen
                url = next(((h.get("i") or {}).get("imageUrl") for h in get(f"https://v2.sg.media-imdb.com/suggestion/n/{nm}.json").get("d", []) if h.get("id") == nm), None)
                time.sleep(0.25)
            if url:
                url = re.sub(r"\._V1_.*\.jpg$", "._V1_QL75_UX240_.jpg", url)
            else:
                url = commons_image(nm)
                time.sleep(0.5)
            if url:
                img_file.write_bytes(get(url, binary=True))
                to_jpeg(img_file)
        # Querformat (Szenenfoto mit kleinem Gesicht): lieber das Porträt von Wikimedia Commons
        if img_file.exists() and nm not in checked_landscape and nm not in USER_IMAGE:
            w, h = dims(img_file)
            if w > h:
                c = commons_image(nm)
                time.sleep(0.5)
                if c:
                    img_file.write_bytes(get(c, binary=True))
                    to_jpeg(img_file)
                    how += " + Commons-Porträt"
            checked_landscape.add(nm)
        result[name] = {"nm": nm, "image": f"people/{nm}.jpg" if img_file.exists() else None, "via": how}
        print(f"{name:28} {nm:11} {'Foto' if img_file.exists() else '----'}  {how}")

    (ROOT / "data" / "faces.json").write_text(json.dumps(result, ensure_ascii=False, indent=0, sort_keys=True))
    with_img = sum(1 for v in result.values() if v["image"])
    print(f"\n{len(names)} Personen · {len(result)} zugeordnet · {with_img} mit Foto")
    if unsure:
        print("ohne sichere Zuordnung:", ", ".join(unsure))


if __name__ == "__main__":
    main()
