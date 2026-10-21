"""Unit tests for worker/worker.py helper functions (no DB/ffmpeg required)."""
import sys
import os
import math

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "worker"))

import worker as w


# ------------------------------------------------------------------
# codecs_for_profile
# ------------------------------------------------------------------

def test_codecs_baseline():
    result = w.codecs_for_profile("baseline")
    assert "avc1.42E01E" in result
    assert "mp4a.40.2" in result


def test_codecs_main():
    result = w.codecs_for_profile("main")
    assert "avc1.4D401F" in result


def test_codecs_high():
    result = w.codecs_for_profile("high")
    assert "avc1.640028" in result


def test_codecs_unknown_falls_back_to_high():
    result = w.codecs_for_profile("unknown")
    assert "avc1.640028" in result


# ------------------------------------------------------------------
# width_from_height
# ------------------------------------------------------------------

def test_width_1080p():
    assert w.width_from_height(1080) == 1920


def test_width_720p():
    assert w.width_from_height(720) == 1280


def test_width_480p():
    assert w.width_from_height(480) == 852


def test_width_360p():
    assert w.width_from_height(360) == 640


def test_width_always_even():
    for h in range(100, 1200, 13):
        width = w.width_from_height(h)
        assert width % 2 == 0, f"width_from_height({h}) = {width} is not even"


# ------------------------------------------------------------------
# count_segments
# ------------------------------------------------------------------

def test_count_segments_empty(tmp_path):
    assert w.count_segments(str(tmp_path)) == 0


def test_count_segments_counts_m4s(tmp_path):
    (tmp_path / "seg_00001.m4s").write_bytes(b"")
    (tmp_path / "seg_00002.m4s").write_bytes(b"")
    (tmp_path / "other.mp4").write_bytes(b"")
    assert w.count_segments(str(tmp_path)) == 2


def test_count_segments_recursive(tmp_path):
    sub = tmp_path / "rendition"
    sub.mkdir()
    (sub / "seg_00001.m4s").write_bytes(b"")
    (tmp_path / "seg_00001.m4s").write_bytes(b"")
    assert w.count_segments(str(tmp_path)) == 2


# ------------------------------------------------------------------
# VideoDeleted / VideoCancelled exceptions
# ------------------------------------------------------------------

def test_video_deleted_is_exception():
    with __import__("pytest").raises(w.VideoDeleted):
        raise w.VideoDeleted()


def test_video_cancelled_is_exception():
    with __import__("pytest").raises(w.VideoCancelled):
        raise w.VideoCancelled()


def test_exceptions_are_distinct():
    assert w.VideoDeleted is not w.VideoCancelled
    assert not issubclass(w.VideoDeleted, w.VideoCancelled)
    assert not issubclass(w.VideoCancelled, w.VideoDeleted)


# ------------------------------------------------------------------
# first_audio_stream
# ------------------------------------------------------------------

def test_first_audio_stream_picks_audio(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "video", "codec_name": "h264"},
        {"codec_type": "audio", "codec_name": "aac", "profile": "xHE-AAC"},
    ])
    s = w.first_audio_stream("x")
    assert s is not None and s["codec_name"] == "aac" and s["profile"] == "xHE-AAC"


def test_first_audio_stream_none_when_video_only(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "video", "codec_name": "h264"},
    ])
    assert w.first_audio_stream("x") is None


# ------------------------------------------------------------------
# audio_decoder_args (libfdk_aac nur für AAC-Familie)
# ------------------------------------------------------------------

def test_audio_decoder_args_aac_lc_uses_libfdk(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "audio", "codec_name": "aac", "profile": "LC"},
    ])
    assert w.audio_decoder_args("x") == ["-c:a", "libfdk_aac"]


def test_audio_decoder_args_xhe_aac_uses_libfdk(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "audio", "codec_name": "aac", "profile": "xHE-AAC"},
    ])
    assert w.audio_decoder_args("x") == ["-c:a", "libfdk_aac"]


def test_audio_decoder_args_non_aac_default_decoder(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "audio", "codec_name": "mp3"},
    ])
    assert w.audio_decoder_args("x") == []


def test_audio_decoder_args_no_audio(monkeypatch):
    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "video", "codec_name": "h264"},
    ])
    assert w.audio_decoder_args("x") == []


# ------------------------------------------------------------------
# audio_is_decodable (marker logic, no real ffmpeg)
# ------------------------------------------------------------------

def _fake_run(stderr="", returncode=0):
    import types

    def run(*args, **kwargs):
        return types.SimpleNamespace(returncode=returncode, stderr=stderr, stdout="")
    return run


def test_audio_decodable_clean(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _fake_run(stderr="", returncode=0))
    assert w.audio_is_decodable("x") == (True, "")


def test_audio_decodable_detects_xhe_aac(monkeypatch):
    stderr = (
        "[aac] AAC USAC Mps212 is not implemented.\n"
        "[dec:aac] Error submitting packet to decoder: Not yet implemented"
    )
    monkeypatch.setattr(w.subprocess, "run", _fake_run(stderr=stderr, returncode=0))
    ok, detail = w.audio_is_decodable("x")
    assert ok is False
    assert "Not yet implemented" in detail


def test_audio_decodable_nonzero_exit(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _fake_run(stderr="boom", returncode=1))
    ok, detail = w.audio_is_decodable("x")
    assert ok is False
    assert detail == "boom"


