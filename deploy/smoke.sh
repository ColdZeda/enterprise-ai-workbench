#!/usr/bin/env bash
# 部署后自检：三个容器都在、静态页能取、API 健康、登录能过、nginx 反代正常。
#
# 用法（服务器上仓库根目录）：
#   bash deploy/smoke.sh              # 默认打本机 8080
#   BASE=http://1.2.3.4:8080 bash deploy/smoke.sh
set -uo pipefail

BASE="${BASE:-http://127.0.0.1:8080}"
cd "$(dirname "$0")"

fail=0
check() {
  local name="$1" expect="$2" got="$3"
  if [ "$got" = "$expect" ]; then
    printf '  ok   %-28s %s\n' "$name" "$got"
  else
    printf '  FAIL %-28s 期望 %s 实际 %s\n' "$name" "$expect" "$got"
    fail=1
  fi
}

code() { curl -s -o /dev/null -w '%{http_code}' "$@"; }

echo "== 容器 =="
docker compose ps --format '  {{.Name}}  {{.Status}}'

echo "== 静态与前端 =="
check "GET /" 200 "$(code "$BASE/")"
check "GET /healthz(nginx)" 200 "$(code "$BASE/healthz")"

echo "== API 直连（容器内）=="
check "GET /healthz(api)" 200 "$(code http://127.0.0.1:8000/healthz)"

echo "== 经 nginx 的 API =="
check "POST /api/v1/auth/login" 200 "$(code -X POST "$BASE/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"Eaw@2026demo"}')"
check "GET /api/v1/notice/unread-count(未登录)" 401 "$(code "$BASE/api/v1/notice/unread-count")"

echo "== 内存 =="
docker stats --no-stream --format '  {{.Name}}  {{.MemUsage}}  {{.CPUPerc}}'

echo
if [ "$fail" -eq 0 ]; then echo "全部通过"; else echo "有失败项"; fi
exit "$fail"
