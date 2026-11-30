"""FastAPI アプリの組み立て（受け口）。機能ごとのルーターはここに登録する。"""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from video_node.features.analysis.controller import router as analysis_router
from video_node.features.pipeline.controller import router as pipeline_router
from video_node.features.videos.controller import router as videos_router


def create_app() -> FastAPI:
    """アプリを生成する。テストごとに独立したインスタンスを作れるよう関数にしている。"""
    app = FastAPI(title="video-node")

    @app.exception_handler(RequestValidationError)
    def validation_error(_: Request, e: RequestValidationError) -> JSONResponse:
        """422 の形は FastAPI 標準（detail の配列）のまま、入力値のエコーだけ省く。

        標準の応答は不正な入力値（`input`）をそのまま載せる。
        NaN があると JSON にできず 500 になるため載せない。
        """
        detail = [
            {"type": item["type"], "loc": item["loc"], "msg": item["msg"]} for item in e.errors()
        ]
        return JSONResponse(status_code=422, content={"detail": detail})

    @app.get("/api/health")
    def health() -> dict[str, str]:
        return {"status": "ok"}

    app.include_router(videos_router)
    app.include_router(pipeline_router)
    app.include_router(analysis_router)
    return app


app = create_app()
