"""パイプラインの HTTP の受け口。service を呼ぶだけで、業務の判断は持たない。

`read_frame`・解析済みの検出の引き出し（analysis の `get_lookup`）・追跡の結果の引き出し
（tracking の `get_track_frame`）は FastAPI の依存として注入し、テストで差し替えられるようにする。
"""

from typing import Annotated

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse

from video_node.features.analysis.dependencies import get_lookup
from video_node.features.analysis.frame_lookup import LookupDetections
from video_node.features.pipeline import service
from video_node.features.pipeline.execution import ReadFrame
from video_node.features.pipeline.node_types import NODE_TYPES, NodeType
from video_node.features.pipeline.request_models import (
    GraphErrorItem,
    GraphErrorsResponse,
    RunRequest,
    RunResponse,
)
from video_node.features.tracking.dependencies import get_track_frame
from video_node.features.tracking.tracks import TrackFrame

router = APIRouter()


def get_read_frame() -> ReadFrame:
    """フレームを読む関数を返す依存。テストでは `app.dependency_overrides` で差し替える。"""
    return service.read_frame_data


@router.get("/api/node-types", response_model_by_alias=True)
def get_node_types() -> tuple[NodeType, ...]:
    """ノード種別の定義を返す（画面の接続判定とパラメータ入力欄の元）。"""
    return NODE_TYPES


@router.post(
    "/api/pipeline/run",
    response_model=RunResponse,
    response_model_by_alias=True,
    response_model_exclude_none=True,
)
def run_pipeline(
    request: RunRequest,
    read_frame: Annotated[ReadFrame, Depends(get_read_frame)],
    lookup: Annotated[LookupDetections, Depends(get_lookup)],
    track_frame: Annotated[TrackFrame, Depends(get_track_frame)],
) -> RunResponse | JSONResponse:
    """グラフを 1 フレーム分実行する。グラフの意味の不正は 400。"""
    try:
        return service.run_pipeline(request, read_frame, lookup, track_frame)
    except service.InvalidGraphError as e:
        body = GraphErrorsResponse(
            errors=[GraphErrorItem(code=error.code, node_id=error.node_id) for error in e.errors]
        )
        return JSONResponse(
            status_code=400, content=body.model_dump(by_alias=True, exclude_none=True)
        )
