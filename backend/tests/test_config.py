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


def test_sqlite_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_DATABASE_URL", "sqlite+aiosqlite:///./eaw.db")
    with pytest.raises(ValidationError, match="postgresql"):
        Settings(_env_file=None)  # type: ignore[call-arg]


def test_unknown_timezone_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("EAW_BUSINESS_TIMEZONE", "Mars/Olympus")
    with pytest.raises(ValidationError, match="TIMEZONE"):
        Settings(_env_file=None)  # type: ignore[call-arg]
