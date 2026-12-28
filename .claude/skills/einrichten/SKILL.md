---
name: einrichten
description: Richtet die Film-App von Grund auf ein (TMDB, Firebase, Cloudflare, Nutzer, Veröffentlichung, Handy). Nutzen, wenn jemand die App einrichten, installieren, aufsetzen oder die Einrichtung fortsetzen will.
---

# Einrichtung

Führe den Nutzer Schritt für Schritt. Er muss kein Entwickler sein: kurze Sätze, immer nur **eine** Aufgabe auf einmal, dann auf Antwort warten. Alles, was du selbst ausführen kannst, führst du aus.

Beginne immer mit `python3 tools/setup.py status`. Das zeigt, was noch fehlt, auch wenn die Einrichtung unterbrochen wurde. Jeder Schritt darf wiederholt werden. Unter Windows heißt der Befehl `python` statt `python3`.

Regeln:
- Nie nach Passwörtern oder dem TMDB-Schlüssel fragen. Schreibt der Nutzer sie trotzdem in den Chat: nicht verwenden, zum Ändern raten.
- Befehle mit **[Nutzer]** startet der Nutzer in einem eigenen Terminal-Fenster im Projektordner, weil sie eine Eingabe oder den Browser brauchen.
- Der Tarif bei Firebase bleibt „Spark“ (kostenlos). Nie auf „Blaze“ wechseln und nirgends eine Kreditkarte hinterlegen.

## 1. Voraussetzungen
`node -v` (ab 22), `python3 -V` (ab 3.9), `git --version`. Fehlt etwas, beim Installieren helfen.

Zeigt `git remote get-url origin` noch auf das Repo, von dem geklont wurde: `git remote rename origin upstream`. So landet nichts Privates im fremden Repo, und spätere Neuerungen lassen sich mit `git fetch upstream` holen. Ein eigenes **privates** GitHub-Repo nur anlegen, wenn der Nutzer das möchte.

## 2. Namen
Frage in einer Nachricht:
- beide Vornamen (`first` = der Nutzer, `second` = die andere Person)
- Sprache der Inhaltsangaben je Person: `de` oder `tr`. Die Oberfläche ist deutsch mit einzelnen türkischen Wörtern.
- Name der App (steht unter dem Icon, am besten höchstens 12 Zeichen)
- Name des Paar-Reiters (Vorgabe „Aşkım“)

Trage alles in `config.json` ein. Freiwillig: Profilbilder als `people/us-first.jpg` und `people/us-second.jpg` (quadratisch, etwa 192×192). Sage dazu, dass sie über ihre Adresse öffentlich abrufbar sind. Ohne Bilder erscheint der Anfangsbuchstabe.

## 3. TMDB
1. [Nutzer] Konto auf https://www.themoviedb.org/signup anlegen, dann auf https://www.themoviedb.org/settings/api einen Schlüssel für private Nutzung anfordern. Gebraucht wird der kurze „API-Schlüssel“ (32 Zeichen), nicht der lange Lesezugriffstoken.
2. [Nutzer] `python3 tools/setup.py tmdb` und dort einfügen. Die Eingabe bleibt unsichtbar.

Danach kannst du die App schon zeigen: `python3 tools/setup.py demo` im Hintergrund starten, http://localhost:8788 öffnen lassen, später wieder beenden.

## 4. Firebase
1. [Nutzer] Mit einem Google-Konto einmal https://console.firebase.google.com öffnen und die Bedingungen annehmen.
2. [Nutzer] `npx --yes firebase-tools@16.0.1 login`
3. Projekt-ID vorschlagen (weltweit eindeutig, z. B. `film-` + zwei Vornamen + Zahl) und bestätigen lassen. Dann `python3 tools/setup.py firebase PROJEKT-ID`. Das legt Projekt, Web-App, Login per E-Mail, die Datenbank in Frankfurt und die Zugriffsregeln an.
4. [Nutzer] Auf der ausgegebenen Seite *Authentication → Nutzer → Nutzer hinzufügen* **zwei** Konten mit E-Mail und Passwort anlegen. Die E-Mail muss nicht bestätigt werden.
5. Nach den zwei E-Mail-Adressen fragen (nicht nach den Passwörtern). `python3 tools/setup.py users MAIL-VON-FIRST MAIL-VON-SECOND`
6. [Nutzer, empfohlen] *Authentication → Einstellungen → Nutzeraktionen*: Registrierung ausschalten. Fremde Konten hätten ohnehin keinen Zugriff.

Falls ein Teil von Punkt 3 scheitert, in der Konsole nachholen und den Befehl wiederholen:
- Projekt: „Projekt hinzufügen“, Google Analytics aus.
- Datenbank: *Firestore Database → Datenbank erstellen*, Standort `europe-west3`, Produktionsmodus. Der Standort lässt sich später nicht ändern.
- Login: *Authentication → Anmeldemethode → E-Mail/Passwort* einschalten.

## 5. Cloudflare
1. [Nutzer] Konto auf https://dash.cloudflare.com/sign-up anlegen und die E-Mail bestätigen.
2. [Nutzer] `npx --yes wrangler@4.162.0 login`
3. Namen für die Adresse abstimmen (`NAME.pages.dev`), dann `python3 tools/setup.py cloudflare NAME`. Der Befehl hinterlegt auch den TMDB-Schlüssel als Secret. Darfst du ihn deshalb nicht ausführen, bitte den Nutzer darum.

## 6. Veröffentlichen
`python3 tools/setup.py status` muss „Alles eingerichtet“ melden. Dann `python3 tools/deploy.py`. Am Ende soll „Server-Funktionen: ok“ stehen. Eine neue Adresse braucht manchmal ein paar Minuten.

`config.json` lokal committen.

## 7. Handy
Beide öffnen die Adresse auf ihrem Handy und melden sich an:
- iPhone: in Safari *Teilen → Zum Home-Bildschirm*, dann über das neue Icon öffnen und dort einmal anmelden.
- Android: in Chrome *Menü → Zum Startbildschirm hinzufügen*.

Gemeinsam prüfen: Eine Person fügt über die Suche einen Film hinzu, bei der anderen erscheint er sofort. Beide stellen ihre Vorfreude („Heyecan“) ein, und beide Werte bleiben stehen. Erst danach ist die Einrichtung fertig.

## Wenn etwas hakt
| Problem | Lösung |
|---|---|
| „nicht freigeschaltet“ beim Anmelden | Nutzer-ID fehlt in der App: `setup.py users …`, dann `deploy.py` |
| „Daten konnten nicht geladen werden“ | Regeln veraltet: `setup.py users …` wiederholen |
| Anmelden meldet `unauthorized-domain` | *Authentication → Einstellungen → Autorisierte Domains*: Adresse eintragen |
| Kino- und Streaming-Reihen leer | Secret fehlt: `setup.py cloudflare NAME`, danach `deploy.py` |
| Projektname vergeben | anderen Namen nehmen |

Zum Schluss den `/abgleich` kurz erwähnen (freiwillig, nur Mac).
