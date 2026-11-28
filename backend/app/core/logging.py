"""日志：统一格式 + 强制脱敏。

脱敏不是"记得别打印密码"，而是**在 handler 层兜底**：即便某处代码手滑把
`Authorization` 或连接串打进日志，落盘前也会被替换掉（plan §8.2 脱敏项）。
"""

from __future__ import annotations

import logging
import logging.config
import re
from typing import Any, Final

# 键名命中即打码
_SENSITIVE_KEYS: Final = (
    "password",
    "passwd",
    "pwd",
    "passphrase",
    "secret",
    "token",
    "api_key",
    "apikey",
    "access_key",
    "authorization",
    "cookie",
    "set-cookie",
    "file_base64",
    "base64",
    "private_key",
    "client_secret",
)

_KEY_PATTERN: Final = re.compile(
    r"(?i)([\"']?)\b(" + "|".join(re.escape(k) for k in _SENSITIVE_KEYS) + r")\b([\"']?)"
    r"(\s*[=:]\s*)(\"[^\"]*\"|'[^']*'|[^\s,;&)\]}]+)"
)

_BEARER_PATTERN: Final = re.compile(r"(?i)\b(bearer)\s+[A-Za-z0-9._\-+/=]{8,}")

# 形如 eyJhbGciOi... 的 JWT
_JWT_PATTERN: Final = re.compile(
    r"\beyJ[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\.[A-Za-z0-9_\-]{8,}\b"
)

# postgresql+asyncpg://user:password@host/db 中的密码段
_DB_URL_PATTERN: Final = re.compile(r"(?i)\b(postgresql(?:\+\w+)?://[^:/@\s]+):[^@\s]+@")

MASK: Final = "***"


def _mask_key(match: re.Match[str]) -> str:
    """保留键名、引号与分隔符，只把值换掉。"""
    lead, key, trail, sep, value = match.groups()
    if len(value) >= 2 and value[0] in "\"'" and value[-1] == value[0]:
        value = f"{value[0]}{MASK}{value[0]}"
    else:
        value = MASK
    return f"{lead}{key}{trail}{sep}{value}"


def redact(text: str) -> str:
    """把一段文本里的敏感信息替换掉。幂等。

    顺序有讲究：先打掉"自带前缀"的整段凭证（连接串 / JWT / Bearer），
    再按键名打码。反过来的话 `Authorization: Bearer xxx` 会先把 `Bearer`
    当成值打掉，后面那个真正的 token 反而留在原地。
    """
    if not text:
        return text
    cleaned = _DB_URL_PATTERN.sub(lambda m: f"{m.group(1)}:{MASK}@", text)
    cleaned = _JWT_PATTERN.sub(f"{MASK}jwt{MASK}", cleaned)
    cleaned = _BEARER_PATTERN.sub(lambda m: f"{m.group(1)} {MASK}", cleaned)
    cleaned = _KEY_PATTERN.sub(_mask_key, cleaned)
    return cleaned


class RedactionFilter(logging.Filter):
    """在格式化之前改写 record，保证任何 handler 拿到的都是已脱敏文本。"""

    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
        except Exception:
            return True
        cleaned = redact(message)
        if cleaned != message:
            record.msg = cleaned
            record.args = ()
        return True


def setup_logging(level: str = "INFO", *, json_logs: bool = False) -> None:
    config: dict[str, Any] = {
        "version": 1,
        "disable_existing_loggers": False,
        "filters": {
            "redact": {"()": "app.core.logging.RedactionFilter"},
        },
        "formatters": {
            "default": {
                "format": "%(asctime)s %(levelname)-7s [%(name)s] %(message)s",
                "datefmt": "%Y-%m-%d %H:%M:%S",
            },
        },
        "handlers": {
            "console": {
                "class": "logging.StreamHandler",
                "formatter": "default",
                "filters": ["redact"],
                "stream": "ext://sys.stdout",
            },
        },
        "root": {"level": level.upper(), "handlers": ["console"]},
        "loggers": {
            # SQL 日志复用同一套脱敏，避免 echo=true 时把参数打出去
            "sqlalchemy.engine": {"level": "WARNING", "propagate": True},
            "uvicorn.access": {"level": level.upper(), "propagate": True},
        },
    }
    if json_logs:  # pragma: no cover - 本期只实现文本格式，保留开关位置
        config["formatters"]["default"] = {
            "()": "logging.Formatter",
            "format": (
                '{"ts":"%(asctime)s","level":"%(levelname)s",'
                '"logger":"%(name)s","msg":"%(message)s"}'
            ),
            "datefmt": "%Y-%m-%dT%H:%M:%S%z",
        }
    logging.config.dictConfig(config)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
