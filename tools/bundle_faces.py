"""Packt die Porträts aller Nicht-Stammgesichter in eine Datei (data/face-img.json), damit das Artefakt
unter seiner Grenze von 512 Dateien bleibt. Stammgesichter (data/people.json) behalten ihre Einzeldatei.

- Quelle: people/<nm>.jpg (aus tools/faces.py)
- Ziel: data/face-img.json {nm: "data:image/jpeg;base64,…"} max. 230 px, Qualität 55 (Kreise sind höchstens 92 pt groß)
- faces.json bekommt "b": 1 bei gebündelten Personen; die App nimmt dann das Bild aus der Sammeldatei.
- Gibt die Pfade aus, die im Artefakt nicht mehr gebraucht werden (--remove-list).

Aufruf: python3 -I tools/bundle_faces.py
"""
import base64, json, subprocess, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    faces = json.loads((ROOT / "data" / "faces.json").read_text())
    people = json.loads((ROOT / "data" / "people.json").read_text())
    regular = {p["nm"] for p in people.values()}
    out, removable = {}, set()
    with tempfile.TemporaryDirectory() as tmp:
        for name, f in faces.items():
            nm, img = f.get("nm"), f.get("image")
            if not nm or not img or nm in regular:
                f.pop("b", None)
                continue
            src = ROOT / img
            if not src.exists():
                continue
            if nm not in out:
                dst = Path(tmp) / f"{nm}.jpg"
                subprocess.run(["sips", "-Z", "230", "-s", "formatOptions", "55", str(src), "--out", str(dst)], capture_output=True)
                out[nm] = "data:image/jpeg;base64," + base64.b64encode(dst.read_bytes()).decode()
            f["b"] = 1
            removable.add(img)
    (ROOT / "data" / "face-img.json").write_text(json.dumps(out, separators=(",", ":")))
    (ROOT / "data" / "faces.json").write_text(json.dumps(faces, ensure_ascii=False, indent=1))
    keep = {p.get("image") for p in people.values()}
    removable -= keep
    (ROOT / "data" / ".bundled-remove.json").write_text(json.dumps(sorted(removable)))
    size = (ROOT / "data" / "face-img.json").stat().st_size
    print(len(out), "Porträts gebündelt,", size // 1024, "KB;", len(removable), "Einzeldateien entbehrlich")


if __name__ == "__main__":
    main()
