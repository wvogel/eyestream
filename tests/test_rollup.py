"""Unit tests for the view-rollup log parsing (app/routes/misc.py).

These cover the per-line parser `_parse_log_line` and the matching regexes.
No DB, no subprocess, no NPM logs required — the parser is pure.
"""
import sys
import os
import time
import threading

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from routes import misc


def _line(date="21/Oct/2026", hms="14:33:21", offset="+0200",
          vid_path="/123/master.m3u8",
          referer="https://doctor.example.com/praxis/"):
    """Compose a line in the shape the rollup regexes expect: a bracketed
    timestamp with offset, the request path in quotes, referer as the last
    quoted field at end of line."""
    return (f'[{date}:{hms} {offset}] 200 - GET https host.example.com '
            f'"{vid_path}" [Client 1.2.3.4] "{referer}"')


# ------------------------------------------------------------------
# _parse_log_line — happy path
# ------------------------------------------------------------------

def test_parse_valid_line():
    log_date, vid, domain, url = misc._parse_log_line(_line())
    assert log_date == "2026-10-21"
    assert vid == 123
    assert domain == "doctor.example.com"
    # trailing slash is stripped
    assert url == "https://doctor.example.com/praxis"


def test_parse_month_mapping():
    log_date, *_ = misc._parse_log_line(_line(date="05/Jan/2026"))
    assert log_date == "2026-01-05"
    log_date, *_ = misc._parse_log_line(_line(date="31/Dec/2025"))
    assert log_date == "2025-12-31"


# ------------------------------------------------------------------
# _parse_log_line — lines that must NOT count as a view
# ------------------------------------------------------------------

def test_parse_no_date_returns_none():
    assert misc._parse_log_line('no date here "/123/master.m3u8" "ref"') is None


def test_parse_segment_request_is_ignored():
    # media segments must not be counted — only master.m3u8 does
    assert misc._parse_log_line(_line(vid_path="/123/720p/seg00001.m4s")) is None


def test_parse_init_segment_is_ignored():
    assert misc._parse_log_line(_line(vid_path="/123/1080p/init.mp4")) is None


def test_parse_embed_page_is_ignored():
    # the earlier double-counting bug: embed page loads must not count
    assert misc._parse_log_line(_line(vid_path="/embed/123")) is None


def test_parse_variant_playlist_is_ignored():
    assert misc._parse_log_line(_line(vid_path="/123/720p/playlist.m3u8")) is None


# ------------------------------------------------------------------
# _parse_log_line — referer normalisation
# ------------------------------------------------------------------

def test_parse_http_referer_upgraded_to_https():
    _, _, domain, url = misc._parse_log_line(
        _line(referer="http://doctor.example.com/praxis/"))
    assert domain == "doctor.example.com"
    assert url == "https://doctor.example.com/praxis"


def test_parse_query_string_stripped():
    _, _, domain, url = misc._parse_log_line(
        _line(referer="https://x.example.com/p/?utm_source=foo&a=b"))
    assert domain == "x.example.com"
    assert url == "https://x.example.com/p"


def test_parse_port_stripped_from_domain_but_kept_in_url():
    _, _, domain, url = misc._parse_log_line(
        _line(referer="https://host.example.com:8443/p"))
    assert domain == "host.example.com"
    assert url == "https://host.example.com:8443/p"


def test_parse_empty_referer_counts_view_without_referer():
    log_date, vid, domain, url = misc._parse_log_line(_line(referer="-"))
    assert (log_date, vid) == ("2026-10-21", 123)
    assert domain is None and url is None


def test_parse_ignored_domain_counts_view_without_referer():
    # localhost is in REFERER_IGNORE_DOMAINS -> hit counts, referer dropped
    log_date, vid, domain, url = misc._parse_log_line(
        _line(referer="https://localhost/x"))
    assert (log_date, vid) == ("2026-10-21", 123)
    assert domain is None and url is None


# ------------------------------------------------------------------
# Regexes directly — guards for the "master.m3u8 only" counting rule
# ------------------------------------------------------------------

def test_re_vid_matches_master_with_query():
    m = misc._RE_VID.search('"/42/master.m3u8?foo=1 HTTP/1.1"')
    assert m and m.group(1) == "42"


def test_re_vid_does_not_match_segment():
    assert misc._RE_VID.search('"/42/720p/seg1.m4s"') is None


def test_re_ts_extracts_full_timestamp():
    m = misc._RE_TS.search("[21/Oct/2026:14:33:21 +0200]")
    assert m and m.groups() == ("21", "Oct", "2026", "14", "33", "21", "+0200")


# ------------------------------------------------------------------
# Timezone bucketing — day boundary follows the log's own offset
# (Europe/Berlin), so no off-by-one around midnight regardless of the
# timezone NPM writes its logs in.
# ------------------------------------------------------------------

def test_utc_logged_late_evening_buckets_into_next_local_day():
    # 23:30 UTC on Jan 1 == 00:30 Berlin (CET, +0100) on Jan 2
    log_date, *_ = misc._parse_log_line(
        _line(date="01/Jan/2026", hms="23:30:00", offset="+0000"))
    assert log_date == "2026-01-02"


def test_berlin_logged_same_instant_buckets_identically():
    # same instant, written with the Berlin offset -> same local day
    log_date, *_ = misc._parse_log_line(
        _line(date="02/Jan/2026", hms="00:30:00", offset="+0100"))
    assert log_date == "2026-01-02"


