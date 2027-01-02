import os
import re
import time
import subprocess
import threading
import logging
from collections import defaultdict
from datetime import datetime, UTC, timezone, timedelta
from math import ceil

from fastapi import APIRouter, Request, Query
from fastapi.responses import HTMLResponse

import db
from helpers import (
    NPM_LOG_DIR, NPM_SITE_ID, NPM_SITE_HOST, REFERER_IGNORE_SEEDS, LOCAL_TZ,
    get_email, format_local_dt,
)

logger = logging.getLogger(__name__)

router = APIRouter()

_referer_cache: dict = {"data": None, "ts": 0}
# ffmpeg-Verfügbarkeit für health/detailed cachen (sonst pro Aufruf ein Prozess).
_ffmpeg_check: dict = {"ts": 0.0, "status": "missing"}

REFERER_IGNORE_DOMAINS = set([s.strip() for s in REFERER_IGNORE_SEEDS.split(",") if s.strip()] + ["localhost", "127.0.0.1", "-", ""])

REFERER_DAYS = 30
_rollup: dict = {"ts": 0.0, "started": 0.0, "lock": threading.Lock()}


def _get_templates(request: Request):
    return request.app.state.templates


# ---------------------------------------------------------------------
# Health
# ---------------------------------------------------------------------

@router.get("/health")
def health():
    return {"status": "ok"}


@router.get("/health/detailed")
def health_detailed():
    """Comprehensive health check for monitoring."""
    checks = {}
    overall = "ok"

    # Database
    try:
        with db.pool.connection() as c:
            c.execute("SELECT 1").fetchone()
        checks["database"] = {"status": "ok"}
    except Exception as e:
        checks["database"] = {"status": "error"}
        overall = "degraded"

    # Upload directory
    from helpers import UPLOAD_DIR, HLS_DIR, APP_VERSION
    upload_ok = os.path.isdir(UPLOAD_DIR) and os.access(UPLOAD_DIR, os.W_OK)
    checks["upload_dir"] = {"status": "ok" if upload_ok else "error"}
    if not upload_ok:
        overall = "degraded"

    # HLS directory
    hls_ok = os.path.isdir(HLS_DIR) and os.access(HLS_DIR, os.W_OK)
    checks["hls_dir"] = {"status": "ok" if hls_ok else "error"}
    if not hls_ok:
        overall = "degraded"

    # Worker heartbeat
    try:
        with db.pool.connection() as c:
            row = c.execute("SELECT last_seen, status, cpu_percent FROM worker_heartbeat WHERE id=1").fetchone()
        if row and row["last_seen"]:
            age = (datetime.now(UTC) - row["last_seen"]).total_seconds()
            worker_ok = age < 30
            checks["worker"] = {
                "status": "ok" if worker_ok else "stale",
                "worker_status": row["status"],
                "last_seen_seconds_ago": int(age),
                "cpu_percent": row.get("cpu_percent"),
            }
            if not worker_ok:
                overall = "degraded"
        else:
            checks["worker"] = {"status": "unknown"}
            overall = "degraded"
    except Exception:
        checks["worker"] = {"status": "error"}
        overall = "degraded"

    # ffmpeg availability (gecacht: health/detailed startet sonst pro Aufruf
    # einen ffmpeg-Prozess; die Verfügbarkeit ändert sich praktisch nie).
    ff_now = time.time()
    if ff_now - _ffmpeg_check["ts"] > 60:
        try:
            import subprocess as sp
            result = sp.run(["ffmpeg", "-version"], capture_output=True, timeout=5)
            _ffmpeg_check["status"] = "ok" if result.returncode == 0 else "error"
        except Exception:
            _ffmpeg_check["status"] = "missing"
        _ffmpeg_check["ts"] = ff_now
    checks["ffmpeg"] = {"status": _ffmpeg_check["status"]}
    if _ffmpeg_check["status"] == "missing":
        overall = "degraded"

    # Disk space
    try:
        import shutil
        du = shutil.disk_usage("/data")
        used_pct = du.used / du.total * 100
        checks["disk"] = {
            "status": "ok" if used_pct < 90 else "warning",
            "used_percent": round(used_pct, 1),
            "free_gb": round(du.free / (1024**3), 1),
        }
        if used_pct >= 90:
            overall = "degraded"
    except Exception:
        checks["disk"] = {"status": "unknown"}

    # Video counts
    try:
        with db.pool.connection() as c:
            row = c.execute("""
                SELECT COUNT(*) AS total,
                       COUNT(*) FILTER (WHERE status='ready') AS ready,
                       COUNT(*) FILTER (WHERE status='encoding') AS encoding,
                       COUNT(*) FILTER (WHERE status='queued') AS queued,
                       COUNT(*) FILTER (WHERE disabled=1) AS disabled
                FROM videos
            """).fetchone()
        checks["videos"] = dict(row)
    except Exception:
        checks["videos"] = {"status": "error"}

    # NPM logs
    if NPM_SITE_ID or NPM_SITE_HOST:
        checks["npm_logs"] = {"status": "ok" if _log_files() else "missing"}
    else:
        checks["npm_logs"] = {"status": "disabled"}

    return {
        "status": overall,
        "version": APP_VERSION,
        "checks": checks,
    }


