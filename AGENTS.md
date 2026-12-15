# xLixDex – Anleitung für Claude (Übergabe zwischen Chats)

Diese Datei erklärt einem KI-Assistenten alles, was er braucht, um an xLixDex weiterzuarbeiten.
Besitzer: Felix (GitHub `xLix999`). Er spricht Deutsch – **antworte und schreibe die App-Oberfläche auf Deutsch**.
Felix ist kein Programmierer: erkläre kurz und konkret, was sich für ihn ändert, ohne Fachjargon.

## Was ist xLixDex?

Eine Web-App (PWA, auch auf dem iPhone über „Zum Home-Bildschirm“) für Felix' Pokémon-Kartensammlung:
Karten per Kamera scannen (KI-Erkennung), Sammlung mit Cardmarket-Preisen, Sealed-Produkte, Set-Übersicht,
Checkliste (Lieblings-Ära XY: EX, Mega, BREAK), Portfolio-Chart, Preise nach Zustand, Cardmarket-Links und -Fehllisten.

Live: https://xlix999.github.io – veröffentlicht über GitHub Pages aus dem Branch `main` (Push = online nach ~1–2 Min.).

## Dateien

| Datei | Inhalt |
|---|---|
| `index.html` | **Die ganze App** in einer Datei (HTML + CSS + JS, ~250 KB). |
| `sw.js`, `manifest.webmanifest`, `icon-*.png` | PWA (Service Worker: Seiten/JSON network-first). |
| `daten_aktualisieren.py` | Wöchentliche Automatik: TCGplayer-Katalog (tcgcsv.com) → `sealed-katalog.json` + `tcgplayer-preise.json` (`{"en"/"ja": {"setId|nummer": [normal, reverse, tcgplayerProduktId, seltenheit]}}`, Seltenheit als Kürzel wie `GOAL_RAR`: C, U, R, H, UR, SR, BRK …). |
| `cm_preise.py` | Läuft in derselben Wochen-Automatik danach: Cardmarket-Trendpreise aller westlichen Karten (TCGdex, ~21 000 Abrufe) → `cardmarket-preise.json` (`{"en": {"setId": {"nummer": €}}}`; Karten mit geteilter Cardmarket-Produkt-ID fehlen absichtlich). Für „bis komplett“ in der Set-Liste und als Sofortpreis in der Set-Ansicht (`loadCmFile`). |
| `tageswert.py` | Nächtliche Automatik: liest alle Sammlungen aus Firebase, holt frische Cardmarket-Preise (TCGdex), trägt den Tageswert in `users/{uid}/settings/history` ein – nur wenn die App an dem Tag noch keinen gespeichert hat. |
| `tests/test_app.py` | Browser-Tests (pytest + Playwright, alle Internet-Abfragen gemockt). |
| `cloudflare/worker.js` | Quellcode der Cloudflare-Weiterleitung (nur zur Ansicht; läuft im Cloudflare-Konto, siehe unten). |
| `.github/workflows/` | `daten-aktualisieren.yml` (Mo 04:17 UTC), `tageswert.yml` (täglich 21:41 UTC), `tests.yml` (bei jeder Änderung an index.html/tests). |

## Regeln für Änderungen

1. **Version erhöhen** bei jeder Änderung an `index.html` – an drei Stellen:
   Kommentar oben (`Version 3.xx (TT.MM.JJJJ)`), `<h1>` (`v3.xx`) und Info-Absatz im Menü (`xLixDex Version 3.xx`).
2. **Tests laufen lassen**: `pip install pytest playwright pillow && python -m playwright install chromium && python -m pytest tests`.
   Bei neuen Funktionen einen Test in `tests/test_app.py` ergänzen (Muster: `open_app(page, sammlung, localStorage)`, Mocks in `fake_api`).