def test_dst_summer_offset_respected():
    # 23:30 UTC on Aug 1 == 01:30 Berlin (CEST, +0200) on Aug 2
    log_date, *_ = misc._parse_log_line(
        _line(date="01/Aug/2026", hms="23:30:00", offset="+0000"))
    assert log_date == "2026-08-02"


def test_early_morning_local_stays_same_day():
    # 00:30 Berlin stays on its own day (regression guard for the fix)
    log_date, *_ = misc._parse_log_line(
        _line(date="15/Jun/2026", hms="00:30:00", offset="+0200"))
    assert log_date == "2026-06-15"


# ------------------------------------------------------------------
# _trigger_rollup_async — never blocks the request, debounced
# ------------------------------------------------------------------

def _restore_rollup():
    misc._rollup["ts"] = 0.0
    misc._rollup["started"] = 0.0


def test_trigger_async_runs_in_background_when_stale(monkeypatch):
    ran = threading.Event()
    monkeypatch.setattr(misc, "_collect_rollup", lambda: ran.set())
    misc._rollup["ts"] = 0.0        # stale -> must trigger
    misc._rollup["started"] = 0.0
    try:
        misc._trigger_rollup_async()
        assert ran.wait(timeout=2), "collect should run in a background thread"
    finally:
        _restore_rollup()


def test_trigger_async_skips_when_fresh(monkeypatch):
    calls = []
    monkeypatch.setattr(misc, "_collect_rollup", lambda: calls.append(1))
    misc._rollup["ts"] = time.time()   # just collected -> nothing to do
    misc._rollup["started"] = 0.0
    try:
        misc._trigger_rollup_async()
        time.sleep(0.1)
        assert calls == []
    finally:
        _restore_rollup()


def test_trigger_async_debounces_rapid_calls(monkeypatch):
    calls = []
    started = threading.Event()

    def slow_collect():
        calls.append(1)
        started.set()
        time.sleep(0.3)

    monkeypatch.setattr(misc, "_collect_rollup", slow_collect)
    misc._rollup["ts"] = 0.0
    misc._rollup["started"] = 0.0
    try:
        misc._trigger_rollup_async()      # first: spawns a thread
        assert started.wait(timeout=2)
        misc._trigger_rollup_async()      # second, immediate: debounced
        misc._trigger_rollup_async()
        time.sleep(0.4)
        assert calls == [1], "rapid re-triggers must not spawn extra collects"
    finally:
        _restore_rollup()


# ------------------------------------------------------------------
# NPMplus — one shared access.log for all proxy hosts:
#   [ts] host[:port] addr time "METHOD /path HTTP/x" status bytes "referer" "ua" ...
# ------------------------------------------------------------------

def _plus(host="video.example.com", path="/123/master.m3u8", status=200,
          referer="https://doctor.example.com/praxis/",
          date="21/Oct/2026", hms="14:33:21", offset="+0200"):
    return (f'[{date}:{hms} {offset}] {host} 203.0.113.7 0.001 '
            f'"GET {path} HTTP/2.0" {status} 619 "{referer}" '
            f'"Mozilla/5.0 (X11; Linux x86_64)" "-" "application/vnd.apple.mpegurl" '
            f'TLSv1.3 TLS_AES_256_GCM_SHA384 X25519 - 203.0.113.7 44321')


def test_npmplus_line_counts_for_own_host(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    assert misc._parse_log_line(_plus()) == (
        "2026-10-21", 123, "doctor.example.com", "https://doctor.example.com/praxis")


def test_npmplus_host_with_port_and_case(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    parsed = misc._parse_log_line(_plus(host="Video.Example.com:8443"))
    assert parsed is not None and parsed[1] == 123


def test_npmplus_other_host_is_ignored(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    assert misc._parse_log_line(_plus(host="other.example.com")) is None


def test_npmplus_without_host_setting_is_ignored(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "")
    assert misc._parse_log_line(_plus()) is None


def test_npmplus_error_status_is_not_a_view(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    assert misc._parse_log_line(_plus(status=403)) is None
    assert misc._parse_log_line(_plus(status=404)) is None
    assert misc._parse_log_line(_plus(status=304)) is not None


def test_npmplus_referer_is_not_taken_from_line_end(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    _, _, domain, url = misc._parse_log_line(_plus(referer="-"))
    assert domain is None and url is None


def test_npmplus_other_paths_do_not_count(monkeypatch):
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    assert misc._parse_log_line(_plus(path="/123/720p/seg00001.m4s")) is None
    assert misc._parse_log_line(_plus(path="/embed/123")) is None


def test_log_files_prefers_per_host_files_then_shared_log(tmp_path, monkeypatch):
    monkeypatch.setattr(misc, "NPM_LOG_DIR", str(tmp_path))
    (tmp_path / "access.log").write_text("")
    (tmp_path / "access.log.1.gz").write_text("")
    (tmp_path / "error.log").write_text("")
    monkeypatch.setattr(misc, "NPM_SITE_ID", "7")
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "")
    assert misc._log_files() == []
    monkeypatch.setattr(misc, "NPM_SITE_HOST", "video.example.com")
    assert [os.path.basename(f) for f in misc._log_files()] == ["access.log.1.gz", "access.log"]
    (tmp_path / "proxy-host-7_access.log").write_text("")
    assert [os.path.basename(f) for f in misc._log_files()] == ["proxy-host-7_access.log"]
