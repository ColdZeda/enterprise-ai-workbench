# 后端镜像：**只装运行期依赖**，不装 embed extra。
# 服务器上向量化与精排一律走 remote 或 off（plan §期四）：2C2G 跑不动本地模型，
# 装了 sentence-transformers + torch 只会把镜像撑到 2 GB 以上，内存也不够。
#
# 构建上下文是**仓库根**（见 deploy/docker-compose.yml 的 build.context），
# 配合根目录 .dockerignore 把 node_modules / .venv / docs 挡在外面。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON=3.12

# curl 给健康检查用；deploy/smoke.sh 里也用它
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

# uv 从 PyPI 装（可走镜像），不从 ghcr 拉——国内机器拉 ghcr 经常超时
ARG PIP_INDEX_URL=https://pypi.tuna.tsinghua.edu.cn/simple
ARG UV_VERSION=0.11.2
RUN pip install --no-cache-dir --index-url "$PIP_INDEX_URL" "uv==${UV_VERSION}"

WORKDIR /app

# 先只拷依赖清单：改代码不会让依赖层失效
# --no-cache 不留下载缓存，镜像能小 100~200 MB（只传一次却要占服务器磁盘）
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project --no-cache

COPY backend/app ./app
COPY backend/alembic ./alembic
COPY backend/alembic.ini ./
COPY backend/scripts ./scripts
# 知识库语料在**仓库根**的 seed/kb（不是 backend/seed）：
# kb_reseed.py 用 `parents[2]`（= 仓库根）去找它，容器里 /app/scripts 的 parents[2] 就是 /，
# 所以必须放到 /seed 而不是 /app/seed。
COPY seed /seed

ENV PATH="/app/.venv/bin:$PATH"

EXPOSE 8000

# 启动时先跑迁移再起服务：容器重建不会漏版本；表已是最新时这条是空操作。
# **不做种子**——种子会清库，绝不能挂在容器启动上。
CMD ["sh", "-c", "alembic upgrade head && uvicorn app.main:app --host 0.0.0.0 --port 8000"]
