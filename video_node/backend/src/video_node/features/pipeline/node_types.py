"""ノード種別の定義の唯一の置き場所（ADR-0001）。

画面は `GET /api/node-types` でこの定義を受け取り、接続・配置の可否とパラメータの入力欄を作る。
サーバー側の検証（graph_validation）と実行（execution）もこの定義だけを見る。
モデルは camelCase の別名を持ち、`model_dump(by_alias=True)` でそのまま API の応答の形になる。
"""

from typing import Literal

from pydantic import BaseModel, ConfigDict
from pydantic.alias_generators import to_camel

from video_node.features.analysis.constants import MIN_SAVED_CONFIDENCE


class _DefinitionModel(BaseModel):
    """定義の共通設定。camelCase の別名で出力し、値は変更不可にする。"""

    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, frozen=True)


class InputPort(_DefinitionModel):
    """入力ポート。max_connections はこの入力につなげる出力の数の上限（None は無制限）。"""

    id: str
    data_type: str
    max_connections: int | None


class OutputPort(_DefinitionModel):
    """出力ポート。"""

    id: str
    data_type: str


class VideoParam(_DefinitionModel):
    """動画ファイル名を選ぶパラメータ。値は文字列か null（未選択）。"""

    id: str
    kind: Literal["video"] = "video"


class NumberParam(_DefinitionModel):
    """範囲と刻みのある数値パラメータ。"""

    id: str
    kind: Literal["number"] = "number"
    min: float
    max: float
    step: float
    default: float


class NodeType(_DefinitionModel):
    """ノード種別。max_instances はキャンバスに置ける数の上限（None は無制限）。"""

    type: str
    label: str
    max_instances: int | None
    inputs: tuple[InputPort, ...]
    outputs: tuple[OutputPort, ...]
    params: tuple[VideoParam | NumberParam, ...]


# 画像のデータ種別。動画入力の出力と人物検出の入力をつなぐ
_IMAGE_DATA_TYPE = "image"
# 検出結果のデータ種別。人物検出の出力と追跡の入力をつなぐ
_DETECTIONS_DATA_TYPE = "detections"

# execution が種別ごとの振る舞いを選ぶために参照するポート・パラメータの ID
IMAGE_PORT_ID = "image"
DETECTIONS_PORT_ID = "detections"
VIDEO_PARAM_ID = "video"
THRESHOLD_PARAM_ID = "threshold"
TRACKS_PORT_ID = "tracks"

VIDEO_INPUT = NodeType(
    type="video_input",
    label="動画入力",
    max_instances=1,
    inputs=(),
    outputs=(OutputPort(id=IMAGE_PORT_ID, data_type=_IMAGE_DATA_TYPE),),
    params=(VideoParam(id=VIDEO_PARAM_ID),),
)

PERSON_DETECTOR = NodeType(
    type="person_detector",
    label="人物検出",
    max_instances=None,
    inputs=(InputPort(id=IMAGE_PORT_ID, data_type=_IMAGE_DATA_TYPE, max_connections=1),),
    outputs=(OutputPort(id=DETECTIONS_PORT_ID, data_type=_DETECTIONS_DATA_TYPE),),
    params=(
        NumberParam(
            id=THRESHOLD_PARAM_ID, min=MIN_SAVED_CONFIDENCE, max=1.0, step=0.05, default=0.5
        ),
    ),
)

TRACKER = NodeType(
    type="tracker",
    label="追跡",
    max_instances=None,
    inputs=(InputPort(id=DETECTIONS_PORT_ID, data_type=_DETECTIONS_DATA_TYPE, max_connections=1),),
    outputs=(OutputPort(id=TRACKS_PORT_ID, data_type="tracks"),),
    # パラメータは持たない。ByteTrack の既定値で動かす（プラン 03）
    params=(),
)

# 画面のパレットに並ぶ順
NODE_TYPES: tuple[NodeType, ...] = (VIDEO_INPUT, PERSON_DETECTOR, TRACKER)

_NODE_TYPES_BY_NAME: dict[str, NodeType] = {node_type.type: node_type for node_type in NODE_TYPES}


def find_node_type(type_name: str) -> NodeType | None:
    """種別名から定義を返す。未知の種別なら None。"""
    return _NODE_TYPES_BY_NAME.get(type_name)
