import os
from contextlib import asynccontextmanager

from fastapi import FastAPI

from video_node.config import Settings, load_settings
from video_node.health.health_router import router as health_router


def create_app(settings: Settings | None = None) -> FastAPI:
    """設定を受け取り、ルートを登録したアプリを作る。"""
    settings = settings or load_settings(os.environ)

    @asynccontextmanager
    async def lifespan(app_: FastAPI):
        settings.data_dir.mkdir(parents=True, exist_ok=True)
        yield

    app = FastAPI(title="動画AI解析ノードアプリ", lifespan=lifespan)
    app.state.settings = settings
    app.include_router(health_router)
    return app


app = create_app()