# ---------------------------------------------------------------------
# Stats
# ---------------------------------------------------------------------

@router.get("/stats", response_class=HTMLResponse)
def stats_page(request: Request):
    templates = _get_templates(request)
    return templates.TemplateResponse(
        request,
        "stats.html",
        {"email": get_email(request)},
    )


# ---------------------------------------------------------------------
# Activity
# ---------------------------------------------------------------------

@router.get("/activity", response_class=HTMLResponse)
def activity_page(request: Request, page: int = Query(1, ge=1)):
    per_page = 50
    offset = (page - 1) * per_page
    with db.pool.connection() as c:
        total = c.execute("SELECT COUNT(*) AS total FROM activity_log").fetchone()["total"]
        pages = max(1, ceil(total / per_page))
        entries = c.execute(
            "SELECT * FROM activity_log ORDER BY ts DESC LIMIT %s OFFSET %s",
            (per_page, offset),
        ).fetchall()

    enriched = []
    for e in entries:
        d = dict(e)
        d["ts_local"] = format_local_dt(d["ts"])
        enriched.append(d)

    templates = _get_templates(request)
    return templates.TemplateResponse(
        request,
        "activity.html",
        {
            "email": get_email(request),
            "entries": enriched,
            "page": page,
            "pages": pages,
        },
    )


# ---------------------------------------------------------------------
# Search suggest
# ---------------------------------------------------------------------

@router.get("/search/suggest")
def search_suggest(q: str = Query("")):
    q = (q or "").strip()[:100]
    if len(q) < 2:
        return {"suggestions": []}

    escaped = q.replace("%", "\\%").replace("_", "\\_")
    like = f"%{escaped}%"
    with db.pool.connection() as c:
        videos = c.execute(
            "SELECT id, orig_name FROM videos WHERE orig_name ILIKE %s ORDER BY id DESC LIMIT 5",
            (like,),
        ).fetchall()
        cats = c.execute(
            "SELECT id, name FROM categories WHERE name ILIKE %s ORDER BY name LIMIT 3",
            (like,),
        ).fetchall()

    suggestions = []
    for v in videos:
        suggestions.append({"type": "video", "label": v["orig_name"], "value": v["orig_name"]})
    for d in cats:
        suggestions.append({"type": "bereich", "label": d["name"], "value": str(d["id"])})

    return {"suggestions": suggestions}


# ---------------------------------------------------------------------
# Referers
# ---------------------------------------------------------------------

_RE_TS = re.compile(r'\[(\d{2})/(\w{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2}) ([+-]\d{4})\]')
# NPM:     ... "/123/master.m3u8" ... "<referer>"          (Referer am Zeilenende)
# NPMplus: [ts] host[:port] addr zeit "GET /123/master.m3u8 HTTP/2.0" status bytes "<referer>" ...
_RE_VID = re.compile(r'"(?:[A-Z]+ )?/(\d+)/master\.m3u8')
_RE_REF = re.compile(r'"([^"]*)"$')
_RE_NPMPLUS = re.compile(
    r'^\[[^\]]+\] (\S+) \S+ \S+ "[A-Z]+ \S+(?: [^"]*)?" (\d{3}) \d+ "([^"]*)"')
