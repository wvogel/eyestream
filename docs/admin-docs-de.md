# Eyestream — IT-Dokumentation (v4.6)

## Repository

- GitLab: [gitlab.example.com/it/eyestream](https://gitlab.example.com/it/eyestream)
- SSH: `ssh://git@gitlab.example.com:2222/it/eyestream.git`

## Architektur

Videos werden über **video-admin.example.com** hochgeladen, in einem zentralen Storage abgelegt und zum Encoding gequeued. Ein separater Worker encodiert asynchron in mehrere HLS-Qualitätsstufen. Die Auslieferung erfolgt statisch über **video.example.com**.

Status, Metadaten und Konfiguration liegen in PostgreSQL. Die Admin-Oberfläche ist per Entra-ID SSO abgesichert. Encoding und Web-UI sind entkoppelt — der öffentliche Nginx läuft unabhängig weiter.

![Architektur-Diagramm](architecture-de.svg)

## Services

| Service | Container | Funktion |
|---------|-----------|----------|
| `app` | FastAPI | Admin-UI, API, SSE-Fortschritt |
| `worker` | ffmpeg (selbst gebaut, libfdk_aac) | Encoding-Pipeline, Preview-Thumbnails, Heartbeat |
| `public` | Nginx | HLS-Auslieferung, Embed-Player, oEmbed |
| `postgres` | PostgreSQL 18 | Datenbank |
| `valkey` | Valkey 9 | Session-Store für OAuth2-Proxy |
| `oauth2-proxy` | OAuth2-Proxy | Entra-ID SSO |

## Zugriffe

### video.example.com (Public)

Ohne Auth. Liefert HLS-Streams, Poster, Preview-Thumbnails, Embed-Player und oEmbed-Endpoint.

- Streaming: `https://video.example.com/{id}/master.m3u8`
- Poster: `https://video.example.com/{id}/poster.jpg`
- Embed: `https://video.example.com/embed/{id}`
- oEmbed: `https://video.example.com/oembed?url=...`

### video-admin.example.com (Auth)

Entra-ID SSO. Freigegebene Gruppen konfigurierbar via `OAUTH2_PROXY_ALLOWED_GROUPS` in `oauth2-proxy.env`.

## Modulstruktur

```
app/
  main.py              Entrypoint, Lifespan, Middleware
  db.py                Schema, Migrationen, Connection Pool
  helpers.py           Hilfsfunktionen, Konstanten, APP_VERSION
  routes/
    videos.py          Video-CRUD, SSE, Poster, Player-Proxy, Download
    settings.py        Einstellungen, Stats, Categories
    misc.py            Health, Activity, Suche, Referer
  templates/           Jinja2-Templates
  static/
    base.css           Variablen, Header, Footer, Buttons, Pagination
    components.css     Video-Cards, Player, Overlays, Modals
    pages.css          Upload, Settings, Stats
    app.js             Client-JS

worker/
  Dockerfile           ffmpeg aus Quellen (libfdk_aac, --enable-nonfree)
  worker.py            Encoding (Single-Pass), Previews (320px + 960px), Heartbeat

nginx-public/
  default.conf         Nginx-Config mit oEmbed
  embed.html           Embed-Player mit Hover-Previews

config/ladder.yml      Encoding-Ladder (Renditions, Preset, Segmentlänge)
docker-compose.yml     Service-Definitionen
deploy.sh              Deploy-Skript (per Webhook getriggert)
```

## Admin-Oberfläche

### Video-Übersicht (`/`)

> **Screenshot-Vorschlag:** Video-Übersicht im Dark Mode mit mehreren Video-Cards, Pagination und Suchleiste.

- Suche über Titel, Notizen und Bereichsnamen (mit Vorschlägen)
- Filter nach Bereich (Custom-Dropdown)
- Konfigurierbare Einträge pro Seite (10/20/50/100/Alle, persistent)
- Poster mit Badges: Ready, Dauer, Aufrufe (30 Tage), Referer-Sites
- Hover-Preview: 6 Thumbnails rotieren (320px)
- Inline-Editing: Titel (Doppelklick oder Stift), Notiz (contenteditable mit Suchtreffer-Highlighting)
- Bereichszuweisung per Custom-Dropdown (Feuer-Optik)
- Aktionen: Re-Encode, Deaktivieren/Aktivieren (Doppelbestätigung), Löschen (mit Titel-Anzeige), Download (Original + einzelne Qualitäten, mit Dateigröße)
- Encoding-Fortschritt: SSE statt Polling, CPU-Flammen-Overlay auf dem Poster

### Video-Player

> **Screenshot-Vorschlag:** Inline-Player mit "Vorschaubild setzen"-Button oben.

- HLS.js Adaptive Bitrate (1080p/720p/480p/360p)
- Poster setzen: Video pausieren, Button klickt, ffmpeg extrahiert Frame aus Original (kein Canvas-Capture)

### Download

Admin-only, kein öffentlicher Zugriff:

- **Original** — `GET /video/{id}/download/original` (verlustfreie Ausgangsdatei)
- **Einzelne Qualität** — `GET /video/{id}/download/{quality}` (eigenständiges faststart-MP4, aus HLS remuxed)

Die Übersicht zeigt je Option die Dateigröße; Downloads werden im Aktivitätslog erfasst.

### Upload (`/upload`)

> **Screenshot-Vorschlag:** Upload-Seite mit Drag & Drop Zone und Bereichsauswahl.

- Drag & Drop oder Datei-Auswahl
- Bereich-Pflichtfeld (letzter Bereich wird gemerkt)
- Video-Dauer wird vor Upload angezeigt
- Upload-Fortschritt mit Flammen-Animation
- Navigation-Warnung bei laufendem Upload

### Statistiken (`/stats`)

> **Screenshot-Vorschlag:** Stats-Seite mit 4 Kacheln, Kuchendiagramm und Trend-Graph.

4-Spalten-Grid: Videos (Anzahl + Status), Gesamtdauer, Encoding-Faktor, Worker-Status (CPU%, Live-Update alle 5s).

- Kuchendiagramm: Uploads/HLS/System/Frei
- Bereiche: interaktiv sortierbar (Name = alphabetisch, Bars = nach Anzahl), persistent in localStorage
- Trend-Graph: Playlist-Aufrufe der letzten 30 Tage (SVG-Liniendiagramm)
- Top-Referer: Domains mit Hit-Counts
- Warnungen: Disk >90%, verwaiste Upload-Dateien (aufklappbar)

### Einstellungen (`/settings`)

> **Screenshot-Vorschlag:** Settings-Seite mit Bereichen und Referer-Ausschlüssen.

- Bereiche: CRUD, klickbar zur gefilterten Übersicht
- Referer-Ausschlüsse: Domain-Patterns (Teilübereinstimmung), Seeds via `REFERER_IGNORE_SEEDS`

### Aktivitätslog (`/activity`)

> **Screenshot-Vorschlag:** Aktivitätslog mit farbigen Action-Badges.

Protokolliert: Upload, Delete, Rename, Notiz, Bereich, Poster, Re-Encode, Deaktivieren/Aktivieren, Download. Farbige Badges, paginiert, Auto-Cleanup nach 90 Tagen.

## Embed-Player

```
https://video.example.com/embed/{id}
```

- Poster mit Hover-Previews (960px, 6 Thumbnails)
- Click-to-Play HLS-Streaming
- oEmbed-Discovery für Outline Wiki (automatisches Rich-Embed)
- Deaktivierte Videos: "Dieses Video ist nicht verfügbar."

## Deaktivierung

Deaktivierte Videos:
- HLS-Verzeichnis wird zu `.disabled_{id}` umbenannt
- Public Nginx: 404 (Streaming, Embed, Poster)
- Admin: Vollzugriff (Player, Poster setzen, Re-Encode) über App-Proxy `/video/{id}/file/...`
- Schraffierter Hintergrund + "DEAKTIVIERT"-Overlay in der Übersicht

## Encoding

CMAF/fMP4 HLS mit 4 Renditions (1080p/720p/480p/360p). Konfiguration in `config/ladder.yml` (Renditions, `preset`, Segmentlänge).

**Single-Pass:** Die Quelle wird in **einem** ffmpeg-Lauf dekodiert und per `split`-Filter auf alle Renditions verteilt (statt vier getrennter Läufe). x264-Preset `fast`.

**Audio (xHE-AAC):** Der Worker baut ffmpeg aus Quellen mit Fraunhofers **libfdk_aac** (`--enable-nonfree`), weil der native ffmpeg-Decoder bei manchen xHE-AAC/USAC-Tonspuren abstürzt. AAC-Spuren (inkl. xHE-AAC) werden per `-c:a libfdk_aac` dekodiert und als AAC-LC encodiert. Ein Pre-Flight prüft vor dem Encode die Dekodierbarkeit — nicht dekodierbare Tonspuren lassen den Job sauber mit klarer Meldung scheitern statt stummen/kaputten Ton zu liefern.

Ablauf:
1. Upload → `status='queued'`
2. Worker pickt Job → Early-Poster in `final_dir`
3. Pre-Flight Audio-Check → Single-Pass-Encode in `tmp_dir`, Fortschritt via ffmpeg `-progress` → DB → SSE
4. Preview-Thumbnails (6× 320px + 6× 960px)
5. Atomarer Directory-Swap (rename, kein Downtime-Fenster)
6. `status='ready'`

Worker-Heartbeat: Schreibt alle 5s Status + CPU% in `worker_heartbeat`-Tabelle.

## Performance & Caching

| Ressource | Cache/Intervall |
|-----------|----------------|
| Referer-Analyse (zgrep) | 10 min |
| Disk-Stats (du -sb) | 10 min |
| Worker-Status Poll | 5s |
| SSE Encoding-Updates | 3s |
| Worker Progress-Write | 2s |
| Worker Idle-Loop | 5s |
| Poster-Extraktion | 5s Cooldown/Video |

## Deployment

Ausgerollt wird ein Release: ein Tag `vX.Y.Z` (ein Push auf `main` lässt nur die Prüfungen laufen). Die Pipeline des Tags baut App- und Worker-Image einmal, schiebt sie als `<Repository>/{app,worker}:vX.Y.Z` in die Registry und ruft danach den Webhook, der auf dem Host `deploy.sh` ausführt:

```bash
git fetch --tags origin main && git reset --hard origin/main
docker pull <DEPLOY_IMAGE>/{app,worker}:vX.Y.Z   # jüngstes Release-Tag
docker tag  … eyestream-{app,worker}:latest
docker compose up -d --remove-orphans --no-build                  # kein `down`: public + DB bleiben oben
```

- **`DEPLOY_IMAGE`** (`.env`, z. B. `registry.example.org/it/eyestream`): Repository der Release-Images. Der Server muss an der Registry angemeldet sein (`docker login` als root). Schlägt ein Pull fehl, bleibt die laufende Version oben. Images früherer Releases räumt `deploy.sh` weg.
- **Ohne `DEPLOY_IMAGE`** baut der Server die Images wie bisher selbst (`docker compose up -d --build`, mit Layer-Cache; ffmpeg wird nur neu kompiliert, wenn sich `worker/Dockerfile` ändert).
- **`WORKER_BUILD_ONCE=true`** (`.env`): existiert das Worker-Image (`<DEPLOY_IMAGE>/worker:latest`, ohne `DEPLOY_IMAGE` `localhost/eyestream/worker:latest`) schon, bleibt es (weder Pull noch Build) und der Worker wird nicht neu gestartet — ein laufendes Encode überlebt den Deploy. Neues Image erzwingen: `docker image rm <DEPLOY_IMAGE>/worker:latest`, dann deployen.
- **Pipeline:** Der Image-Job braucht einen Runner mit dem Tag `image-build` (Docker-Executor mit Docker-Socket des Hosts) und `v*` als geschützten Tag; die `DEPLOY_WEBHOOK*`-Variablen sind geschützt.

Versionierung: `APP_VERSION` in `app/helpers.py` und das Release-Tag `vX.Y.Z` tragen dieselbe Nummer.

## Umgebungsvariablen

| Variable | Default | Beschreibung |
|----------|---------|-------------|
| `DB_HOST` | `postgres` | PostgreSQL Host |
| `UPLOAD_DIR` | `/data/uploads` | Upload-Verzeichnis |
| `HLS_DIR` | `/data/hls` | HLS-Ausgabe |
| `NPM_LOG_DIR` | `/data/npm-logs` | NPM-Logs (readonly) |
| `NPM_SITE_ID` | *(leer)* | NPM Proxy-Host-ID (eine Logdatei je Proxy-Host) |
| `NPM_SITE_HOST` | *(leer)* | Öffentlicher Hostname, für NPMplus (gemeinsames `access.log`) |
| `REFERER_IGNORE_SEEDS` | `localhost` | Referer-Ausschlüsse (Domains/Muster) |
| `WORKER_BUILD_ONCE` | `false` | Vorhandenes Worker-Image behalten statt neu ziehen/bauen |
| `DEPLOY_IMAGE` | *(leer)* | Repository der Release-Images (Registry/Pfad ohne Tag); leer = lokal bauen |
| `MAX_UPLOAD_BYTES` | `10737418240` | Max. Upload (10 GB) |

## Website-Integration

### Standard-Player (Video.js)

```html
<link href="https://vjs.zencdn.net/8.10.0/video-js.css" rel="stylesheet" />
<video
  class="video-js vjs-default-skin"
  controls
  preload="metadata"
  poster="https://video.example.com/{id}/poster.jpg"
  data-setup='{"fluid": true}'>
  <source src="https://video.example.com/{id}/master.m3u8"
          type="application/x-mpegURL">
</video>
<script src="https://vjs.zencdn.net/8.10.0/video.min.js"></script>
```

### Hero-Player (Autoplay, stummgeschaltet)

```html
<video
  class="video-js vjs-default-skin"
  autoplay muted loop playsinline
  preload="auto"
  poster="https://video.example.com/{id}/poster.jpg"
  data-setup='{"fluid": true, "controls": false}'>
  <source src="https://video.example.com/{id}/master.m3u8"
          type="application/x-mpegURL">
</video>
```

### Poster-URL ableiten

`master.m3u8` durch `poster.jpg` ersetzen:
`https://video.example.com/40/master.m3u8` → `https://video.example.com/40/poster.jpg`

## Monitoring

### Health-Check

`GET /health` — Einfacher Check, gibt `{"status": "ok"}` zurück.

### Detaillierter Health-Check

`GET /health/detailed` — Prüft alle Subsysteme:

| Check | Prüft |
|-------|-------|
| `database` | SQL-Verbindung |
| `upload_dir` | Existenz + Schreibrechte |
| `hls_dir` | Existenz + Schreibrechte |
| `worker` | Heartbeat-Alter, Status, CPU% |
| `ffmpeg` | Verfügbarkeit |
| `disk` | Belegung, Warnung bei >90% |
| `videos` | Counts (total, ready, encoding, queued, disabled) |
| `npm_logs` | Logdateien der Installation vorhanden |

Antwort:
```json
{
  "status": "ok",
  "version": "Version 4.8.0",
  "checks": {
    "database": {"status": "ok"},
    "worker": {"status": "ok", "worker_status": "idle", "last_seen_seconds_ago": 3, "cpu_percent": 12},
    "disk": {"status": "ok", "used_percent": 42.3, "free_gb": 873.7},
    "videos": {"total": 95, "ready": 92, "encoding": 0, "queued": 0, "disabled": 3},
    ...
  }
}
```

`status` ist `"ok"` oder `"degraded"` (wenn ein Check fehlschlägt).

### Worker-Status

`GET /worker/status` — Live-Status des Workers (CPU%, Heartbeat-Alter). Wird auf der Stats-Seite alle 5s gepollt.

## Tests

```bash
pip install -r tests/requirements-test.txt
pytest tests/ -v
```

~130 Tests:
- **Helper-Unit-Tests** (`test_main_helpers.py`): format_duration, parse_streams, highlight, validate_upload, copy_with_size_limit
- **Worker-Unit-Tests** (`test_worker_helpers.py`): codecs_for_profile, width_from_height, count_segments, audio_decoder_args
- **API-Integration-Tests** (`test_api.py`): Smoke-Tests für alle Seiten und Endpoints, Validierung, Security (Path Traversal, große IDs), Pagination, Monitoring
- **Download-Tests** (`test_download.py`): Original- und Qualitäts-Download, Remux, Validierung
- **Asset-Tests** (`test_assets.py`): Cache-Busting der statischen Assets

## Changelog

Vollständige Historie: [`CHANGELOG.md`](../CHANGELOG.md) im Repo. Highlights:

- **v4.6** — Aufrufe zählen nur noch `master.m3u8` (keine Embed-Doppelzählung); Hover-Popup mit Tagesverlauf-Graph ab 100 Aufrufen; HTML `no-cache` + content-gehashte Assets `immutable`; HLS-Playlists `no-cache`, Segmente kurz gecacht
- **v4.5** — Aufruf-Statistik über **30 Tage** aus einem persistenten DB-Rollup (Hintergrund-Sammler ≥1×/Std., bei Zugriff heutiger Tag ≤10 min)
- **v4.4** — UI an das **Smile Eyes Design** angeglichen (Farben: Paper/Sand/Sage/Navy, Dark-Tokens, Header-Hover Gelb); der Orange-Rot-Feuereffekt und die Orange-Highlights bleiben
- **v4.3** — Worker baut ffmpeg mit **libfdk_aac** (xHE-AAC/USAC zuverlässig dekodiert); **Single-Pass-Encoding** (Quelle einmal dekodieren, `split`-Filter) + Preset `fast`; Login-Splash entfernt; optionales `WORKER_BUILD_ONCE`; Deploy mit Layer-Cache
- **v4.2** — Security-Header, CSRF-Schutz, SRI-Hashes, Google Fonts entfernt (DSGVO); gewichtete Encoding-ETA; Python 3.14, Valkey 9; Icon-Font → inline SVGs; Video-Download; Content-Hash-Cache-Busting
- **v4.0** — Open-Source-Release: Branding über Env-Variablen; Departments → Categories; DE/EN-i18n; Monitoring `/health/detailed`
- **v3.0** — Bereiche/Filter, Statistiken, Aktivitätslog, Embed-Player mit oEmbed, SSE, Dark/Light-Theme, Custom Poster
- **v2.0** — CMAF/fMP4 HLS, atomarer Re-Encode, FIFO-Queue, Admin-UI mit Dark Mode
