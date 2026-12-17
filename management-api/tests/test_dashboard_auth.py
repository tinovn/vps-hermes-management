"""Dashboard Hermes >= 1.0.1 không nhúng mã phiên vào trang: Caddy và unit install.sh sinh ra phải cùng dùng HERMES_AUTH_TOKEN."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

INSTALL = (Path(__file__).resolve().parents[2] / "install.sh").read_text(encoding="utf-8")


def _heredoc(target: str) -> str:
    """Nội dung tệp mà install.sh thật sự ghi ra: chạy đúng khối `cat > … <<EOF` đó bằng bash."""
    block = re.search(rf'^cat > "?{re.escape(target)}"? (<<\'?(\w+)\'?\n.*?^\2$)', INSTALL, re.M | re.S)
    assert block, target
    script = f"INSTALL_DIR=/opt/hermes DASHBOARD_PORT=9119\ncat {block[1]}\n"
    return subprocess.run(["bash", "-euc", script], capture_output=True, text=True, check=True).stdout


def test_dashboard_unit_uses_auth_token_and_domain_from_env_file() -> None:
    unit = _heredoc("/etc/systemd/system/hermes-dashboard.service")
    # ${…} phải còn nguyên để systemd thay lúc khởi động (đổi tên miền không phải sửa unit)
    assert "HERMES_DASHBOARD_PUBLIC_URL=https://${DOMAIN} HERMES_DASHBOARD_SESSION_TOKEN=${HERMES_AUTH_TOKEN} " in unit
    assert "EnvironmentFile=/opt/hermes/.env" in unit and "--port 9119" in unit


def test_caddy_sends_session_token_only_behind_cookie() -> None:
    caddy = _heredoc("${INSTALL_DIR}/Caddyfile")
    header = "header_up X-Hermes-Session-Token {$HERMES_AUTH_TOKEN}"
    assert caddy.count(header) == 1
    gated = caddy[caddy.index("handle @auth_via_cookie {"):caddy.index("respond \"Forbidden")]
    assert header in gated, "mã chỉ được gửi sau khi đã kiểm cookie"


def test_domain_change_restarts_dashboard(client, auth_headers, monkeypatch) -> None:
    """Dashboard nhận tên miền lúc khởi động: đổi tên miền mà không khởi động lại thì nó từ chối tên miền mới."""
    from unittest.mock import AsyncMock, patch

    monkeypatch.setenv("DOMAIN", "cu.example.com")
    restart = AsyncMock(return_value=(0, ""))
    with patch("hermes_mgmt.routes.status.restart", restart):
        assert client.put("/api/domain", headers=auth_headers, json={"domain": "moi.example.com"}).status_code == 200
    assert {"caddy", "hermes-dashboard"} <= {call.args[0] for call in restart.await_args_list}
