"""解析の HTTP の受け口。service を呼ぶだけで、業務の判断は持たない。

待ちのある処理（中断）でイベントループを止めないよう、同期の `def` にする（スレッドプールで動く）。
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query
from fastapi.responses import JSONResponse

from video_node.features.analysis import service
from video_node.features.analysis.dependencies import get_runner
from video_node.features.analysis.request_models import (
    CancelRequest,
    ErrorItem,
    ErrorsResponse,
    FailureOut,
    RangeOut,
    RunningOut,
    StartRequest,
    StatusResponse,
)
from video_node.features.analysis.runner import AnalysisRunner, AnalysisRunningError
from video_node.lib.errors import DomainError

router = APIRouter()

Runner = Annotated[AnalysisRunner, Depends(get_runner)]


@router.get("/api/analysis", response_model=StatusResponse, response_model_by_alias=True)
def get_status(runner: Runner, video: Annotated[str, Query()]) -> StatusResponse | JSONResponse:
    """動画の解析の状態を返す。"""
    try:
        return _to_response(service.get_status(runner, video))
    except DomainError as e:
        return _error(e)


@router.post(
    "/api/analysis/start",
    response_model=StatusResponse,
    response_model_by_alias=True,
    status_code=202,
)
def start(runner: Runner, request: StartRequest) -> StatusResponse | JSONResponse:
    """解析を始める。走っている解析があれば 409。"""
    try:
        return _to_response(service.start(runner, request.video, request.start, request.end))
    except DomainError as e:
        return _error(e)


@router.post("/api/analysis/cancel", response_model=StatusResponse, response_model_by_alias=True)
def cancel(runner: Runner, request: CancelRequest) -> StatusResponse | JSONResponse:
    """その動画の解析が走っていれば止める。"""
    try:
        return _to_response(service.cancel(runner, request.video))
    except DomainError as e:
        return _error(e)


def _error(e: DomainError) -> JSONResponse:
    status = 409 if isinstance(e, AnalysisRunningError) else 400
    body = ErrorsResponse(errors=[ErrorItem(code=e.code)])
    return JSONResponse(status_code=status, content=body.model_dump(by_alias=True))


def _to_response(status: service.AnalysisStatus) -> StatusResponse:
    return StatusResponse(
        video=status.video,
        saved=RangeOut(start=status.saved.start, end=status.saved.end) if status.saved else None,
        running=(
            RunningOut(
                video=status.running.video,
                start=status.running.start,
                end=status.running.end,
                processed=status.running.processed,
                total=status.running.total,
            )
            if status.running
            else None
        ),
        failure=(
            FailureOut(frame_index=status.failure.frame_index, code=status.failure.code)
            if status.failure
            else None
        ),
    )
