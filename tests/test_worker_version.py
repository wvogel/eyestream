"""Tests for the worker build-drift detection in helpers._get_worker_health."""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

from unittest import mock
from datetime import datetime, UTC

import helpers


def _mock_db(row):
    """A fake db module whose pool.connection() yields a cursor returning `row`."""
    cur = mock.MagicMock()
    cur.fetchone.return_value = row
    conn = mock.MagicMock()
    conn.execute.return_value = cur
    conn.__enter__ = mock.MagicMock(return_value=conn)
    conn.__exit__ = mock.MagicMock(return_value=False)
    pool = mock.MagicMock()
    pool.connection.return_value = conn
    return mock.MagicMock(pool=pool)


def _row(version):
    return {
        "last_seen": datetime.now(UTC),
        "status": "idle",
        "cpu_percent": 5,
        "version": version,
        "build_time": "2026-10-21T10:00:00Z",
    }


def test_build_mismatch_true_when_worker_older(monkeypatch):
    monkeypatch.setattr(helpers, "APP_GIT_SHA", "aaaaaaa")
    monkeypatch.setattr(helpers, "db", _mock_db(_row("bbbbbbb")))
    h = helpers._get_worker_health()
    assert h["version"] == "bbbbbbb"
    assert h["app_version"] == "aaaaaaa"
    assert h["build_mismatch"] is True


def test_build_mismatch_false_when_equal(monkeypatch):
    monkeypatch.setattr(helpers, "APP_GIT_SHA", "aaaaaaa")
    monkeypatch.setattr(helpers, "db", _mock_db(_row("aaaaaaa")))
    h = helpers._get_worker_health()
    assert h["build_mismatch"] is False


def test_build_mismatch_false_when_sha_unknown(monkeypatch):
    # unbuilt/unknown SHAs must not raise a false alarm
    monkeypatch.setattr(helpers, "APP_GIT_SHA", "unknown")
    monkeypatch.setattr(helpers, "db", _mock_db(_row("bbbbbbb")))
    assert helpers._get_worker_health()["build_mismatch"] is False

    monkeypatch.setattr(helpers, "APP_GIT_SHA", "aaaaaaa")
    monkeypatch.setattr(helpers, "db", _mock_db(_row("unknown")))
    assert helpers._get_worker_health()["build_mismatch"] is False


def test_no_heartbeat_row_is_safe(monkeypatch):
    monkeypatch.setattr(helpers, "APP_GIT_SHA", "aaaaaaa")
    monkeypatch.setattr(helpers, "db", _mock_db(None))
    h = helpers._get_worker_health()
    assert h["status"] == "unknown"
    assert h["version"] is None
