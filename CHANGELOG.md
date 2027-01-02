# Changelog

All notable changes to Eyestream are documented here.

The format is loosely based on [Keep a Changelog](https://keepachangelog.com/),
and this project adheres to [Semantic Versioning](https://semver.org/).

## [4.8.1] — 2027-01-02

### Fixed
- Aufrufstatistik: Das Speichern der gesammelten Tage scheiterte mit
  `'Connection' object has no attribute 'executemany'` (seit 4.6.17). Die
  Sammel-Inserts laufen jetzt über einen Cursor.

## [4.8.0] — 2027-01-02

### Added
- Aufruf- und Herkunftsstatistik liest auch die Logs von NPMplus. NPMplus
  schreibt ein gemeinsames `access.log` für alle Proxy-Hosts; die Zeilen der
  Installation werden über den neuen Wert `NPM_SITE_HOST` (öffentlicher
  Hostname) erkannt. `NPM_LOG_HOST_PATH` zeigt dafür auf
  `../npmplus/data/nginx/logs`. Das NPM-Format mit einer Datei je Proxy-Host
  (`NPM_SITE_ID`) gilt unverändert.

### Changed
- Im NPMplus-Format zählen nur beantwortete Abrufe (Status 2xx/3xx) als
  Aufruf; das NPM-Format enthält keinen Statuscode.
- `/health`: `npm_logs` ist `ok`, wenn Logdateien der Installation vorhanden
  sind, nicht schon beim bloßen Verzeichnis.

## [4.7.2] — 2026-12-16

### Fixed
- `docker-compose.yml` nennt die Images mit Registry
  (`<DEPLOY_IMAGE>/{app,worker}:latest`) statt nur `eyestream-app:latest` und
  `eyestream-worker:latest`. Ein `docker compose pull` von Hand suchte die
  nackten Namen in der Registry, in der der Host unqualifizierte Namen auflöst.
  Die Pipeline schiebt `latest` mit; ohne `DEPLOY_IMAGE` wird als
  `localhost/eyestream/...` gebaut.

### Changed
- `WORKER_BUILD_ONCE` hängt am neuen Namen des Worker-Images; ein vorhandenes
  `eyestream-worker` übernimmt `deploy.sh` einmalig, ohne es neu zu ziehen oder
  zu bauen. Der Worker-Container wird bei diesem einen Rollout neu erstellt.
- `deploy.sh` startet sich nach dem Aktualisieren einmal selbst neu, ein
  Rollout läuft also mit dem Skript des Releases, das er ausrollt.

## [4.7.1] — 2026-12-14

### Changed
- Hinweis „Worker auf älterem Build“ in den Einstellungen nennt jetzt den Weg
  über `docker image rm eyestream-worker` + Deploy statt `docker compose build worker`.
- GitHub-Tests laufen mit Python 3.15 (wie die Images) und mit
  `actions/checkout` v7 / `actions/setup-python` v7.
- Doku: Versionsangaben an den Registry-Rollout angepasst.

## [4.7.0] — 2026-12-14

### Changed
- **Release-Images werden einmal gebaut und von den Servern gezogen.** Die
  Pipeline eines Tags `vX.Y.Z` baut App und Worker und schiebt sie als
  `<Repository>/{app,worker}:vX.Y.Z` in die Registry. `deploy.sh` zieht sie,
  wenn die `.env` des Servers das Repository in `DEPLOY_IMAGE` nennt, und
  startet erst neu, wenn beide angekommen sind. Ohne `DEPLOY_IMAGE` baut der
  Server wie bisher selbst.
- **Nur ein Release rollt aus.** Ein Push auf `main` lässt nur die Prüfungen
  laufen; den Webhook ruft die Pipeline eines Tags `vX.Y.Z` (`v*` ist ein
  geschützter Tag).
- `docker-compose.yml` nennt die Images `eyestream-app` und `eyestream-worker`.
- `WORKER_BUILD_ONCE=true` gilt auch mit `DEPLOY_IMAGE`: ein vorhandenes
  Worker-Image bleibt, nur die App wird gezogen.

### Changed (sonstiges)

- Deploy: `docker compose down`/`up` run with `--remove-orphans`, so renamed or removed services no longer leave stale containers behind.
- Removed the per-project SAST override; Semgrep and Bandit are mandatory in the shared `it/ci-templates` template now.
- App and worker images on `python:3.15-slim`

### Security
- Gemeinsames SAST (Semgrep + Bandit) aus `it/ci-templates` eingebunden und verpflichtend (`allow_failure: false`). Die SQLAlchemy-Raw-Query-Regel ist projektweit ausgeschlossen (reines psycopg-Projekt, alle Queries mit `%s`-Platzhaltern).
- Bandit-Fehlalarme annotiert (B608 dynamisches WHERE mit parametrisierten Werten, B104 Bind 0.0.0.0 im Container hinter oauth2-proxy); `missing-user` im App-Dockerfile als akzeptiertes Risiko dokumentiert (App und Worker teilen Bind-Mounts, Worker läuft als root).
- Cache-Busting-Hash von MD5 auf SHA-256 umgestellt.

### Changed (Abhängigkeiten)
- Abhängigkeiten auf aktuelle Versionen gehoben.

## [4.6.17] — 2026-10-21

### Changed
- Deploy-Webhook (`.gitlab-ci.yml`) bekommt Timeouts: `--connect-timeout 15`
  und `--max-time 900`, damit der CI-Job bei hängendem Endpunkt nicht endlos
  wartet (900 s liegt über der serverseitigen Deploy-Dauer; kein Retry, um
  Doppel-Deploys auszuschließen).
- View-Rollup schreibt die Tagesdaten per `executemany` in einem Rutsch
  (view_daily/view_referer/view_collected) statt Zeile für Zeile.

## [4.6.16] — 2026-10-21

### Accessibility
- Custom-Select-Dropdowns sind jetzt tastaturbedienbar und mit ARIA ausgezeichnet:
  Trigger als `role=button` (Tab-Fokus, Enter/Space/Pfeil öffnet), Optionen als
  `role=option` in einer `listbox` mit Pfeil-/Home-/End-/Enter-/Esc-Navigation
  und `aria-selected`/`aria-expanded`. Sichtbarer Fokusring. Maus-Verhalten
  unverändert.
- Klickbare Nicht-Buttons fokussier- und per Tastatur auslösbar gemacht
  (HLS-Hilfe-Pill → `role=button`, Bereichs-Zeile in den Settings → `role=link`,
  jeweils mit Enter-/Space-Handler).
- Hover-Tooltips (Aufrufe/Referer) öffnen jetzt auch per Tastatur-Fokus
  (`:focus-within`) und per Tap/Klick (Toggle mit `aria-expanded`), schließen
  bei Klick außerhalb oder Escape — vorher nur Hover.

## [4.6.15] — 2026-10-21

### Changed
- `health/detailed` startet den `ffmpeg -version`-Check nicht mehr bei jedem
  Aufruf, sondern cacht das Ergebnis 60 s (Monitoring kann häufig pollen, ohne
  pro Aufruf einen Prozess zu starten).
- `stats.html` pollt `/worker/status` nicht mehr im Hintergrund-Tab
  (`document.hidden`) und aktualisiert bei Rückkehr sofort.
- SSE-Fortschritt (`/events/{id}`) hält die blockierende DB-Abfrage über
  `asyncio.to_thread` aus dem Event-Loop heraus.

## [4.6.14] — 2026-10-21

### Changed
- Build-Stand-Karte in den Settings hübscher: ausgerichtetes Label/Wert-Raster,
  SHA als Chip (Sand/Sage bzw. Dark-Tokens), lokal formatierte Build-Zeit statt
  rohem ISO-String, grüner Haken bei Gleichstand, roter Chip + Warnung bei Drift.
  In hell und dunkel geprüft.

## [4.6.13] — 2026-10-21

### Changed
- Übersicht holt Renditions + Dateigrößen nicht mehr bei jedem Seitenaufruf vom
  Dateisystem (bisher: pro Video ein `master.m3u8`-Read plus pro Rendition ein
  Verzeichnis-Walk). Der Worker persistiert die Daten beim Encode einmalig in
  `videos.renditions_meta` (JSON); die Übersicht liest nur noch die DB. Für
  Bestandsvideos ohne Meta gibt es ein einmaliges Hintergrund-Backfill beim
  App-Start und weiterhin einen Dateisystem-Fallback.

### Added
- Tests für `compute_renditions_meta` (Worker) und `compute_meta_from_fs` (App).

## [4.6.12] — 2026-10-21

### Added
- Build-Stand-Anzeige in den Settings: App und Worker backen beim Image-Build
  ihren git-SHA + Build-Zeit ein (compose build-args, von `deploy.sh` gesetzt).
  Der Worker meldet seinen Stand per `worker_heartbeat` in die DB; die
  Settings-Seite zeigt beide und warnt, wenn der Worker auf einem älteren Build
  läuft als die App (typisch, wenn er unter `WORKER_BUILD_ONCE` nicht neu
  gebaut wurde). Bewusst nur Anzeige/Warnung — kein Rebuild-Knopf (die App
  bekäme sonst Docker-Socket-Zugriff). `/worker/status` liefert die Felder mit.

## [4.6.11] — 2026-10-21

### Fixed
- compose: invertierte `depends_on`-Richtung bereinigt — `postgres` hängt von
  nichts mehr ab, `app` nur noch von `postgres` (vorher beide fälschlich von
  `public`/Nginx).
- `deploy.sh` lädt die Nginx-Konfig nach dem Deploy neu (`nginx -t` zum
  Validieren, dann grazil `nginx -s reload`). Nötig, weil der `public`-Container
  seit dem `down`-losen Deploy oben bleibt und eine geänderte `default.conf`
  sonst nicht mehr griffe; eine ungültige Config wird erkannt und der Reload
  übersprungen (alte Config bleibt aktiv).

## [4.6.10] — 2026-10-21

### Fixed
- Worker-Subprozesse haben jetzt Timeouts, damit ein hängender Aufruf nicht
  den ganzen Worker blockiert (bei `MAX_PARALLEL_JOBS=1`): `ffprobe` (60s),
  Audio-Preflight (120s), Poster/Thumbnails (120s) — alle env-konfigurierbar.
  Der eigentliche Encode bekommt kein Wall-Clock-Limit, sondern einen
  Fortschritts-Stall-Watchdog (`ENCODE_STALL_SECONDS`, Default 1800s): bewegt
  sich der Fortschritt so lange nicht, gilt ffmpeg als hängend und wird gekillt.

### Added
- Tests für die Subprozess-Timeouts (ffprobe/Audio-Preflight liefern bei
  Timeout sauber None bzw. (False, …)).

## [4.6.9] — 2026-10-21

### Security
- CSRF-Prüfung ist jetzt fail-closed: zustandsändernde Requests (POST/PUT/
  DELETE/PATCH) ohne passenden `Origin`- oder `Referer`-Header werden
  abgelehnt (vorher durchgelassen). Moderne Browser senden bei diesen
  Methoden immer einen `Origin`; es gibt keine Server-zu-Server-POSTs an die
  App (der Worker spricht nur mit der DB), daher kein legitimer Aufruf betroffen.

### Added
- Tests für die CSRF-Middleware (passender/fehlender/falscher Origin bzw.
  Referer, GET bleibt ungeprüft).

## [4.6.8] — 2026-10-21

### Fixed
- View-Rollup bucketet Aufrufe jetzt zeitzonenrichtig: `_parse_log_line` liest
  den Offset (z. B. `+0200`) aus jeder Logzeile mit, rechnet den Zeitpunkt in
  `LOCAL_TZ` (Europe/Berlin) um und bucket erst dann nach lokalem Kalendertag.
  Fenster-/„heute"-/Finalisierungs-Logik rechnet ebenfalls in `LOCAL_TZ` statt
  UTC. Behebt das Off-by-one um Mitternacht — unabhängig davon, in welcher
  Zeitzone NPM seine Logs schreibt (keine Annahme mehr). Bestehende,
  finalisierte Tage bleiben erhalten (kein Rollup-Reset).

### Added
- Tests für die Zeitzonen-Bucketing-Grenzen (UTC-Log spät abends → nächster
  lokaler Tag, identischer Zeitpunkt mit Berlin-Offset, Sommer-/Winter-DST).

## [4.6.7] — 2026-10-21

### Changed
- `/referers` stößt den Rollup bei Zugriff nur noch **im Hintergrund** an
  (`_trigger_rollup_async`), statt den bis zu 120s langen zgrep-Scan synchron
  im Request laufen zu lassen. Die DB-Zahlen gehen sofort raus, die
  Auffrischung erscheint beim nächsten Poll. Ein Debounce verhindert, dass pro
  Request ein Thread entsteht; der nicht-blockierende Lock fängt Doppelläufe ab.

### Added
- Tests für `_trigger_rollup_async` (Hintergrundlauf bei veralteten Daten,
  Skip bei frischen Daten, Debounce bei schnellen Mehrfachzugriffen).

## [4.6.6] — 2026-10-21

### Changed
- `deploy.sh` ohne `docker compose down`: `up -d --build` ersetzt nur Container
  mit geändertem Image/Config, der öffentliche Nginx und die DB bleiben
  durchgehend oben — kein Zuschauer-Abriss mehr während des Deploys. Im
  `WORKER_BUILD_ONCE`-Pfad wird der Worker nicht neu gestartet, ein laufendes
  Encode überlebt einen App-Deploy.

### Fixed
- `deploy.sh` ist jetzt in `{ }` gekapselt, damit bash das Skript vollständig
  parst, bevor `git reset --hard` es ggf. unter sich austauscht.

## [4.6.5] — 2026-10-21

### Added
- Tests fürs View-Rollup-Parsing und die Cache-Control-Middleware
  (`tests/test_rollup.py`, `tests/test_cache_headers.py`): Datum-/Video-ID-/
  Referer-Zerlegung inkl. „nur master.m3u8 zählt"-Regel, http→https, Query-
  Strip, Port-Behandlung, Ignore-Domains; sowie no-cache für HTML,
  immutable für gehashte Assets, kurze TTL sonst.

### Changed
- `_collect_rollup` nutzt jetzt eine herausgezogene, reine Funktion
  `_parse_log_line` (verhaltensgleich) — dadurch isoliert testbar.

## [4.6.4] — 2026-10-21

### Fixed
- Diverse risikofreie Audit-Korrekturen: kaputte Anführungszeichen in der
  Empty-State-Karte (`index.html`), wirkungsloser Jinja-Escape bei Notizen
  (`{{ (v.note or '') | e }}`), `parse_master_playlist` IndexError-Guard,
  `copyToClipboard` ohne Fehler-Handler, Placeholder-Farbe mit Fallback,
  falscher Tooltip-Key am Sprach-Umschalter, hartcodiertes „Was ist HLS?"
  jetzt über i18n. Worker-/App-Schema gleichen `videos`-Spalten
  (`category_id`/`cpu_percent`/`disabled`) idempotent an (Fresh-DB-Race).

### Changed
- Doku (README, admin-docs DE/EN) auf Stand 4.6 gebracht (Zeitraum 30 statt
  4 Tage, Smile-Eyes-Design statt „Fire-themed", Version, Changelog-Highlights).

## [4.6.3] — 2026-10-21

### Changed
- CDN/Nginx: HLS-Playlists (`.m3u8`) werden jetzt mit `Cache-Control: no-cache`
  ausgeliefert (immer revalidiert), Segmente/Init/Poster/Previews mit
  `max-age=300` statt `immutable`. Dadurch sehen Zuschauer nach einem
  **Re-Encode** zeitnah (≤5 min) die neue Fassung, ohne hart neu zu laden;
  laufendes Playback bleibt durch die kurze Segment-Cache flüssig.

## [4.6.2] — 2026-10-21

### Changed
- Caching: HTML-Antworten werden jetzt mit `Cache-Control: no-cache`
  ausgeliefert (bei jedem Aufruf revalidiert), content-gehashte Assets
  (`/static/...?v=<hash>`) mit `public, max-age=31536000, immutable`. Dadurch
  greifen neue Deploys automatisch beim nächsten Seitenaufruf — ohne dass
  Betrachter hart neu laden oder den Cache leeren müssen.

## [4.6.1] — 2026-10-21

### Changed
- Stats: Aufrufe zählen jetzt **nur noch** die Manifest-Ladung (`master.m3u8`),
  nicht mehr zusätzlich die Embed-Seite (`/embed/`). Damit entfällt die
  Embed-Doppelzählung. Das View-Rollup wird beim Deploy **einmalig geleert**
  (Migration `views_rollup_rev`) und vom Collector frisch aus den Logs neu
  aufgebaut, damit keine alten, zu hohen Zahlen zurückbleiben.

## [4.6.0] — 2026-10-21

### Added
- Stats: Der Aufrufe-Badge zeigt für Videos **ab 100 Aufrufen** (im erfassten
  Zeitraum) ein Hover-Popup im Stil des Referer-Popups — mit Gesamtzahl und
  einem kleinen **Tagesverlauf-Graph** (Sparkline je Tag). Darunterliegende
  Videos behalten den einfachen Text-Hover. `/referers` liefert dazu
  `video_trend` je Video-ID.

## [4.5.3] — 2026-10-21

### Fixed
- Stats: Der Aufrufe-Hover zeigte als Startdatum den **globalen** frühesten
  Aufruf-Tag (frühester Tag *irgendeines* Videos im 30-Tage-Fenster) — bei
  jungen Videos also ein viel zu altes Datum. Jetzt wird **pro Video** der
  erste Tag mit Aufrufen genommen (`video_from` je Video-ID).

## [4.5.2] — 2026-10-21

### Changed
- Stats: Aufrufe-Hover und Referer-Popup zeigen jetzt das **Startdatum** der
  vorhandenen Daten („Playlist-Aufrufe seit 20.10.2026") statt „letzte N Tage"
  — eindeutig für jedes Video, auch wenn erst 1–2 Tage Historie da sind, und
  ohne Singular/Plural-Stolperstein. `/referers` liefert dazu `period_from`.

## [4.5.1] — 2026-10-21

### Changed
- Stats: Die Aufruf-Labels zeigen den **tatsächlich abgedeckten Zeitraum**
  statt pauschal „30 Tage" — solange die Historie noch wächst (z. B. „letzte
  6 Tage"), bis 30 erreicht sind. `/referers` liefert dazu `period_days`.

### Fixed
- UI: Der Aufrufe-Badge (z. B. „4 Aufrufe") hat jetzt denselben Pointer-Cursor
  wie der Site-Badge.

## [4.5.0] — 2026-10-21

### Added
- Aufruf-Statistik jetzt über **30 Tage** (statt 4) aus einem persistenten
  DB-Rollup (`view_daily`/`view_referer`), unabhängig von der NPM-Log-Rotation.
  Ein Hintergrund-Sammler schreibt die Tageswerte ≥1×/Stunde in die DB — auch
  ohne Zugriff. Bei Zugriff aktualisiert `/referers` den heutigen Tag
  zusätzlich auf ≤10 min. Die Logs werden dadurch nicht mehr bei jedem Aufruf
  über das ganze Fenster neu geparst; finalisierte Tage sind in
  `view_collected` markiert.

## [4.4.1] — 2026-10-21

### Changed
- UI: Seitenhintergrund ist jetzt **flach** in der Smile-Eyes-Hintergrundfarbe
  (hell Paper `#F8F5F2`, dunkel `#0b0f1a`) statt des bisherigen Farbverlaufs
  mit Orange-/Navy-Schimmer. Der Orange-Rot-Feuereffekt bleibt als Akzent.

## [4.4.0] — 2026-10-21

### Changed
- UI: Farbwelt auf das **Smile Eyes Design** angeglichen. Kühle/blaustichige
  Flächen, Linien und Fortschritts-Töne weichen Paper/Sand/Sage/Navy (hell)
  bzw. den Smile-Eyes-Dark-Tokens (`#0b0f1a`/`#131a2b`/`#eeeef1`/`#1e2d44` …).
  Kopfzeilen-Links in Paper, Hover/aktiv in Gelb. Sekundär-Buttons und
  Success-/Danger-Töne angeglichen; `color-scheme: dark` für Formularfelder.
  **Der Orange-Rot-Feuereffekt und die Orange-Highlights bleiben unverändert.**

## [4.3.2] — 2026-10-21

### Fixed
- Suchfeld zeigte nach dem Laden fälschlich einen Rendition-Namen (z. B.
  „360p") statt leer bzw. des Suchbegriffs. Ursache: In der Video-Liste
  überschrieb die Renditions-Schleife die Such-Variable `q` mit dem
  Rendition-Namen (`q = r["playlist"][:-5]`). Dadurch landete der letzte
  Rendition-Name im Suchfeld (`"q": q`) und im Treffer-Highlighting. Die
  Schleifen-Variable heißt jetzt `rname`, `q` bleibt der echte Suchbegriff.

## [4.3.1] — 2026-10-21

### Removed
- UI: Login-Splash (die animierte Flamme beim ersten Seitenaufruf nach dem
  Login) entfernt — Markup, JS und CSS raus. Die Grafik `flame-play.svg`
  bleibt erhalten, weil sie weiterhin als Flamme im Kopfzeilen-Logo dient.

## [4.3.0] — 2026-10-21

### Fixed
- Worker: xHE-AAC/USAC-Tonspuren ließen den nativen ffmpeg-USAC-Decoder bei
  manchen Dateien abstürzen (`Terminating thread with return code -1145393733`),
  der Job scheiterte dann in der Pre-Flight-Prüfung. Die Tonspur wird jetzt
  mit Fraunhofers **libfdk_aac** dekodiert (dem zuverlässigen xHE-AAC-Decoder,
  seit FDKv2), nicht mehr mit dem experimentellen nativen Decoder.

### Changed
- Worker-Image: ffmpeg wird jetzt selbst gebaut (mit
  `--enable-libfdk-aac --enable-nonfree`), da libfdk_aac nicht GPL-kompatibel
  ist und in keinem fertigen Binary steckt. x264 und Fraunhofer FDK AAC kommen
  aus Debian (x264 aus `main`, fdk-aac aus `non-free`); nur der ffmpeg-Quellcode
  wird extern geladen (ffmpeg.org), an Version gepinnt und per sha256 verifiziert.
  Der Build prüft, dass der `libfdk_aac`-Decoder tatsächlich enthalten ist.
  (Der Image-Build dauert dadurch spürbar länger.)
- Worker: Nur AAC-Tonspuren (inkl. xHE-AAC) werden per `-c:a libfdk_aac`
  dekodiert; andere Codecs bleiben beim Standard-Decoder. Enkodiert wird
  weiterhin mit dem nativen AAC-LC-Encoder.

## [4.2.4] — 2026-10-20

### Changed
- Worker: deutlich schnelleres Encoding. Statt vier getrennter ffmpeg-Läufe
  (Quelle wurde 4× dekodiert) wird jetzt in **einem** Lauf dekodiert und per
  `split`-Filter auf alle Renditions verteilt — Dateinamen und Master-Playlist
  bleiben unverändert.
- Worker: x264-Preset von `slow` auf `fast` gesenkt und über `preset` in
  `config/ladder.yml` konfigurierbar gemacht.

### Fixed
- Worker: Fortschrittsanzeige basiert jetzt auf ffmpegs `-progress`
  (enkodierte Zeit / Gesamtdauer) — eine glatte, genaue Anzeige statt der
  bisherigen stufigen Schätzung pro Rendition.

## [4.2.3] — 2026-10-20

### Fixed
- Worker: xHE-AAC/USAC-Tonspuren konnten nicht dekodiert werden. Debians
  ffmpeg-Paket ist zu alt (`AAC USAC Mps212 is not implemented`) und erzeugte
  still stummen/kaputten Ton, während der Job trotzdem als `ready` galt.
  Das Worker-Image nutzt jetzt eine aktuelle statische ffmpeg-9.0-Binary
  (BtbN, GPL, nativer xHE-AAC-Decoder), per sha256 verifiziert.

### Changed
- Worker: Encode läuft mit `-strict experimental`, damit der native
  xHE-AAC-Decoder (Mps212 ist dort als experimentell markiert) greift.

### Added
- Worker: Pre-Flight-Prüfung der Tonspur vor dem Encode. Ist der Ton nicht
  dekodierbar, wird der Job sauber als `failed` mit klarer Meldung markiert,
  statt ein Ergebnis mit kaputtem Ton zu liefern.

## [4.2.2] — 2026-04-19

### Fixed
- Tests: resolve `templates/` and `static/` paths from the app module
  (via `__file__`) instead of hardcoded `/app` container paths. Tests now
  pass outside the container (local dev, GitHub Actions).
- Tests: drop `fastapi.staticfiles` mock — the real `StaticFiles` works
  now that the path is correct, and the MagicMock couldn't be `await`ed
  by Starlette.

## [4.2.1] — 2026-04-19

### Security
- python-multipart 0.0.20 → 0.0.26 (HIGH: arbitrary file write, MEDIUM: DoS)
- jinja2 3.1.5 → 3.1.6 (MEDIUM: sandbox breakout via attr filter)

### Changed
- Python 3.12 → 3.14 (app + worker Dockerfiles, CI)
- fastapi 0.115.7 → 0.136.0
- uvicorn 0.34.0 → 0.44.0
- psycopg 3.2.6 → 3.3.3, psycopg-pool 3.2.6 → 3.3.0
- pyyaml 6.0.2 → 6.0.3
- pytest 8.3.5 → 9.0.3
- valkey/valkey 8-alpine → 9-alpine
- actions/checkout v4 → v6, actions/setup-python v5 → v6
- Dependabot now groups updates into security + minor/patch PRs per ecosystem

### Fixed
- `TemplateResponse` calls updated to the new Starlette signature
  `(request, name, context)` — the old form was deprecated and broke with the
  FastAPI 0.136 / Starlette 0.45+ bump
- GitHub Actions CI: `UPLOAD_DIR` / `HLS_DIR` point to `/tmp` so the GitHub
  runner can write the data directories

## [4.2] — 2026-04

### Security
- HTTP security headers (X-Frame-Options, X-Content-Type-Options, Referrer-Policy, Permissions-Policy)
- CSRF protection via Origin/Referer validation
- Health endpoint no longer exposes internal paths
- SRI integrity hashes on CDN scripts (HLS.js)
- Removed Google Fonts dependency — system fonts only (GDPR compliant)

### Added
- Worker healthcheck via touchfile (`/tmp/.worker_alive`)
- Brand logo with fire-gradient animation (60s, clock-synced)
- DE/EN architecture diagrams (SVG + PNG for blog use)

### Changed
- Encoding progress weighted by rendition height (more accurate ETA)
- Worker heartbeat + CPU display also during encoding (not just idle)
- All UI actions update the DOM in place — no full page reload anymore
- Re-encode button disabled on click, cancel button replaces actions immediately
- Pagination: dropdown opens upward in bottom pagination bar
- Search field aligned with video title column
- Footer order: Version · Copyright · Links

### Fixed
- Custom poster preserved across re-encode
- Empty state on `/` properly styled inside a card
- Re-encode double-click protection (backend rejects if already queued/encoding)

### Removed
- Icon font (`icons.woff2`) — replaced with inline SVGs (copyright-clean)
- Scroll-to-top button (was always invisible)
- `LOGO_INVERS_URL` env var — only `LOGO_URL` remains

## [4.0] — 2026-04

### Added
- Open-source release: all branding configurable via environment variables
- `.env.example` and `oauth2-proxy.env.example` as configuration templates
- i18n: German + English with header toggle
- Monitoring endpoint `/health/detailed` with subsystem checks
- 55+ automated tests (unit + API + security)
- Embed player: favicon, dynamic tab title, hover previews (960px)
- Documentation: admin handbook, user guide, architecture diagrams

### Changed
- Full rename: Departments → Categories (DB schema, API, CSS, JS, templates, tests)
- DB credentials moved from `docker-compose.yml` to `.env`
- CSS variable `--se-blue` renamed to `--primary`
- All hardcoded domains, logos, company names removed from code

## [3.x] — 2026-04

- Categories with filter functionality
- Custom HTML dropdowns (flame style)
- Statistics page with pie chart, trend graph, worker status
- Referer analysis from NPM logs
- Activity log
- Embed player with oEmbed and hover previews
- SSE instead of polling for encoding progress
- Dark/Light/Auto theme toggle
- Video disable/enable
- Custom poster from any video frame (ffmpeg from original)
- Search suggestions (autocomplete)
- Modular code split (db, helpers, routes)
- Initial security audit (XSS, path traversal, rate limiting)

## [2.0] — 2026-02

- CMAF/fMP4 HLS encoding
- Atomic re-encode (no downtime)
- FIFO queue
- Admin UI with dark mode
