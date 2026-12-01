#!/usr/bin/env bash
# 2C2G 实测：冷启动耗时、稳态内存、一次知识库问答耗时。
#
# 用法（服务器上仓库根目录）：
#   bash deploy/bench.sh
#
# 说明：容器里 EAW_EMBED_PROVIDER=off，所以问答走关键词检索兜底——
# 这里测的是"没有模型算力时还能不能用"，不是向量检索的性能。
set -uo pipefail
cd "$(dirname "$0")" || exit 1

BASE=http://127.0.0.1:8080

echo "== 冷启动（down 之后重新 up，等到 api healthy）=="
docker compose down >/dev/null 2>&1
start=$(date +%s)
docker compose up -d >/dev/null 2>&1
for _ in $(seq 1 60); do
  status=$(docker inspect --format '{{.State.Health.Status}}' eaw-api 2>/dev/null || echo starting)
  if [ "$status" = "healthy" ]; then break; fi
  sleep 1
done
end=$(date +%s)
echo "  api healthy 用时：$((end - start)) 秒（含库健康检查等待与 alembic upgrade）"

echo "== 稳态内存（docker stats，单位见 MemUsage 列）=="
docker stats --no-stream --format '  {{.Name}}  {{.MemUsage}}  {{.CPUPerc}}'

echo "== 知识库问答（关键词兜底）=="
jar=$(mktemp)
curl -s -c "$jar" -X POST "$BASE/api/v1/auth/login" \
  -H 'Content-Type: application/json' \
  -d '{"username":"admin","password":"Eaw@2026demo"}' >/dev/null
csrf=$(awk '/eaw_csrf/ {print $7}' "$jar" | cut -d= -f2)
t0=$(date +%s%3N)
resp=$(curl -s -b "$jar" -X POST "$BASE/api/v1/kb/ask" \
  -H 'Content-Type: application/json' -H "X-CSRF-Token: $csrf" \
  -d '{"question":"撤销收货需要满足什么条件？"}')
t1=$(date +%s%3N)
echo "  耗时：$((t1 - t0)) ms"
echo "$resp" | head -c 400
echo
rm -f "$jar"
