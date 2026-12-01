#!/usr/bin/env bash
# 首次部署：生成 .env（随机数据库口令与 SECRET_KEY）→ 起三容器 → 打印状态。
#
# 用法（在服务器上，仓库根解压好之后）：
#   bash deploy/bootstrap.sh
#
# 演示数据**不在这里灌**：reset_demo 会清库，绝不能挂在启动上。
# 需要的话单独跑（见 README 的"第一件事"）：
#   docker compose -f deploy/docker-compose.yml exec api python scripts/reset_demo.py --yes
#   docker compose -f deploy/docker-compose.yml exec api python scripts/kb_reseed.py
set -euo pipefail

cd "$(dirname "$0")"

if [ -f .env ]; then
  echo ".env 已存在，跳过生成（要重生成就自己删掉它）"
else
  cp .env.example .env
  secret="$(openssl rand -hex 32)"
  dbpass="$(openssl rand -hex 16)"
  # 只改这两行，其余注释与开关保持 .env.example 原样（ASCII，不会被 sed 弄坏）
  sed -i "s|^EAW_SECRET_KEY=.*|EAW_SECRET_KEY=${secret}|" .env
  sed -i "s|^POSTGRES_PASSWORD=.*|POSTGRES_PASSWORD=${dbpass}|" .env
  chmod 600 .env
  echo ".env 已生成：随机 SECRET_KEY 与数据库口令，权限 600"
fi

docker compose up -d
sleep 5
docker compose ps
echo
echo "前端：http://<本机IP>:$(grep -E '^WEB_PORT=' .env | cut -d= -f2 || echo 8080)/"
