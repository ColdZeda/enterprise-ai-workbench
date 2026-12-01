"""连通性测试的地址闸门（只在这一处判定）。

为什么需要：这个接口会拿**用户填的 URL** 发请求，等于给了一个"让服务器去访问某个地址"的口子。
云厂商的元数据服务（`169.254.169.254`）就在内网，能读的地方能拿到实例角色凭据。

三条限制（D-029），dev 与 prod **同一套**：

1. 只允许 `http` / `https`——`file://`、`gopher://` 这些不是"模型端点"；
2. 调用侧 5 秒超时且**不跟随重定向**（否则一次 302 就能绕过第 1 条）；
3. 拒绝 `169.254.0.0/16`（链路本地，含各家云元数据）。

**故意不拦私网与 localhost**：dev 要连本机 ollama / 内网 vLLM，拦了这条按钮就没法用。
代价是"超管可以把服务器指向内网地址"——但超管本来就能改 `.env` 重启服务，
这条口子不新增权限，只是少绕一圈。

已知不足：只检查**字面 IP**，不做 DNS 解析。用域名解析到 169.254.x.x 的情况拦不住；
要拦就得在解析结果上判断，那会引入 DNS rebinding 与阻塞问题，收益不值。
"""

from __future__ import annotations

import ipaddress
from urllib.parse import urlparse

from app.core.errors import BadRequestError

METADATA_NETWORK = ipaddress.ip_network("169.254.0.0/16")
ALLOWED_SCHEMES = ("http", "https")


def _is_metadata_address(host: str) -> bool:
    """字面 IP 且落在链路本地段。域名一律放行（见模块 docstring 的"已知不足"）。"""
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if address.version == 6 and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.version == 4 and address in METADATA_NETWORK


def check_url(raw: str, *, label: str = "端点") -> str:
    """校验并返回规范化后的 URL（去掉首尾空白）。不合格抛 `BadRequestError`。"""
    url = (raw or "").strip()
    if not url:
        raise BadRequestError(f"{label}不能为空")

    parsed = urlparse(url)
    if parsed.scheme.lower() not in ALLOWED_SCHEMES:
        raise BadRequestError(f"{label}只支持 http / https，收到「{parsed.scheme or '空'}」")
    host = parsed.hostname
    if not host:
        raise BadRequestError(f"{label}里没有主机名：{url}")
    if _is_metadata_address(host):
        raise BadRequestError(f"{label}不能指向链路本地地址（{host}，云元数据服务在该网段）")
    return url