_MONTHS = {"Jan": "01", "Feb": "02", "Mar": "03", "Apr": "04", "May": "05", "Jun": "06",
           "Jul": "07", "Aug": "08", "Sep": "09", "Oct": "10", "Nov": "11", "Dec": "12"}


def _parse_log_line(line):
    """Eine NPM-Access-Log-Zeile in (log_date, vid, domain, url) zerlegen.

    Gibt None zurück, wenn die Zeile kein Datum oder keine master.m3u8-ID
    enthält (dann zählt sie nicht als Aufruf). domain und url sind None, wenn
    kein verwertbarer Referer vorliegt (leer, "-" oder auf der Ignore-Liste) —
    der Aufruf zählt dann trotzdem, nur ohne Referer-Zuordnung.
    """
    tm = _RE_TS.search(line)
    if not tm:
        return None
    dd, mon, yyyy, HH, MM, SS, off = tm.groups()
    month = _MONTHS.get(mon)
    if month is None:
        return None
    sign = 1 if off[0] == "+" else -1
    tzoff = timezone(sign * timedelta(hours=int(off[1:3]), minutes=int(off[3:5])))
    try:
        ts = datetime(int(yyyy), int(month), int(dd),
                      int(HH), int(MM), int(SS), tzinfo=tzoff)
    except ValueError:
        return None
    # Der echte Zeitpunkt (samt Offset aus der Zeile) wird in die lokale
    # Zeitzone umgerechnet und erst dann nach lokalem Kalendertag gebucket — so
    # passen Tagesgrenzen und Fenster zusammen, egal in welcher Zeitzone NPM
    # seine Logs schreibt (kein Off-by-one um Mitternacht).
    log_date = ts.astimezone(LOCAL_TZ).date().isoformat()
    vm = _RE_VID.search(line)
    if not vm:
        return None
    vid = int(vm.group(1))

    domain = url = None
    pm = _RE_NPMPLUS.match(line)
    if pm:
        # NPMplus: gemeinsames Log aller Proxy-Hosts -> nur die eigenen Zeilen,
        # und nur beantwortete Abrufe (der Statuscode steht hier in der Zeile).
        host = re.sub(r":\d+$", "", pm.group(1)).lower()
        if not NPM_SITE_HOST or host != NPM_SITE_HOST:
            return None
        if pm.group(2)[0] not in "23":
            return None
        ref = pm.group(3)
    else:
        rm = _RE_REF.search(line.rstrip())
        ref = rm.group(1) if rm else None
    if ref is not None:
        if ref and ref != "-":
            domain = ref.split("//", 1)[1].split("/")[0].split(":")[0] if "//" in ref else ref
            if domain in REFERER_IGNORE_DOMAINS:
                domain = None
            else:
                clean = ref.split("?")[0].rstrip("/")
                if clean.startswith("http://"):
                    clean = "https://" + clean[7:]
                url = clean
    return (log_date, vid, domain, url)


def _log_files():
    """Access-Logs dieser Installation.

    NPM schreibt je Proxy-Host eine Datei (proxy-host-<ID>_access.log*),
    NPMplus ein gemeinsames access.log* für alle Hosts. Gibt es die Dateien
    des Proxy-Hosts, gelten sie; sonst das gemeinsame Log, sofern
    NPM_SITE_HOST gesetzt ist (ohne Hostnamen wären die Zeilen nicht
    zuzuordnen).
    """
    if not os.path.isdir(NPM_LOG_DIR):
        return []
    names = os.listdir(NPM_LOG_DIR)
    files = []
    if NPM_SITE_ID:
        files = [f for f in names if f.startswith(f"proxy-host-{NPM_SITE_ID}_access.log")]
    if not files and NPM_SITE_HOST:
        files = [f for f in names if f.startswith("access.log")]
    return sorted((os.path.join(NPM_LOG_DIR, f) for f in files), reverse=True)


