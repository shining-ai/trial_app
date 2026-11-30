"""`POST /api/pipeline/run` の要求・応答の Pydantic モデル。

要求の「形」の不正はここで ValidationError（FastAPI の 422）にし、
グラフの「意味」の不正（未知の種別・範囲外・刻み違いなど）は graph_validation で 400 にする。

params の検証方法（設計判断）:
- 採用: `GraphNode.params` は受け取り時点では `dict[str, Any]` とし、ノードの model_validator で
  `type` が既知の種別（node_types に定義がある）のときだけ、その定義の params に合わせて
  キーの過不足と値の型を検査する（kind ごとの値の型は下の `_PARAM_VALUE_ADAPTERS`）。
  未知の種別は params を検査せずに通し、graph_validation が 400 `unknown_node_type` を返す。
  定義を node_types 1 箇所に保ったまま（ADR-0001）、422 と 400 の分離を両立できる。
- 採らなかった案 1: params を種別ごとの判別共用体（`type` を判別子）にする。
  未知の種別がモデルの段階で 422 になり、400 `unknown_node_type` が返せない。
- 採らなかった案 2: params を全種別のパラメータを省略可能で並べた 1 つのモデルにする。
  種別とキーの対応（動画入力に threshold が来た・キーが欠けた）を検査できず、
  定義の追加のたびにモデルも直す必要があり、定義が 2 箇所になる。
"""

from enum import StrEnum
from typing import Annotated, Any

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    StrictStr,
    TypeAdapter,
    ValidationError,
    model_validator,
)
from pydantic.alias_generators import to_camel

from video_node.features.pipeline.node_types import find_node_type

# 有限の数値だけを受け付ける（bool・文字列・NaN・Infinity を拒否。整数は float にする）
FiniteNumber = Annotated[float, Field(strict=True, allow_inf_nan=False)]

# パラメータの kind（node_types の VideoParam / NumberParam）ごとの値の型
_PARAM_VALUE_ADAPTERS: dict[str, TypeAdapter[Any]] = {
    "video": TypeAdapter(StrictStr | None),
    "number": TypeAdapter(FiniteNumber),
}


class _CamelModel(BaseModel):
    """camelCase の別名で読み書きするモデルの共通設定。"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True)


class GraphNode(_CamelModel):
    """グラフのノード 1 つ。params は既知の種別なら定義どおりに検査済みの値になる。"""

    id: StrictStr
    type: StrictStr
    params: dict[str, Any]

    @model_validator(mode="after")
    def _validate_params_for_known_type(self) -> "GraphNode":
        node_type = find_node_type(self.type)
        if node_type is None:
            # 未知の種別は形の検査をせず、graph_validation の unknown_node_type に任せる
            return self
        expected_ids = {param.id for param in node_type.params}
        missing = expected_ids - self.params.keys()
        unexpected = self.params.keys() - expected_ids
        if missing or unexpected:
            raise ValueError(
                f"params of {self.type} must have exactly {sorted(expected_ids)}: "
                f"missing {sorted(missing)}, unexpected {sorted(unexpected)}"
            )
        validated: dict[str, Any] = {}
        for param in node_type.params:
            try:
                validated[param.id] = _PARAM_VALUE_ADAPTERS[param.kind].validate_python(
                    self.params[param.id]
                )
            except ValidationError as e:
                raise ValueError(f"invalid value for param {param.id!r} of {self.type}") from e
        self.params = validated
        return self


class GraphEdge(_CamelModel):
    """出力ポートから入力ポートへの接続 1 本。"""

    source: StrictStr
    source_port: StrictStr
    target: StrictStr
    target_port: StrictStr


class Graph(_CamelModel):
    """画面が毎回まるごと送るグラフ。件数の上限は graph_validation（400 graph_too_large）で見る。"""

    nodes: list[GraphNode]
    edges: list[GraphEdge]


class RunRequest(_CamelModel):
    """`POST /api/pipeline/run` の要求。"""

    # 上限は 32 ビット符号付き整数。桁の大きな値でログが膨らむ・本文の解析が 400 になるのを防ぐ
    frame_index: Annotated[int, Field(strict=True, ge=0, le=2**31 - 1)]
    graph: Graph


class GraphErrorItem(_CamelModel):
    """400 応答の errors の要素。node_id は特定のノードに結びつかない不正では None。"""

    code: str
    node_id: str | None = None


class GraphErrorsResponse(_CamelModel):
    """グラフの意味の不正を表す 400 応答。"""

    errors: list[GraphErrorItem]


class NodeError(_CamelModel):
    """ノードの error。code の日本語の文言は画面の対応表が持つ。"""

    code: str


class PreviewImage(_CamelModel):
    """縮小したプレビュー画像。"""

    jpeg_base64: str
    width: int
    height: int


class SourceInfo(_CamelModel):
    """元動画の情報。"""

    width: int
    height: int
    frame_count: int
    fps: float


class VideoInputOutput(_CamelModel):
    """動画入力ノードの出力。"""

    image: PreviewImage
    source: SourceInfo


class DetectionItem(_CamelModel):
    """検出 1 件。box は元動画の座標 (x1, y1, x2, y2)。"""

    box: tuple[float, float, float, float]
    confidence: float


class PersonDetectorOutput(_CamelModel):
    """人物検出ノードの出力。"""

    detections: list[DetectionItem]


class TrackItem(_CamelModel):
    """追跡中の人物 1 人。box と confidence は対応づいた検出の値（box は元動画の座標）。"""

    box: tuple[float, float, float, float]
    track_id: int
    confidence: float


class TrackerOutput(_CamelModel):
    """追跡ノードの出力。tracks は追跡 ID の昇順。"""

    tracks: list[TrackItem]


class NodeStatus(StrEnum):
    """ノードの実行状態。execution が決め、応答にそのまま載る。"""

    OK = "ok"
    ERROR = "error"
    UPSTREAM_ERROR = "upstream_error"
    UNCONNECTED = "unconnected"


class NodeRunResult(_CamelModel):
    """ノード 1 つの実行結果。"""

    status: NodeStatus
    error: NodeError | None = None
    output: VideoInputOutput | PersonDetectorOutput | TrackerOutput | None = None


class RunResponse(_CamelModel):
    """`POST /api/pipeline/run` の 200 応答。"""

    run_id: str
    nodes: dict[str, NodeRunResult]
