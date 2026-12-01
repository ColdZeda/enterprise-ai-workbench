"""配置校验：危险配置必须在启动前失败，而不是运行到一半才发现。"""

from __future__ import annotations

import pytest
from app.core.config import DEV_SECRET_PLACEHOLDER, Settings
from pydantic import ValidationError


def test_dev_uses_placeholder_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_APP_ENV", "dev")
    monkeypatch.delenv("EAW_SECRET_KEY", raising=False)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.secret_key == DEV_SECRET_PLACEHOLDER
    assert settings.cookie_secure is False
    assert settings.docs_enabled is True


def test_prod_rejects_placeholder_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_APP_ENV", "prod")
    monkeypatch.delenv("EAW_SECRET_KEY", raising=False)
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_prod_rejects_short_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_APP_ENV", "prod")
    monkeypatch.setenv("EAW_SECRET_KEY", "too-short")
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_prod_with_long_secret_hardens_defaults(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_APP_ENV", "prod")
    monkeypatch.setenv("EAW_SECRET_KEY", "k" * 40)
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.is_prod is True
    assert settings.cookie_secure is True
    assert settings.docs_enabled is False
    assert settings.access_cookie_name.startswith("__Host-")


def test_prod_can_run_on_plain_http_for_demo(monkeypatch: pytest.MonkeyPatch) -> None:
    """演示机没有证书：`EAW_INSECURE_HTTP=true` 同时放弃 `__Host-` 前缀与 Secure。

    这两件事必须一起做——`__Host-` 前缀本身就要求 Secure，只去掉 Secure 会让浏览器
    直接拒收 Cookie，表现是"登录成功但立刻又变未登录"。
    """
    monkeypatch.setenv("EAW_APP_ENV", "prod")
    monkeypatch.setenv("EAW_SECRET_KEY", "k" * 40)
    monkeypatch.setenv("EAW_INSECURE_HTTP", "true")
    settings = Settings(_env_file=None)  # type: ignore[call-arg]
    assert settings.cookie_secure is False
    assert settings.use_host_prefix is False
    assert settings.access_cookie_name == "eaw_access"


def test_sqlite_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_DATABASE_URL", "sqlite+aiosqlite:///./eaw.db")
    with pytest.raises(ValidationError, match="postgresql"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_unknown_timezone_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_BUSINESS_TIMEZONE", "Mars/Olympus")
    with pytest.raises(ValidationError, match="TIMEZONE"):
        Settings(_env_file=None)  # type: ignore[call-arg]
