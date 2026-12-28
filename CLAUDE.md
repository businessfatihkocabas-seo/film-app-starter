# Film-App für zwei

Private Web-App für ein Paar. Antworte auf Deutsch, außer der Nutzer schreibt anders.

**Ist die App noch nicht eingerichtet** (`python3 tools/setup.py status` zeigt offene Punkte) und will der Nutzer sie einrichten: Skill `einrichten` befolgen.

## Aufbau
- `config.json`: Namen, Sprachen, Nutzer-IDs, Firebase- und Cloudflare-Projekt. Einzige Stelle für Persönliches. Nichts davon ist geheim.
- `app/index.html`: die ganze App (HTML, CSS, JS). `%%…%%` sind Platzhalter, die `tools/build.py` füllt. `app/fb.js`: Login und Datenbank.
- `functions/api/*`: Cloudflare-Funktionen für TMDB, prüfen selbst das Firebase-Login.
- `dist/`: wird gebaut, nie von Hand ändern. `firestore.rules` entsteht dort aus `config.json`.
- Die zwei Personen heißen intern immer `first` und `second`. Schlüssel nicht umbenennen: Daten und Farben hängen daran.

## Arbeiten
- Ausprobieren: `python3 tools/setup.py demo` (im Hintergrund starten) → http://localhost:8788, zweite Person: `?me=second`. Daten dort sind nur im Arbeitsspeicher.
- Veröffentlichen: `python3 tools/deploy.py`. Vorher in der Demo prüfen.
- `db.doc().update()` führt verschachtelte Felder zusammen (merge). Nie `set()` für Titel nehmen, sonst gehen Werte der anderen Person verloren.

## Geheimnisse
TMDB-Schlüssel und Dienstkonto liegen in `~/.config/filmmediathek/`. Nie ausgeben, nie in den Chat, nie ins Repo. Passwörter legt der Nutzer nur selbst in der Firebase-Konsole an.