3. **Vor dem Hochladen fragen**: Felix gibt jede Veröffentlichung frei (öffentliches Repo).
4. Oberfläche hell/dunkel-tauglich halten: Farben nur über CSS-Variablen (`--bg --card --line --ink --mute --blue --blue2 --yel`).
   Zwei Designs (Menü → Darstellung → Design): **Klassisch** ist Standard (Felix' Wunsch), **Apple** wählbar (Style-Block `#appleLook` ganz am Ende, alle Regeln mit `:where(:root[data-look=apple])` – also ohne zusätzliche Spezifität; Tab-Leiste unten mit Symbolen, Milchglas, Systemschrift; Zusatzvariablen `--fill --fill2 --tint --sh --glass`) ; Klassisch = `data-look=classic`, alte blaue Kopfzeile, Schrift Outfit. `data-look` wird schon im Kopf-Skript gesetzt.
   PC/Breitbild ab 1024 px: Style-Block `#desktop` (ganz am Ende) – Scan zweispaltig (`.scanL` Kamera / `.scanR` Ergebnisse), Raster mit mehr Spalten, Menü als Seitenpanel rechts; im Apple-Design Seitenleiste links statt Tab-Leiste.
5. Ein Skript-Block, alles im selben Gültigkeitsbereich: Funktionen sind nicht global (`window.xyz` gibt es nicht) – beim Testen im Browser beachten.

## Sicherheit (wichtig)

- **Nie Schlüssel, Passwörter oder Tokens ausgeben, in Dateien schreiben oder in Felder eintippen.** Felix trägt sie selbst ein.
- Das Repo ist **öffentlich** – keine Geheimnisse committen. Auch die Protokolle der GitHub-Automatiken sind öffentlich (nur Anzahlen ausgeben, keine Werte/Konten).
- Postet Felix einen Schlüssel im Chat, freundlich darauf hinweisen und zum Erneuern raten.

## Architektur und Datenquellen

- **Kartendaten**: TCGdex API `https://api.tcgdex.net/v2/{lang}/…` (kostenlos). Westlich: en/de/fr/…; asiatisch: ja, ko, zh-tw, zh-cn, th, id.
  - Koreanisch hat keine Kartendaten → japanische Daten gespiegelt (`ASIA_ALT`). Japanische XY/BW-Sets sind leer.
  - Bei chinesischen/thailändischen Karten fehlt die Pokédex-Nummer → Namen per KI übersetzen (`asiaNames`).
  - Datenfehler: Zweitdrucke mit gleicher Nummer (z. B. Durengard-EX `xy4-65` / `xy4-65a`) haben teils dasselbe Bild → `noteTwins` nimmt für die normale Karte das TCGplayer-Bild.
- **Preise**:
  - Cardmarket (EUR) aus TCGdex `pricing.cardmarket`. Full Arts teilen sich manchmal die Produkt-ID mit der normalen Karte → `cmAmbig`/`fixAmbig` fragt PokéWallet.
  - **PokéWallet** (`api.pokewallet.io`, 100 Abrufe/Stunde, 1000/Tag) – läuft über die Cloudflare-Weiterleitung `/pw/…`. Liefert auch exakte Cardmarket-Produktlinks (`cardmarket.product_url`); japanische Karten findet man über „SET-KÜRZEL NUMMER“, z. B. `SV2a 201`.
  - **TCGplayer** (US-Preis → EUR über frankfurter.dev) aus `tcgplayer-preise.json`; Fotos asiatischer Karten über `https://tcgplayer-cdn.tcgplayer.com/product/{id}_in_200x200.jpg` (Platzhalter-URL `https://assets.tcgdex.net/ja/tcp/{id}/…`, siehe `imgSrc`).
  - **Zustandspreise**: PokemonPriceTracker über die Weiterleitung `/ppt` (Gratis: 100 Abrufe/Tag = 50 Karten, mit `includeHistory=true`). Verhältnis Zustand/NM pro Karte × Cardmarket-Preis; Zuordnung Cardmarket→TCGplayer: EX→LP, GD→LP/MP, LP→MP, PL→HP, PO→DMG. Fallback feste Abschläge (EX 85 %, GD 70 %, LP 60 %, PL 45 %, PO 25 %).
- **Konto & Sync**: Firebase-Projekt „TCG Scanner“ (`tcg-scanner-89d4d`), Auth E-Mail/Passwort, Firestore (europe-west3):
  `users/{uid}/cards/*` und `users/{uid}/settings/{ai, pokewallet, history, goal, prices, sealed, cfw}`.
  Regeln: jeder Nutzer nur seine eigenen Daten. Gratis-Tarif (Spark).
- **Cloudflare-Weiterleitung** (Worker „xlixdex“ in Felix' Cloudflare-Konto; Adresse steht in der App unter Menü → Preise & Quellen, bewusst nicht hier im öffentlichen Repo):
  `/status`, `/ppt?tcgPlayerId=…`, `/pw/<pfad>`, `POST /gemini?model=…` (leitet an Googles `generateContent` weiter). Secrets dort: `PPT_KEY`, `PW_KEY`, `GEMINI_KEY`. Nur Origin `https://xlix999.github.io` (und `http://localhost:8765` für Tests) erlaubt.
- **GitHub-Secret** `FIREBASE_SA` (Firebase-Dienstkonto mit Rolle „Cloud Datastore-Nutzer“) für `tageswert.py`.
- **KI-Erkennung**: Standard ist **Gemini** (zuerst `gemini-3.5-flash-lite` – schnell; findet es nichts, `gemini-3.8-flash` – genauer, auf der Gratis-Stufe aber oft 30–120 s; Gratis-Stufe aus Google AI Studio) über die Weiterleitung `/gemini` – für Scan, Binder-Seite und Namensübersetzung (`aiOrder`/`aiAsk`/`gemini`).
  Bei Überlastung (503) bis zu 3 Wiederholungen; bei 429/5xx springt Claude Haiku ein, falls ein Claude-Schlüssel auf dem Gerät gespeichert ist (`pkm-ai`, nicht im Konto) und nicht „Nur Gemini“ gewählt ist.
  Modi in Menü → KI: `gauto` (erst Gemini), `gemini`, `claude` (Haiku→Sonnet); alter Wert `auto` = automatisch (`aiMode`), `haiku`, `sonnet`. Binder-Seite: ein Aufruf für bis zu 9 Karten (`AI_MULTI_PROMPT`).
- **Cardmarket**: offizielle Schnittstelle nimmt keine neuen Nutzer an, Seiten blocken Automatik → nur Links und Text-Fehllisten.
  Wants-Liste „Deck-Liste hinzufügen“ versteht `1 <englischer Name> <Fähigkeiten/Attacken> (<Set>)`, max. 150 Einträge pro Liste.

## Wichtige Stellen in index.html (Suchbegriffe)

`aiAnalyze`/`aiResolve`/`aiMatch` (Scan), `findByNumber`, `asiaFill`, `scanMulti` (Binder), `refreshPrices`/`autoRefresh`,
`renderCol`, `editItem` (Zustand/Grading/Kaufpreis), `renderPf` (Portfolio-Chart, ein Punkt pro Tag),
`loadGoal`/`renderGoal`/`goalAsia`/`goalCmExport`/`GOAL_RAR`+`rarIds` (Checkliste; Seltenheit westlich zuerst laut TCGplayer-Datei – TCGdex kennt bei alten Sets kein Holo Rare –, sonst TCGdex `/{lang}/rarities/{name}`), `openSets`/`renderSets`/`setMissing`/`openSet` (Sets),
`loadSlCat`/`slSearch` (Sealed), `condPass`/`condFactor` (Zustandspreise), `cmExact`/`cmExactJa` (Cardmarket-Links),
`applyTheme`/`openMenu` (Menü, Dunkelmodus, Farbthemen).

## Offene Wünsche von Felix

- Weitere Ideen: Statistiken, Wunschliste mit Preisalarm, Tauschliste/Teilen-Link, Grading-Rechner, Pack-Opening-Tracker,
  japanische XY/BW-Sets aus dem TCGplayer-Katalog füllen.