def _mtime_ok(path, cutoff_ts):
    try:
        return os.path.getmtime(path) >= cutoff_ts
    except OSError:
        return False


def _collect_rollup():
    """NPM-Logs in die Rollup-Tabellen view_daily/view_referer einsammeln.

    Der heutige Tag wird bei jedem Lauf neu berechnet (noch nicht final),
    fehlende Vergangenheitstage werden nachgeholt. Finalisierte Tage sind in
    view_collected markiert und werden nicht erneut gescannt.
    """
    if not (NPM_SITE_ID or NPM_SITE_HOST):
        return
    lock = _rollup["lock"]
    if not lock.acquire(blocking=False):
        return
    try:
        files = _log_files()
        today = datetime.now(LOCAL_TZ).date()
        window_start = today - timedelta(days=REFERER_DAYS - 1)
        with db.pool.connection() as c:
            done = {r["day"] for r in c.execute(
                "SELECT day FROM view_collected WHERE day >= %s", (window_start,)
            ).fetchall()}
        need = set()
        d = window_start
        while d <= today:
            if d == today or d not in done:
                need.add(d)
            d += timedelta(days=1)
        if not need:
            return
        need_str = {d.isoformat() for d in need}

        min_day = min(need)
        cutoff_ts = datetime(min_day.year, min_day.month, min_day.day, tzinfo=LOCAL_TZ).timestamp()
        recent = [f for f in files if _mtime_ok(f, cutoff_ts)]

        day_hits: dict = defaultdict(int)
        day_ref: dict = defaultdict(int)
        if recent:
            try:
                cmd = ["zgrep", "-h", "-e", "master.m3u8"] + recent
                res = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
                for line in res.stdout.splitlines():
                    parsed = _parse_log_line(line)
                    if not parsed:
                        continue
                    log_date, vid, domain, url = parsed
                    if log_date not in need_str:
                        continue
                    day_hits[(log_date, vid)] += 1
                    if domain and url:
                        day_ref[(log_date, vid, domain, url)] += 1
            except Exception as exc:
                logger.warning("Rollup-Scan fehlgeschlagen: %s", exc)
                return

        with db.pool.connection() as c:
            for d in need:
                c.execute("DELETE FROM view_daily WHERE day=%s", (d,))
                c.execute("DELETE FROM view_referer WHERE day=%s", (d,))
            if day_hits:
                # psycopg3: executemany gibt es nur am Cursor, nicht an der Connection.
                c.cursor().executemany(
                    "INSERT INTO view_daily (day, video_id, hits) VALUES (%s,%s,%s)",
                    [(ds, vid, h) for (ds, vid), h in day_hits.items()],
                )
            if day_ref:
                c.cursor().executemany(
                    "INSERT INTO view_referer (day, video_id, domain, url, hits) VALUES (%s,%s,%s,%s,%s)",
                    [(ds, vid, dom, url, h) for (ds, vid, dom, url), h in day_ref.items()],
                )
            collected = [(d,) for d in need if d < today]
            if collected:
                c.cursor().executemany(
                    "INSERT INTO view_collected (day) VALUES (%s) ON CONFLICT DO NOTHING",
                    collected,
                )
        _rollup["ts"] = time.time()
    finally:
        lock.release()


def _trigger_rollup_async():
    """Rollup bei Zugriff im Hintergrund anstoßen, ohne den Request zu
    blockieren. Der zgrep-Scan in _collect_rollup kann bis zu 120s dauern —
    den dürfen wir niemals im Request-Thread laufen lassen.

    Läuft der heutige Tag noch keine 10 min alt, passiert nichts. Sonst wird
    ein Daemon-Thread gestartet; ein Debounce verhindert, dass pro Request ein
    neuer Thread entsteht, und der nicht-blockierende Lock in _collect_rollup
    fängt etwaige Doppelläufe sowieso ab.
    """
    now = time.time()
    if now - _rollup["ts"] <= 600:
        return
    if now - _rollup["started"] < 120:
        return
    _rollup["started"] = now
    threading.Thread(target=_collect_rollup, name="view-rollup-ondemand", daemon=True).start()


