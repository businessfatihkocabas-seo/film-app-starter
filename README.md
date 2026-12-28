# Film-App für zwei

Eure gemeinsame Watchlist als App auf dem Handy: Filme und Serien sammeln, zusammen swipen, das Glücksrad entscheiden lassen, bewerten und vergleichen. Dazu, was gerade im Kino und bei euren Streaming-Diensten läuft.

**Du brauchst keinen Server.** Die App läuft auf drei kostenlosen Diensten, ohne Kreditkarte:

| Dienst | Wofür |
|---|---|
| [Cloudflare](https://dash.cloudflare.com/sign-up) | Adresse und App (`eurename.pages.dev`) |
| [Firebase](https://console.firebase.google.com) (Google-Konto) | Login für euch zwei und Datenbank |
| [TMDB](https://www.themoviedb.org/signup) | Filmdaten, Poster, Kino- und Streaming-Listen |

## So geht's

1. Installiere, falls noch nicht da: [Node.js](https://nodejs.org) (ab Version 22), Python 3 und Git.
2. Starte Claude Code mit diesem Ordner. Mit `git clone` holst du ihn auf deinen Rechner.
3. Schreib: **`/einrichten`**

Claude fragt dich nach euren Namen und erledigt den Rest. Diese vier Dinge machst du selbst, Claude sagt dir jeweils wann und wie:

- die drei Konten anlegen
- dich im Browser bei Cloudflare und Firebase anmelden
- den TMDB-Schlüssel einfügen (verdeckt, Claude sieht ihn nicht)
- für euch zwei je eine E-Mail und ein Passwort in Firebase anlegen

Am Ende öffnet ihr die Adresse auf dem Handy, meldet euch an und legt sie auf den Home-Bildschirm.

## Danach

- **Ändern:** Sag Claude einfach, was anders sein soll.
- **`/abgleich`** (freiwillig, nur Mac): ergänzt eure Titel um Personenkarten, Fotos, Rollennamen, Tipps und Kritiken. Ohne den Abgleich funktioniert alles andere trotzdem.

## Gut zu wissen

- Eure Filme, Bewertungen und Notizen liegen in **eurer** Firebase-Datenbank. Nur eure zwei Konten kommen heran.
- Öffentlich abrufbar sind die App-Hülle mit euren Vornamen, Poster und, falls ihr welche hinterlegt, eure Profilbilder.
- Kinostarts und Streaming-Angebote gelten für Deutschland.
- This product uses the TMDB API but is not endorsed or certified by TMDB.
