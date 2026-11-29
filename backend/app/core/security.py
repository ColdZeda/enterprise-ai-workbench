"""口令与令牌。

三条不能让步的设计（plan §6.3）：

1. **PyJWT**，不是 python-jose（后者有算法混淆漏洞）。解码时**只接受一个算法**，
   且用 `require` 强制校验 `exp/iat/sub/jti/iss/aud`——少一个字段就拒绝。
2. JWT 放 **httpOnly cookie**，不放 localStorage，前端拿不到 token。
3. 会话撤销靠 `sys_user.token_version`：令牌里带 `ver`，与库里不一致即失效。

`__Host-` 前缀只在 prod 用：它要求 Secure，而本地 dev 是 http://127.0.0.1。
"""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Final, Literal

import bcrypt
import jwt
from jwt.exceptions import InvalidTokenError

from app.core.config import get_settings
from app.core.errors import UnauthorizedError

TokenType = Literal["access", "refresh"]

# 用常量而不是裸字符串做比较：避免 bandit 把 `token_type == "access"`
# 误判成"硬编码口令比较"，也让取名只有一处。
# 这两个常量是令牌**类型**，不是密钥本体，所以显式豁免 S105。
TOKEN_ACCESS: Final = "access"  # noqa: S105
TOKEN_REFRESH: Final = "refresh"  # noqa: S105

# bcrypt 只取前 72 字节，超长口令会被静默截断——宁可显式拒绝，也不要"两个不同口令都能登录"
MAX_PASSWORD_BYTES: Final = 72
MIN_PASSWORD_LEN: Final = 8

JWT_ALGORITHM: Final = "HS256"
REQUIRED_CLAIMS: Final = ("exp", "iat", "sub", "jti", "iss", "aud")


class TokenError(UnauthorizedError):
    code = "TOKEN_INVALID"
    default_message = "登录凭证无效或已过期"


# ---------------------------------------------------------------- 口令


def hash_password(plain: str) -> str:
    if len(plain) < MIN_PASSWORD_LEN:
        raise ValueError(f"口令至少 {MIN_PASSWORD_LEN} 位")
    raw = plain.encode("utf-8")
    if len(raw) > MAX_PASSWORD_BYTES:
        raise ValueError(f"口令过长：bcrypt 上限 {MAX_PASSWORD_BYTES} 字节")
    return bcrypt.hashpw(raw, bcrypt.gensalt(rounds=12)).decode("ascii")


def verify_password(plain: str, hashed: str) -> bool:
    """校验失败一律返回 False，不区分"用户不存在"和"口令错"，避免账号枚举。"""
    try:
        return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("ascii"))
    except (ValueError, UnicodeEncodeError):
        return False


# ---------------------------------------------------------------- 令牌


@dataclass(frozen=True, slots=True)
class TokenPayload:
    user_id: int
    token_type: TokenType
    version: int
    jti: str
    issued_at: datetime
    expires_at: datetime


def _ttl(token_type: TokenType) -> timedelta:
    settings = get_settings()
    if token_type == TOKEN_ACCESS:
        return timedelta(minutes=settings.access_token_ttl_minutes)
    return timedelta(days=settings.refresh_token_ttl_days)


def create_token(user_id: int, version: int, token_type: TokenType) -> tuple[str, TokenPayload]:
    settings = get_settings()
    now = datetime.now(UTC)
    expires_at = now + _ttl(token_type)
    jti = secrets.token_urlsafe(16)
    claims = {
        "sub": str(user_id),
        "jti": jti,
        "typ": token_type,
        "ver": version,
        "iat": int(now.timestamp()),
        "exp": int(expires_at.timestamp()),
        "iss": settings.jwt_issuer,
        "aud": settings.jwt_audience,
    }
    token = jwt.encode(claims, settings.secret_key, algorithm=JWT_ALGORITHM)
    return token, TokenPayload(
        user_id=user_id,
        token_type=token_type,
        version=version,
        jti=jti,
        issued_at=now,
        expires_at=expires_at,
    )


def decode_token(token: str, *, expected_type: TokenType) -> TokenPayload:
    settings = get_settings()
    try:
        claims = jwt.decode(
            token,
            settings.secret_key,
            algorithms=[JWT_ALGORITHM],  # 单算法白名单，防 alg=none / RS256 混淆
            audience=settings.jwt_audience,
            issuer=settings.jwt_issuer,
            options={"require": list(REQUIRED_CLAIMS)},
        )
    except InvalidTokenError as exc:
        raise TokenError() from exc

    if claims.get("typ") != expected_type:
        # 拿 refresh 当 access 用（或反过来）必须拒绝
        raise TokenError("令牌类型不匹配")

    try:
        user_id = int(claims["sub"])
        version = int(claims["ver"])
    except (KeyError, TypeError, ValueError) as exc:
        raise TokenError() from exc

    return TokenPayload(
        user_id=user_id,
        token_type=expected_type,
        version=version,
        jti=str(claims["jti"]),
        issued_at=datetime.fromtimestamp(int(claims["iat"]), tz=UTC),
        expires_at=datetime.fromtimestamp(int(claims["exp"]), tz=UTC),
    )


# ---------------------------------------------------------------- CSRF


def new_csrf_token() -> str:
    return secrets.token_urlsafe(32)


def csrf_matches(cookie_value: str | None, header_value: str | None) -> bool:
    """双重提交：cookie 与请求头必须存在且相等。用 `compare_digest` 防时序侧信道。"""
    if not cookie_value or not header_value:
        return False
    return secrets.compare_digest(cookie_value, header_value)
