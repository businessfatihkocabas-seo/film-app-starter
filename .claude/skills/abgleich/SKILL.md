---
name: abgleich
description: Ergänzt die Bibliothek der Film-App um Personenkarten, Fotos, Rollennamen, Tipps, Inhaltsangaben und Kritiken und veröffentlicht sie. Nutzen bei „Abgleich“, „Daten aktualisieren“, fehlenden Personen, Fotos oder Tipps. Nur macOS.
---

# Abgleich

Nur auf dem Mac (Bilder werden mit `sips` verkleinert). `python3 tools/setup.py status` muss „Alles eingerichtet“ melden.

## Einmalig: Zugriff auf die Datenbank
1. [Nutzer] Firebase-Konsole → *Projekteinstellungen → Dienstkonten → Neuen privaten Schlüssel generieren*. Diese Datei öffnet die ganze Datenbank: nie teilen, nie in den Chat.
2. Nach `~/.config/filmmediathek/service-account.json` verschieben, `chmod 600`. Inhalt nie ausgeben.
3. `python3 -m venv .venv && .venv/bin/pip install google-auth`

## Ablauf
1. Sicherung: `.venv/bin/python tools/firestore.py backup` (nach `backups/db/`, privat).
2. `.venv/bin/python tools/firestore.py live-titles`
3. `python3 -I tools/sync.py` im Hintergrund. Beim ersten Mal kann das je nach Bibliothek deutlich über 10 Minuten dauern, danach nur für Neues.
4. `.venv/bin/python tools/firestore.py apply-patches`
5. `python3 -I tools/roles.py --only-missing` und `python3 -I tools/aka.py --only-missing`
6. Texte, die du selbst schreibst:
   - **Fakten** für Personen aus `stammgesichter_ohne_fakten` in `data/.sync-report.json`: 3 bis 4 je Person, nur aus Wikipedia-Artikeln, in `data/bios.json` unter `bios[nm].facts` als `{"k": "ex"|"psy"|"de"|"tr" oder weglassen, "t": Deutsch, "tr": Türkisch}`. Viele auf einmal: erst fragen, wie viele gewünscht sind.
   - **Inhaltsangaben**: `python3 -I tools/plots.py todo`, die Einträge aus `data/.plots-todo.json` übersetzen, als `{tt: {de, tr}}` speichern, `python3 -I tools/plots.py merge DATEI`.
   - **Kritiken**: `python3 -I tools/reviews.py todo`, je Titel eine Lob- und eine Kritik-Zeile nur aus dem Rezeptions-Abschnitt der Wikipedia, `python3 -I tools/reviews.py merge DATEI`. Format steht im Kopf des Skripts.
7. `git add data people people-xl posters && git commit -m "Abgleich"`, dann `python3 tools/deploy.py`.
8. Kurz berichten: neue Titel, neue Personen, was fehlt.

Nie `firestore.py import` oder `--wipe` ohne ausdrückliche Bitte. Nichts erfinden, fehlende Angaben leer lassen. `backups/` nur in ein privates Repo einchecken.

Auf Wunsch regelmäßig: als geplante Aufgabe alle paar Tage diesen Skill ausführen lassen.
