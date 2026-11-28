"""日志脱敏：宁可多打码，不可漏一条。

这些用例是"兜底防线"的证据——将来谁新增一处日志忘了脱敏，
只要它经过 logging，就还有这一层。
"""

from __future__ import annotations

import logging

from app.core.logging import MASK, RedactionFilter, redact


def test_password_is_masked() -> None:
    assert "hunter2" not in redact("login password=hunter2 ok")
    assert MASK in redact("login password=hunter2 ok")


def test_json_style_key_is_masked() -> None:
    out = redact('payload {"api_key": "sk-abcdef123456", "name": "张三"}')
    assert "sk-abcdef123456" not in out
    assert "张三" in out


def test_authorization_header_is_masked() -> None:
    out = redact("Authorization: Bearer abc.def.ghi123456789")
    assert "abc.def.ghi123456789" not in out


def test_jwt_is_masked() -> None:
    jwt = (
        "eyJhbGciOiJIUzI1NiJ9"
        ".eyJzdWIiOiIxMjM0NTY3ODkwIn0"
        ".dozjgNryP4J3jVmNHl0w5N_XgL0n3I9PlFUP0THsR8U"
    )
    out = redact(f"token raw {jwt}")
    assert jwt not in out


def test_database_url_password_is_masked() -> None:
    out = redact("postgresql+asyncpg://eaw:supersecret@localhost:5432/eaw")
    assert "supersecret" not in out
    assert "eaw" in out


def test_non_sensitive_text_untouched() -> None:
    text = "采购申请 PR-20261129-0001 已审批通过，金额 1200.00"
    assert redact(text) == text


def test_redact_is_idempotent() -> None:
    once = redact("password=abc123")
    assert redact(once) == once


def test_filter_rewrites_record_before_handlers() -> None:
    record = logging.LogRecord(
        name="test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="connect %s with password=%s",
        args=("db", "topsecret"),
        exc_info=None,
    )
    assert RedactionFilter().filter(record) is True
    assert "topsecret" not in record.getMessage()
