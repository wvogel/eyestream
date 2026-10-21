"""Tests for the app-side FS fallback that computes persisted renditions meta."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import helpers
from routes import videos


def test_compute_meta_from_fs(tmp_path, monkeypatch):
    hls = tmp_path / "hls" / "7"
    hls.mkdir(parents=True)
    (hls / "master.m3u8").write_text(
        "#EXTM3U\n#EXT-X-VERSION:3\n"
        '#EXT-X-STREAM-INF:BANDWIDTH=5000000,RESOLUTION=1920x1080,'
        'CODECS="avc1.640028,mp4a.40.2"\n'
        "1080p.m3u8\n"
    )
    (hls / "init_1080p.mp4").write_bytes(b"x" * 100)
    (hls / "1080p_000.m4s").write_bytes(b"x" * 200)
    uploads = tmp_path / "uploads"
    uploads.mkdir()
    (uploads / "orig.bin").write_bytes(b"x" * 500)

    monkeypatch.setattr(helpers, "HLS_DIR", str(tmp_path / "hls"))
    monkeypatch.setattr(videos, "UPLOAD_DIR", str(uploads))

    meta = videos.compute_meta_from_fs(7, "orig.bin")
    assert meta["original_bytes"] == 500
    assert len(meta["renditions"]) == 1
    r = meta["renditions"][0]
    assert r["resolution"] == "1920x1080"
    assert r["bandwidth"] == "5000000"
    assert r["playlist"] == "1080p.m3u8"
    assert r["bytes"] == 300


def test_compute_meta_from_fs_no_files(tmp_path, monkeypatch):
    monkeypatch.setattr(helpers, "HLS_DIR", str(tmp_path / "hls"))
    monkeypatch.setattr(videos, "UPLOAD_DIR", str(tmp_path / "uploads"))
    meta = videos.compute_meta_from_fs(99, None)
    assert meta["renditions"] == []
    assert meta["original_bytes"] is None
