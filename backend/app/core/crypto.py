"""模型密钥的加解密与掩码（期四补丁 D）。

红线（`AGENTS.md` §1.13）：**密钥不进聊天、不进 Git、不进文档、不进日志**。
这一层只做三件事：加密、解密、给页面一个"尾 4 位"的掩码。别处不要再碰明文。

派生方式：`EAW_SECRET_KEY` 经 **HKDF-SHA256** 派生 32 字节 → urlsafe base64 → Fernet。
不用 `secret_key` 直接当 Fernet key，是因为它还要签 JWT——两处用途分开派生，
以后换 JWT 的算法也不会把已有密文弄坏。

**换 `EAW_SECRET_KEY` 之后旧密文解不开**：`decrypt()` 返回 `None`。调用方必须把它显示成
"需要重新填写"，不能当成空值（当成空值就等于悄悄降级成"没配模型"，
用户会以为是模型坏了而不是密钥换了）。
"""

from __future__ import annotations

import base64
from functools import lru_cache

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

# 固定的上下文信息：同一个 secret_key 在这里只派生出一把钥匙。
# 改它等于换钥匙（已有密文全部解不开），**不要改**。
_HKDF_SALT = b"eaw-sys-config"
_HKDF_INFO = b"sys_config.secret.v1"


@lru_cache(maxsize=4)
def _fernet(secret_key: str) -> Fernet:
    derived = HKDF(
        algorithm=hashes.SHA256(),
        length=32,
        salt=_HKDF_SALT,
        info=_HKDF_INFO,
    ).derive(secret_key.encode("utf-8"))
    return Fernet(base64.urlsafe_b64encode(derived))


def encrypt(plaintext: str, *, secret_key: str) -> str:
    """加密一段文本。空串不加密（调用方该在写库前就跳过空值）。"""
    return _fernet(secret_key).encrypt(plaintext.encode("utf-8")).decode("ascii")


def decrypt(token: str, *, secret_key: str) -> str | None:
    """解密；解不开（换了密钥 / 值被手改成明文）返回 `None`。"""
    if not token:
        return None
    try:
        return _fernet(secret_key).decrypt(token.encode("utf-8")).decode("utf-8")
    except (InvalidToken, ValueError):
        return None


def mask(secret: str | None) -> str | None:
    """`sk-abc...` → `sk-****abcd`；太短就整体打码，绝不留前 4 位以外的东西。"""
    if not secret:
        return None
    if len(secret) <= 8:
        return "****"
    return f"{secret[:3]}****{secret[-4:]}"
