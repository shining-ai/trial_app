# 開発用イメージ。GPU は compose の device 予約で渡す（CUDA ランタイムは PyTorch の wheel に同梱される前提）
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.10.8 /uv /uvx /bin/

# opencv-python（ultralytics の依存）が要求するシステムライブラリ
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgl1 libglib2.0-0 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app
# ホスト側の backend/.venv と混ざらないよう、コンテナ内の仮想環境は別の場所に置く
ENV UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_LINK_MODE=copy

COPY pyproject.toml uv.lock .python-version ./
RUN uv sync --frozen --no-install-project
COPY src ./src
RUN uv sync --frozen

EXPOSE 8000
CMD ["uv", "run", "--frozen", "uvicorn", "video_node.main:app", "--host", "0.0.0.0", "--port", "8000", "--reload", "--app-dir", "src"]
