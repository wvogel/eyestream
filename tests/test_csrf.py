"""Tests for the fail-closed CSRF Origin/Referer check in CSRFMiddleware.

Exercised in isolation on a tiny app — no DB, no lifespan.
Safe methods (GET/HEAD) are never checked; state-changing methods need an
Origin or Referer whose host matches the Host header, and are rejected when
both are absent.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from main import CSRFMiddleware


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.add_middleware(CSRFMiddleware)

    @app.get("/x")
    def get_x():
        return {"ok": True}

    @app.post("/x")
    def post_x():
        return {"ok": True}

    with TestClient(app, base_url="http://testserver") as c:
        yield c


def test_get_is_never_checked(client):
    r = client.get("/x")  # no Origin, no Referer
    assert r.status_code == 200


def test_post_with_matching_origin_ok(client):
    r = client.post("/x", headers={"origin": "http://testserver"})
    assert r.status_code == 200


def test_post_with_matching_referer_ok(client):
    r = client.post("/x", headers={"referer": "http://testserver/some/page"})
    assert r.status_code == 200


def test_post_with_mismatched_origin_rejected(client):
    r = client.post("/x", headers={"origin": "http://evil.example.com"})
    assert r.status_code == 403


def test_post_without_origin_or_referer_rejected(client):
    # the former fail-open hole — now closed
    r = client.post("/x")
    assert r.status_code == 403
