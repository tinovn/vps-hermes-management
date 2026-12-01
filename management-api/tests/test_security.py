"""Giới hạn đoán mật khẩu theo IP thật và không chạy với khoá mặc định (rà soát bảo mật 01/12/2026)."""
from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from starlette.requests import Request

from hermes_mgmt import config, deps


def _request(host: str, xff: str | None = None) -> Request:
    headers = [(b"x-forwarded-for", xff.encode())] if xff else []
    return Request({"type": "http", "method": "POST", "path": "/", "headers": headers, "client": (host, 12345)})


@pytest.fixture(autouse=True)
def _fresh_limiter():
    deps._rate_limiter._store.clear()
    yield
    deps._rate_limiter._store.clear()


def test_ket_noi_thang_bo_qua_x_forwarded_for():
    assert deps.RateLimiter()._client_ip(_request("45.1.2.3", "103.130.216.5")) == "45.1.2.3"


def test_qua_caddy_lay_gia_tri_cuoi():
    limiter = deps.RateLimiter()
    assert limiter._client_ip(_request("127.0.0.1", "8.8.8.8")) == "8.8.8.8"
    assert limiter._client_ip(_request("127.0.0.1", "1.1.1.1, 8.8.8.8")) == "8.8.8.8"


def test_doi_x_forwarded_for_lien_tuc_van_bi_khoa(client: TestClient):
    body = {"username": "admin", "password": "sai"}
    for i in range(deps._RATE_MAX_FAILURES):
        r = client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": f"10.0.0.{i}"})
        assert r.status_code == 401, r.text
    r = client.post("/api/auth/login", json=body, headers={"X-Forwarded-For": "10.9.9.9"})
    assert r.status_code == 429


@pytest.mark.parametrize("key,secret", [
    ("changeme", "s" * 32),
    ("k" * 32, "changeme"),
    ("changeme-set-HERMES_MGMT_API_KEY-in-env", "s" * 32),
    ("k" * 32, "changeme-set-HERMES_MGMT_SESSION_SECRET-in-env"),
    ("", ""),
])
def test_khoa_mac_dinh_bi_thay_bang_ngau_nhien(monkeypatch, key, secret):
    monkeypatch.setenv("HERMES_MGMT_API_KEY", key)
    monkeypatch.setenv("HERMES_MGMT_SESSION_SECRET", secret)
    config.get_settings.cache_clear()
    try:
        s = config.get_settings()  # không được dừng agent
        assert s.mgmt_api_key not in config._INSECURE_SECRETS and len(s.mgmt_api_key) >= 32
        assert s.session_secret not in config._INSECURE_SECRETS and len(s.session_secret) >= 32
        if key in config._INSECURE_SECRETS:
            assert s.mgmt_api_key != key
    finally:
        config.get_settings.cache_clear()


def test_bearer_changeme_bi_tu_choi(monkeypatch):
    from hermes_mgmt.auth import bearer_matches
    monkeypatch.setenv("HERMES_MGMT_API_KEY", "changeme")
    monkeypatch.setenv("HERMES_MGMT_SESSION_SECRET", "changeme")
    config.get_settings.cache_clear()
    try:
        s = config.get_settings()
        for known in ("changeme", "changeme-set-HERMES_MGMT_API_KEY-in-env", ""):
            assert not bearer_matches(f"Bearer {known}", s.mgmt_api_key)
    finally:
        config.get_settings.cache_clear()


def test_khoa_that_giu_nguyen(monkeypatch):
    monkeypatch.setenv("HERMES_MGMT_API_KEY", "k" * 32)
    monkeypatch.setenv("HERMES_MGMT_SESSION_SECRET", "s" * 32)
    config.get_settings.cache_clear()
    try:
        s = config.get_settings()
        assert (s.mgmt_api_key, s.session_secret) == ("k" * 32, "s" * 32)
    finally:
        config.get_settings.cache_clear()