def test_audio_decodable_uses_libfdk_for_aac(monkeypatch):
    import types
    captured = {}

    def run(*args, **kwargs):
        captured["cmd"] = args[0]
        return types.SimpleNamespace(returncode=0, stderr="", stdout="")

    monkeypatch.setattr(w, "probe_streams", lambda src: [
        {"codec_type": "audio", "codec_name": "aac", "profile": "xHE-AAC"},
    ])
    monkeypatch.setattr(w.subprocess, "run", run)
    w.audio_is_decodable("x")
    cmd = captured["cmd"]
    assert "libfdk_aac" in cmd
    # Decoder muss vor dem -i stehen (Input-Option)
    assert cmd.index("libfdk_aac") < cmd.index("-i")


# ------------------------------------------------------------------
# read_progress_pct (ffmpeg -progress parsing)
# ------------------------------------------------------------------

def test_progress_pct_from_out_time(tmp_path):
    p = tmp_path / "prog"
    p.write_text("frame=10\nout_time_us=3000000\nprogress=continue\n")
    assert w.read_progress_pct(str(p), 10.0) == 30


def test_progress_pct_uses_last_value(tmp_path):
    p = tmp_path / "prog"
    p.write_text(
        "out_time_us=1000000\nprogress=continue\n"
        "out_time_us=5000000\nprogress=continue\n"
    )
    assert w.read_progress_pct(str(p), 10.0) == 50


def test_progress_pct_caps_at_99(tmp_path):
    p = tmp_path / "prog"
    p.write_text("out_time_us=20000000\nprogress=continue\n")
    assert w.read_progress_pct(str(p), 10.0) == 99


def test_progress_pct_end_marker(tmp_path):
    p = tmp_path / "prog"
    p.write_text("out_time_us=500000\nprogress=end\n")
    assert w.read_progress_pct(str(p), 10.0) == 99


def test_progress_pct_no_duration(tmp_path):
    p = tmp_path / "prog"
    p.write_text("out_time_us=1000000\n")
    assert w.read_progress_pct(str(p), None) is None


def test_progress_pct_missing_file(tmp_path):
    assert w.read_progress_pct(str(tmp_path / "nope"), 10.0) is None


def test_progress_pct_na_value(tmp_path):
    p = tmp_path / "prog"
    p.write_text("out_time_us=N/A\nprogress=continue\n")
    assert w.read_progress_pct(str(p), 10.0) is None


# ------------------------------------------------------------------
# Subprocess timeouts — a hung ffprobe/ffmpeg must not block the worker
# ------------------------------------------------------------------

import subprocess


def _raise_timeout(*args, **kwargs):
    raise subprocess.TimeoutExpired(cmd="ffprobe", timeout=kwargs.get("timeout", 1))


def test_get_duration_timeout_returns_none(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _raise_timeout)
    assert w.get_duration_seconds("x.mp4") is None


def test_get_fps_timeout_returns_none(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _raise_timeout)
    assert w.get_fps("x.mp4") is None


def test_probe_streams_timeout_returns_empty(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _raise_timeout)
    assert w.probe_streams("x.mp4") == []


def test_audio_preflight_timeout_fails_cleanly(monkeypatch):
    monkeypatch.setattr(w.subprocess, "run", _raise_timeout)
    ok, detail = w.audio_is_decodable("x.mp4")
    assert ok is False
    assert "Timeout" in detail


# ------------------------------------------------------------------
# compute_renditions_meta — persisted sizes for the overview
# ------------------------------------------------------------------

def test_compute_renditions_meta(tmp_path):
    import json
    d = tmp_path / "final"
    d.mkdir()
    (d / "master.m3u8").write_text(
        "#EXTM3U\n#EXT-X-VERSION:3\n"
        '#EXT-X-STREAM-INF:BANDWIDTH=5000000,AVERAGE-BANDWIDTH=4600000,'
        'RESOLUTION=1920x1080,FRAME-RATE=25.000,CODECS="avc1.640028,mp4a.40.2"\n'
        "1080p.m3u8\n"
        '#EXT-X-STREAM-INF:BANDWIDTH=2800000,RESOLUTION=1280x720,'
        'CODECS="avc1.64001f,mp4a.40.2"\n'
        "720p.m3u8\n"
    )
    (d / "init_1080p.mp4").write_bytes(b"x" * 100)
    (d / "1080p_000.m4s").write_bytes(b"x" * 200)
    (d / "1080p_001.m4s").write_bytes(b"x" * 300)
    (d / "init_720p.mp4").write_bytes(b"x" * 50)
    (d / "720p_000.m4s").write_bytes(b"x" * 150)
    src = tmp_path / "orig.mp4"
    src.write_bytes(b"x" * 1234)

    meta = json.loads(w.compute_renditions_meta(str(d), str(src)))
    assert meta["original_bytes"] == 1234
    rends = {r["playlist"]: r for r in meta["renditions"]}
    assert rends["1080p.m3u8"] == {
        "resolution": "1920x1080", "bandwidth": "5000000",
        "playlist": "1080p.m3u8", "bytes": 600,
    }
    assert rends["720p.m3u8"]["bytes"] == 200
    assert rends["720p.m3u8"]["resolution"] == "1280x720"


def test_compute_renditions_meta_missing_master(tmp_path):
    import json
    meta = json.loads(w.compute_renditions_meta(str(tmp_path), str(tmp_path / "nope.mp4")))
    assert meta["renditions"] == []
    assert meta["original_bytes"] is None
