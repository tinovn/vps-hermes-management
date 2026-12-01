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


# ── .env ghi an toàn, khoá hệ thống, id thành tên file, /docs ─────────────────

from unittest.mock import AsyncMock, patch  # noqa: E402

from hermes_mgmt.env_file import set_env  # noqa: E402


@pytest.mark.parametrize("value", ["a\nHERMES_MGMT_API_KEY=x", "a\rB=c", "a\0b"])
def test_set_env_tu_choi_xuong_dong_va_nul(tmp_path, value):
    env = tmp_path / ".env"
    env.write_text("FOO=1\n", encoding="utf-8")
    with pytest.raises(ValueError):
        set_env(env, "FOO", value)
    assert env.read_text(encoding="utf-8") == "FOO=1\n"


@pytest.mark.parametrize("key", ["FOO\n", "FOO\nBAR", "1FOO", "A-B", "A B", ""])
def test_set_env_tu_choi_key_sai(tmp_path, key):
    env = tmp_path / ".env"
    with pytest.raises(ValueError):
        set_env(env, key, "v")
    assert not env.exists()


def test_put_env_xuong_dong_tra_400_khong_ghi(client: TestClient, auth_headers, test_settings):
    before = test_settings.env_file.read_text(encoding="utf-8")
    run = AsyncMock()
    with patch("hermes_mgmt.routes.env_routes.run_hermes", run):
        r = client.put("/api/env/FOO", headers=auth_headers, json={"value": "x\nHERMES_MGMT_API_KEY=y"})
    assert r.status_code == 400, r.text
    run.assert_not_called()
    assert test_settings.env_file.read_text(encoding="utf-8") == before


def test_put_api_key_xuong_dong_tra_400_khong_goi_hermes(client: TestClient, auth_headers, test_settings):
    before = test_settings.env_file.read_text(encoding="utf-8")
    run = AsyncMock()
    with patch("hermes_mgmt.routes.config_routes.run_hermes", run):
        r = client.put("/api/config/api-key", headers=auth_headers, json={"provider": "openai", "api_key": "sk\nPATH=/tmp"})
    assert r.status_code == 400, r.text
    run.assert_not_called()
    assert test_settings.env_file.read_text(encoding="utf-8") == before


def test_create_user_xuong_dong_tra_400(client: TestClient, auth_headers, test_settings):
    before = test_settings.env_file.read_text(encoding="utf-8")
    r = client.post(
        "/api/auth/create-user", headers=auth_headers,
        json={"username": "admin\nHERMES_MGMT_API_KEY=y", "password": "password123"},
    )
    assert r.status_code == 400, r.text
    assert test_settings.env_file.read_text(encoding="utf-8") == before


@pytest.mark.parametrize("key", [
    "HERMES_MGMT_API_KEY", "HERMES_MGMT_SESSION_SECRET", "HERMES_LOGIN_USER", "HERMES_LOGIN_HASH",
    "HERMES_AUTH_TOKEN", "BASH_ENV", "PATH", "LD_PRELOAD", "LD_LIBRARY_PATH",
])
def test_env_key_he_thong_tra_403(client: TestClient, auth_headers, test_settings, key):
    before = test_settings.env_file.read_text(encoding="utf-8")
    run = AsyncMock()
    with patch("hermes_mgmt.routes.env_routes.run_hermes", run):
        assert client.put(f"/api/env/{key}", headers=auth_headers, json={"value": "x"}).status_code == 403
        assert client.delete(f"/api/env/{key}", headers=auth_headers).status_code == 403
    run.assert_not_called()
    assert test_settings.env_file.read_text(encoding="utf-8") == before


def _tree(root):
    return sorted(p for p in root.rglob("*"))


@pytest.mark.parametrize("rid", [".", "..", "../evil", "a.b", "a/b", "-x"])
def test_role_id_co_dau_cham_hoac_gach_cheo_bi_tu_choi(client: TestClient, auth_headers, test_settings, tmp_path, rid):
    before = _tree(tmp_path)
    r = client.post("/api/roles", headers=auth_headers, json={"id": rid, "persona": "p"})
    assert r.status_code in (400, 422), r.text
    assert _tree(tmp_path) == before


@pytest.mark.parametrize("rid", ["%2E", "%2E%2E", "a.b"])
def test_role_id_tren_url_bi_tu_choi(client: TestClient, auth_headers, rid):
    assert client.get(f"/api/roles/{rid}", headers=auth_headers).status_code in (400, 422)
    assert client.delete(f"/api/roles/{rid}", headers=auth_headers).status_code in (400, 422)
    assert client.post(f"/api/roles/{rid}/apply", headers=auth_headers).status_code in (400, 422)


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_khong_mo_tai_lieu_api(client: TestClient, path):
    assert client.get(path).status_code == 404


def test_log_khoi_dong_khong_lo_api_key(caplog):
    from hermes_mgmt.main import create_app
    caplog.set_level("INFO")
    key = config.get_settings().mgmt_api_key
    with TestClient(create_app()):
        pass
    assert "starting" in caplog.text
    assert key[:8] not in caplog.text


@pytest.mark.parametrize("gid", ["a.b", "-x", "A-UPPER"])
def test_rule_group_id_bi_tu_choi(client, auth_headers, gid):
    assert client.get(f"/api/rules/{gid}", headers=auth_headers).status_code == 400
