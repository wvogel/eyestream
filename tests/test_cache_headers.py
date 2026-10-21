"""Tests for the Cache-Control policy in SecurityHeadersMiddleware.

The middleware is exercised in isolation on a tiny app, so these tests need
neither the DB nor the app lifespan:
  - HTML responses              -> no-cache (new deploys apply without reload)
  - /static/... with ?v=hash    -> immutable, one year
  - /static/... without a hash  -> short max-age
  - everything else (e.g. JSON) -> left untouched
Security headers must be present on every response.
"""
import sys
import os

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))

import pytest
from fastapi import FastAPI
from fastapi.responses import HTMLResponse, Response
from fastapi.testclient import TestClient

from main import SecurityHeadersMiddleware


@pytest.fixture(scope="module")
def client():
    app = FastAPI()
    app.add_middleware(SecurityHeadersMiddleware)

    @app.get("/", response_class=HTMLResponse)
    def home():
        return "<html><body>hi</body></html>"

    @app.get("/api/data")
    def data():
        return {"ok": True}

    @app.get("/static/{path:path}")
    def static(path: str):
        return Response("body{}", media_type="text/css")

    with TestClient(app) as c:
        yield c


# ------------------------------------------------------------------
# Cache-Control
# ------------------------------------------------------------------

def test_html_is_no_cache(client):
    r = client.get("/")
    assert r.headers["cache-control"] == "no-cache"


def test_hashed_static_is_immutable(client):
    r = client.get("/static/base.css?v=deadbeef")
    assert r.headers["cache-control"] == "public, max-age=31536000, immutable"


def test_unhashed_static_is_short_lived(client):
    r = client.get("/static/base.css")
    assert r.headers["cache-control"] == "public, max-age=3600"


def test_empty_version_is_not_treated_as_hashed(client):
    # ?v= with no value must not opt into the one-year immutable cache
    r = client.get("/static/base.css?v=")
    assert r.headers["cache-control"] == "public, max-age=3600"


def test_json_is_left_untouched(client):
    r = client.get("/api/data")
    assert "cache-control" not in r.headers


# ------------------------------------------------------------------
# Security headers ride along on every response
# ------------------------------------------------------------------

def test_security_headers_on_html(client):
    r = client.get("/")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["referrer-policy"] == "strict-origin-when-cross-origin"
    assert "camera=()" in r.headers["permissions-policy"]


def test_security_headers_on_json(client):
    r = client.get("/api/data")
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["x-content-type-options"] == "nosniff"