@router.get("/referers")
def get_referers():
    if not (NPM_SITE_ID or NPM_SITE_HOST):
        return {"referers": {}}

    now = time.time()
    if _referer_cache["data"] is not None and now - _referer_cache["ts"] < 600:
        return _referer_cache["data"]

    # Bei Zugriff den heutigen Tag auffrischen — aber im Hintergrund, damit der
    # Request nie auf dem zgrep-Scan (bis 120s) hängt. Die (ggf. um einen Zyklus
    # veralteten) DB-Zahlen gehen sofort raus; die Auffrischung erscheint beim
    # nächsten Poll.
    _trigger_rollup_async()

    cutoff = datetime.now(LOCAL_TZ).date() - timedelta(days=REFERER_DAYS - 1)
    with db.pool.connection() as c:
        ignore_patterns = [r["pattern"] for r in c.execute("SELECT pattern FROM referer_ignore").fetchall()]
        vd = c.execute("SELECT video_id, day, hits FROM view_daily WHERE day >= %s", (cutoff,)).fetchall()
        vr = c.execute("SELECT video_id, domain, url, hits FROM view_referer WHERE day >= %s", (cutoff,)).fetchall()

    views: dict = defaultdict(int)
    trend_by_day: dict = defaultdict(int)
    video_from: dict = {}
    video_series: dict = defaultdict(list)
    for r in vd:
        v = str(r["video_id"])
        day = r["day"].isoformat()
        views[v] += r["hits"]
        trend_by_day[day] += r["hits"]
        if v not in video_from or day < video_from[v]:
            video_from[v] = day
        video_series[v].append({"date": day, "hits": r["hits"]})
    # Tagesverlauf je Video nur für Videos ab 100 Aufrufen (Popup mit Graph).
    video_trend = {
        v: sorted(rows, key=lambda x: x["date"])
        for v, rows in video_series.items() if views[v] >= 100
    }

    referer_domains: dict = defaultdict(set)
    referer_urls: dict = defaultdict(set)
    global_domain_counts: dict = defaultdict(int)
    for r in vr:
        domain = r["domain"]
        if any(p in domain for p in ignore_patterns):
            continue
        vid = str(r["video_id"])
        referer_domains[vid].add(domain)
        referer_urls[vid].add(r["url"])
        global_domain_counts[domain] += r["hits"]

    per_video = {
        vid: {"domains": sorted(referer_domains[vid]), "urls": sorted(referer_urls[vid])}
        for vid in referer_domains
    }
    top_domains = sorted(global_domain_counts.items(), key=lambda x: -x[1])
    trend = sorted([{"date": d, "hits": h} for d, h in trend_by_day.items()], key=lambda x: x["date"])
    # Tatsächlich abgedeckter Zeitraum (wächst mit, bis REFERER_DAYS erreicht ist).
    if vd:
        earliest = min(r["day"] for r in vd)
        period_days = min((datetime.now(LOCAL_TZ).date() - earliest).days + 1, REFERER_DAYS)
        period_from = earliest.isoformat()
    else:
        period_days = REFERER_DAYS
        period_from = None
    response = {
        "referers": per_video,
        "top_domains": [{"domain": d, "hits": h} for d, h in top_domains],
        "views": dict(views),
        "trend": trend,
        "period_days": period_days,
        "period_from": period_from,
        "video_from": video_from,
        "video_trend": video_trend,
    }
    _referer_cache["data"] = response
    _referer_cache["ts"] = now
    return response


def _rollup_loop():
    while True:
        try:
            _collect_rollup()
        except Exception as exc:
            logger.warning("Rollup-Loop: %s", exc)
        time.sleep(3600)


def start_rollup_collector():
    """Hintergrund-Thread: sammelt Aufrufe >=1x/Stunde in die DB — auch ohne
    Zugriff. Bei Zugriff aktualisiert get_referers den heutigen Tag zusaetzlich
    auf <=10 min."""
    if not (NPM_SITE_ID or NPM_SITE_HOST):
        return
    threading.Thread(target=_rollup_loop, name="view-rollup", daemon=True).start()
