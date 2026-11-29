"""解析の API（`/api/analysis`・`/api/analysis/start`・`/api/analysis/cancel`）の要求・応答。"""

from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, StrictStr
from pydantic.alias_generators import to_camel

# 上限は 32 ビット符号付き整数（`POST /api/pipeline/run` の frameIndex と同じ）
FrameNumber = Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]


class _CamelModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class StartRequest(_CamelModel):
    video: StrictStr
    start: FrameNumber
    end: FrameNumber


class CancelRequest(_CamelModel):
    video: StrictStr


class RangeOut(_CamelModel):
    start: int
    end: int


class RunningOut(_CamelModel):
    video: str
    start: int
    end: int
    processed: int
    total: int


class FailureOut(_CamelModel):
    """失敗したフレーム番号と理由の code（保存の失敗 save_failed では範囲の最後のフレーム番号）。"""

    frame_index: int
    code: str


class StatusResponse(_CamelModel):
    """解析の状態。saved・failure は指定した動画の分、running は全体の分。無ければ null。"""

    video: str
    saved: RangeOut | None
    running: RunningOut | None
    failure: FailureOut | None


class ErrorItem(_CamelModel):
    code: str


class ErrorsResponse(_CamelModel):
    errors: list[ErrorItem]
