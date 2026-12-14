"""Tests for Render Docker SPA serving and secure SQLite bootstrap."""

from __future__ import annotations

import logging
from contextlib import contextmanager
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient

from backend.config import BackendSettings
from backend.db_bootstrap import DatabaseBootstrapError, ensure_database_ready
from backend.main import create_app
from src.db import connect_db, init_schema


def _create_valid_empty_db(db_path: Path) -> bytes:
    conn = connect_db(db_path)
    try:
        init_schema(conn)
    finally:
        conn.close()
    return db_path.read_bytes()


def test_spa_deep_links_api_errors_and_db_route_protection(tmp_path: Path) -> None:
    """Compiled React assets serve SPA routes while protecting /api and *.db paths."""
    db_path = tmp_path / "night.db"
    _create_valid_empty_db(db_path)

    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html><body>NIGHTWATCH</body></html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log('ok');", encoding="utf-8")

    app = create_app(BackendSettings(db_path=db_path, frontend_dist_dir=dist))
    with TestClient(app) as client:
        assert client.get("/").status_code == 200
        assert "NIGHTWATCH" in client.get("/topology").text
        assert "NIGHTWATCH" in client.get("/incidents").text
        assert "NIGHTWATCH" in client.get("/sleeping-cells").text
        assert client.get("/assets/app.js").status_code == 200
        assert client.get("/assets/missing.js").status_code == 404

        # Preserve API endpoints, OpenAPI docs, and clean 404 JSON on unknown /api/* routes
        assert client.get("/api/health").json()["status"] == "ok"
        assert client.get("/docs").status_code == 200
        missing_api = client.get("/api/nonexistent-route")
        assert missing_api.status_code == 404
        assert missing_api.json()["detail"] == "Not Found"

        # Never serve SQLite databases or blocked files via SPA routes
        assert client.get("/night.db").status_code == 404
        assert client.get("/night_shift.db").status_code == 404


def test_database_bootstrap_downloads_only_when_missing_and_hides_secrets(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    """DB downloads cleanly when missing, skips when present, and never logs signed URLs."""
    source_db = tmp_path / "source.db"
    db_bytes = _create_valid_empty_db(source_db)
    target_db = tmp_path / "restored.db"

    calls = 0

    class _FakeResp:
        def __init__(self, payload: bytes) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def iter_bytes(self, chunk_size: int = 65536):
            del chunk_size
            yield self._payload

    @contextmanager
    def _fake_stream(method: str, url: str, **kwargs):
        nonlocal calls
        del method, url, kwargs
        calls += 1
        yield _FakeResp(db_bytes)

    monkeypatch.setattr(httpx, "stream", _fake_stream)
    secret_url = "https://private-storage.example.com/bucket/night.db?X-Amz-Signature=TOPSECRET999"

    with caplog.at_level(logging.INFO):
        assert ensure_database_ready(target_db, secret_url) is True
        assert calls == 1
        assert target_db.exists()
        # Second check must reuse existing DB without downloading again
        assert ensure_database_ready(target_db, secret_url) is True
        assert calls == 1

    assert "TOPSECRET999" not in caplog.text

    # Corrupt payload must fail integrity validation and clean up without leaking URL secret
    corrupt_target = tmp_path / "corrupt.db"

    @contextmanager
    def _fake_corrupt_stream(method: str, url: str, **kwargs):
        del method, url, kwargs
        yield _FakeResp(b"NOT A SQLITE DATABASE")

    monkeypatch.setattr(httpx, "stream", _fake_corrupt_stream)
    with pytest.raises(DatabaseBootstrapError) as exc_info:
        ensure_database_ready(corrupt_target, secret_url)
    assert "TOPSECRET999" not in str(exc_info.value)
    assert not corrupt_target.exists()
    assert not (tmp_path / ".corrupt.db.downloading").exists()

    # Network error must never leak secret query string
    @contextmanager
    def _fake_network_error(method: str, url: str, **kwargs):
        del method, kwargs
        raise httpx.ConnectError(f"failed connecting to {url}")
        yield  # pragma: no cover

    monkeypatch.setattr(httpx, "stream", _fake_network_error)
    with pytest.raises(DatabaseBootstrapError) as net_exc:
        ensure_database_ready(corrupt_target, secret_url)
    assert "TOPSECRET999" not in str(net_exc.value)
    assert "private-storage.example.com" in str(net_exc.value)

