# Eyestream — IT Documentation (v4.6)

## Repository

- GitLab: [gitlab.example.com/it/eyestream](https://gitlab.example.com/it/eyestream)
- SSH: `ssh://git@gitlab.example.com:2222/it/eyestream.git`

## Architecture

Videos are uploaded via **video-admin.example.com**, stored in a central storage and queued for encoding. A separate worker encodes asynchronously into multiple HLS quality levels. Delivery is static via **video.example.com**.

Status, metadata and configuration live in PostgreSQL. The admin interface is secured via Entra ID SSO. Encoding and web UI are decoupled — the public Nginx keeps running independently.

![Architecture diagram](architecture-en.svg)

## Services

| Service | Container | Function |
|---------|-----------|----------|
| `app` | FastAPI | Admin UI, API, SSE progress |
| `worker` | ffmpeg (self-built, libfdk_aac) | Encoding pipeline, preview thumbnails, heartbeat |
| `public` | Nginx | HLS delivery, embed player, oEmbed |
| `postgres` | PostgreSQL 18 | Database |
| `valkey` | Valkey 9 | Session store for OAuth2 Proxy |
| `oauth2-proxy` | OAuth2 Proxy | Entra ID SSO |

## Access

### video.example.com (Public)

No auth. Serves HLS streams, posters, preview thumbnails, embed player and oEmbed endpoint.

- Streaming: `https://video.example.com/{id}/master.m3u8`
- Poster: `https://video.example.com/{id}/poster.jpg`
- Embed: `https://video.example.com/embed/{id}`
- oEmbed: `https://video.example.com/oembed?url=...`

### video-admin.example.com (Auth)

Entra ID SSO. Allowed groups configurable via `OAUTH2_PROXY_ALLOWED_GROUPS` in `oauth2-proxy.env`.

## Module Structure

```
app/
  main.py              Entrypoint, lifespan, middleware
  db.py                Schema, migrations, connection pool
  helpers.py           Helper functions, constants, APP_VERSION
  routes/
    videos.py          Video CRUD, SSE, poster, player proxy, download
    settings.py        Settings, stats, categories
    misc.py            Health, activity, search, referer
  templates/           Jinja2 templates
  static/
    base.css           Variables, header, footer, buttons, pagination
    components.css     Video cards, player, overlays, modals
    pages.css          Upload, settings, stats
    app.js             Client JS

worker/
  Dockerfile           ffmpeg from source (libfdk_aac, --enable-nonfree)
  worker.py            Encoding (single-pass), previews (320px + 960px), heartbeat

nginx-public/
  default.conf         Nginx config with oEmbed
  embed.html           Embed player with hover previews

config/ladder.yml      Encoding ladder (renditions, preset, segment length)
docker-compose.yml     Service definitions
deploy.sh              Deploy script (triggered via webhook)
```

## Admin Interface

### Video overview (`/`)

> **Screenshot suggestion:** Video overview in dark mode with several video cards, pagination and search bar.

- Search across titles, notes and category names (with suggestions)
- Filter by category (custom dropdown)
- Configurable items per page (10/20/50/100/All, persistent)
- Poster with badges: Ready, duration, views (30 days), referer sites
- Hover preview: 6 thumbnails rotate (320px)
- Inline editing: title (double-click or pencil), note (contenteditable with search-hit highlighting)
- Category assignment via custom dropdown (flame styling)
- Actions: re-encode, disable/enable (double confirm), delete (with title shown), download (original + individual qualities, with file size)
- Encoding progress: SSE instead of polling, CPU flame overlay on the poster

### Video player

> **Screenshot suggestion:** Inline player with "Set poster" button on top.

- HLS.js adaptive bitrate (1080p/720p/480p/360p)
- Set poster: pause video, click button, ffmpeg extracts frame from original (no canvas capture)

### Download

Admin-only, no public access:

- **Original** — `GET /video/{id}/download/original` (lossless source file)
- **Single quality** — `GET /video/{id}/download/{quality}` (standalone faststart MP4, remuxed from HLS)

The overview shows the file size per option; downloads are recorded in the activity log.

### Upload (`/upload`)

> **Screenshot suggestion:** Upload page with drag & drop zone and category selection.

- Drag & drop or file picker
- Category required (last category is remembered)
- Video duration shown before upload
- Upload progress with flame animation
- Navigation warning during an active upload

### Statistics (`/stats`)

> **Screenshot suggestion:** Stats page with 4 tiles, pie chart and trend graph.

4-column grid: videos (count + status), total duration, encoding factor, worker status (CPU%, live update every 5s).

- Pie chart: Uploads/HLS/System/Free
- Categories: interactively sortable (name = alphabetical, bars = by count), persistent in localStorage
- Trend graph: playlist views over the last 30 days (SVG line chart)
- Top referers: domains with hit counts
- Warnings: disk >90%, orphaned upload files (expandable)

### Settings (`/settings`)

> **Screenshot suggestion:** Settings page with categories and referer exclusions.

- Categories: CRUD, clickable to the filtered overview
- Referer exclusions: domain patterns (substring match), seeds via `REFERER_IGNORE_SEEDS`

### Activity log (`/activity`)

> **Screenshot suggestion:** Activity log with colored action badges.

Logs: upload, delete, rename, note, category, poster, re-encode, disable/enable, download. Colored badges, paginated, auto-cleanup after 90 days.

## Embed Player

```
https://video.example.com/embed/{id}
```

- Poster with hover previews (960px, 6 thumbnails)
- Click-to-play HLS streaming
- oEmbed discovery for Outline Wiki (automatic rich embed)
- Disabled videos: "This video is not available."

## Disabling

Disabled videos:
- HLS directory is renamed to `.disabled_{id}`
- Public Nginx: 404 (streaming, embed, poster)
- Admin: full access (player, set poster, re-encode) via app proxy `/video/{id}/file/...`
- Hatched background + "DISABLED" overlay in the overview

## Encoding

CMAF/fMP4 HLS with 4 renditions (1080p/720p/480p/360p). Configuration in `config/ladder.yml` (renditions, `preset`, segment length).

**Single-pass:** the source is decoded in **one** ffmpeg run and fanned out to all renditions via the `split` filter (instead of four separate runs). x264 preset `fast`.

**Audio (xHE-AAC):** the worker builds ffmpeg from source with Fraunhofer's **libfdk_aac** (`--enable-nonfree`), because the native ffmpeg decoder crashes on some xHE-AAC/USAC audio tracks. AAC tracks (incl. xHE-AAC) are decoded via `-c:a libfdk_aac` and encoded as AAC-LC. A pre-flight checks audio decodability before encoding — non-decodable tracks fail the job cleanly with a clear message instead of producing silent/broken audio.

Flow:
1. Upload → `status='queued'`
2. Worker picks job → early poster in `final_dir`
3. Pre-flight audio check → single-pass encode in `tmp_dir`, progress via ffmpeg `-progress` → DB → SSE
4. Preview thumbnails (6× 320px + 6× 960px)
5. Atomic directory swap (rename, no downtime window)
6. `status='ready'`

Worker heartbeat: writes status + CPU% to the `worker_heartbeat` table every 5s.

## Performance & Caching

| Resource | Cache/interval |
|----------|----------------|
| Referer analysis (zgrep) | 10 min |
| Disk stats (du -sb) | 10 min |
| Worker status poll | 5s |
| SSE encoding updates | 3s |
| Worker progress write | 2s |
| Worker idle loop | 5s |
| Poster extraction | 5s cooldown/video |

## Deployment

What rolls out is a release: a tag `vX.Y.Z` (a push to `main` only runs the checks). The tag's pipeline builds the app and worker images once, pushes them to the registry as `<repository>/{app,worker}:vX.Y.Z` and then calls the webhook, which runs `deploy.sh` on the host:

```bash
git fetch --tags origin main && git reset --hard origin/main
docker pull <DEPLOY_IMAGE>/{app,worker}:vX.Y.Z   # latest release tag
docker tag  … eyestream-{app,worker}:latest
docker compose up -d --remove-orphans --no-build                  # no `down`: public + DB stay up
```

- **`DEPLOY_IMAGE`** (`.env`, e.g. `registry.example.org/it/eyestream`): repository of the release images. The server must be logged in to the registry (`docker login` as root). If a pull fails, the running version stays up. `deploy.sh` removes the images of earlier releases.
- **Without `DEPLOY_IMAGE`** the server builds the images itself as before (`docker compose up -d --build`, with layer cache; ffmpeg is only recompiled when `worker/Dockerfile` changes).
- **`WORKER_BUILD_ONCE=true`** (`.env`): if the worker image (`<DEPLOY_IMAGE>/worker:latest`, without `DEPLOY_IMAGE` `localhost/eyestream/worker:latest`) already exists, it is kept (neither pulled nor built) and the worker is not restarted — a running encode survives the deploy. Force a new image: `docker image rm <DEPLOY_IMAGE>/worker:latest`, then deploy.
- **Pipeline:** the image job needs a runner with the tag `image-build` (Docker executor with the host's Docker socket) and `v*` as a protected tag; the `DEPLOY_WEBHOOK*` variables are protected.

Versioning: `APP_VERSION` in `app/helpers.py` and the release tag `vX.Y.Z` carry the same number.

## Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DB_HOST` | `postgres` | PostgreSQL host |
| `UPLOAD_DIR` | `/data/uploads` | Upload directory |
| `HLS_DIR` | `/data/hls` | HLS output |
| `NPM_LOG_DIR` | `/data/npm-logs` | NPM logs (readonly) |
| `NPM_SITE_ID` | *(empty)* | NPM proxy host ID (one log file per proxy host) |
| `NPM_SITE_HOST` | *(empty)* | Public host name, for NPMplus (shared `access.log`) |
| `REFERER_IGNORE_SEEDS` | `localhost` | Referer exclusions (domains/patterns) |
| `WORKER_BUILD_ONCE` | `false` | Keep an existing worker image instead of pulling/building |
| `DEPLOY_IMAGE` | *(empty)* | Repository of the release images (registry/path, no tag); empty = build locally |
| `MAX_UPLOAD_BYTES` | `10737418240` | Max upload (10 GB) |

## Website Integration

### Standard player (Video.js)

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

### Hero player (autoplay, muted)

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

### Deriving the poster URL

Replace `master.m3u8` with `poster.jpg`:
`https://video.example.com/40/master.m3u8` → `https://video.example.com/40/poster.jpg`

## Monitoring

### Health check

`GET /health` — simple check, returns `{"status": "ok"}`.

### Detailed health check

`GET /health/detailed` — checks all subsystems:

| Check | Verifies |
|-------|----------|
| `database` | SQL connection |
| `upload_dir` | existence + write permissions |
| `hls_dir` | existence + write permissions |
| `worker` | heartbeat age, status, CPU% |
| `ffmpeg` | availability |
| `disk` | usage, warning at >90% |
| `videos` | counts (total, ready, encoding, queued, disabled) |
| `npm_logs` | log files of this installation present |

Response:
```json
{
  "status": "ok",
  "version": "Version 4.8.1",
  "checks": {
    "database": {"status": "ok"},
    "worker": {"status": "ok", "worker_status": "idle", "last_seen_seconds_ago": 3, "cpu_percent": 12},
    "disk": {"status": "ok", "used_percent": 42.3, "free_gb": 873.7},
    "videos": {"total": 95, "ready": 92, "encoding": 0, "queued": 0, "disabled": 3},
    ...
  }
}
```

`status` is `"ok"` or `"degraded"` (if a check fails).

### Worker status

`GET /worker/status` — live worker status (CPU%, heartbeat age). Polled every 5s on the stats page.

## Tests

```bash
pip install -r tests/requirements-test.txt
pytest tests/ -v
```

~130 tests:
- **Helper unit tests** (`test_main_helpers.py`): format_duration, parse_streams, highlight, validate_upload, copy_with_size_limit
- **Worker unit tests** (`test_worker_helpers.py`): codecs_for_profile, width_from_height, count_segments, audio_decoder_args
- **API integration tests** (`test_api.py`): smoke tests for all pages and endpoints, validation, security (path traversal, large IDs), pagination, monitoring
- **Download tests** (`test_download.py`): original and quality download, remux, validation
- **Asset tests** (`test_assets.py`): cache busting of static assets

## Changelog

Full history: [`CHANGELOG.md`](../CHANGELOG.md) in the repo. Highlights:

- **v4.6** — views count only `master.m3u8` (no embed double-count); hover popup with a daily graph above 100 views; HTML `no-cache` + content-hashed assets `immutable`; HLS playlists `no-cache`, segments short-cached
- **v4.5** — view analytics over **30 days** from a persistent DB rollup (background collector ≥1×/h, current day ≤10 min on access)
- **v4.4** — UI aligned to the **Smile Eyes design** (colors: paper/sand/sage/navy, dark tokens, yellow header hover); the orange-red fire effect and orange highlights are kept
- **v4.3** — worker builds ffmpeg with **libfdk_aac** (xHE-AAC/USAC decoded reliably); **single-pass encoding** (decode once, `split` filter) + preset `fast`; login splash removed; optional `WORKER_BUILD_ONCE`; deploy with layer cache
- **v4.2** — security headers, CSRF protection, SRI hashes, Google Fonts removed (GDPR); weighted encoding ETA; Python 3.14, Valkey 9; icon font → inline SVGs; video download; content-hash cache busting
- **v4.0** — open-source release: branding via env variables; Departments → Categories; DE/EN i18n; monitoring `/health/detailed`
- **v3.0** — categories/filter, statistics, activity log, embed player with oEmbed, SSE, dark/light theme, custom poster
- **v2.0** — CMAF/fMP4 HLS, atomic re-encode, FIFO queue, admin UI with dark mode
