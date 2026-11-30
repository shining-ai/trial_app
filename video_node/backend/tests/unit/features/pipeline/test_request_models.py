"""要求モデル（features/pipeline/request_models.py）の単体テスト。

要求の形の不正は ValidationError（FastAPI では 422）になり、
未知の種別は形としては受け付けてグラフ検証（400 unknown_node_type）に回すことを確かめる。
"""

from typing import Any

import pytest
from pydantic import ValidationError

from video_node.features.pipeline.request_models import RunRequest


def _request(
    *,
    frame_index: Any = 5,
    video: Any = "a.mp4",
    threshold: Any = 0.5,
) -> dict[str, Any]:
    return {
        "frameIndex": frame_index,
        "graph": {
            "nodes": [
                {"id": "v", "type": "video_input", "params": {"video": video}},
                {"id": "d", "type": "person_detector", "params": {"threshold": threshold}},
            ],
            "edges": [
                {"source": "v", "sourcePort": "image", "target": "d", "targetPort": "image"},
            ],
        },
    }


def test_正しい要求はcamelCaseのキーから読み取れる() -> None:
    request = RunRequest.model_validate(_request())

    assert request.frame_index == 5
    assert [node.id for node in request.graph.nodes] == ["v", "d"]
    assert request.graph.nodes[0].params == {"video": "a.mp4"}
    assert request.graph.nodes[1].params == {"threshold": 0.5}
    edge = request.graph.edges[0]
    assert (edge.source, edge.source_port, edge.target, edge.target_port) == (
        "v",
        "image",
        "d",
        "image",
    )


def test_frameIndexは0を受け付ける() -> None:
    assert RunRequest.model_validate(_request(frame_index=0)).frame_index == 0


@pytest.mark.parametrize("frame_index", [-1, 1.5, "5", True])
def test_frameIndexが負数_小数_文字列_真偽値なら形の不正になる(frame_index: Any) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(_request(frame_index=frame_index))


def test_frameIndexは上限2147483647まで受け付け_超えると形の不正になる() -> None:
    assert RunRequest.model_validate(_request(frame_index=2**31 - 1)).frame_index == 2**31 - 1
    with pytest.raises(ValidationError):
        RunRequest.model_validate(_request(frame_index=2**31))


def test_frameIndexのキーが無ければ形の不正になる() -> None:
    body = _request()
    del body["frameIndex"]

    with pytest.raises(ValidationError):
        RunRequest.model_validate(body)


@pytest.mark.parametrize("threshold", ["0.5", float("nan"), float("inf"), float("-inf"), True])
def test_thresholdが文字列_NaN_Infinity_真偽値なら形の不正になる(threshold: Any) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(_request(threshold=threshold))


def test_thresholdの整数はfloatとして受け付ける() -> None:
    request = RunRequest.model_validate(_request(threshold=1))

    assert request.graph.nodes[1].params == {"threshold": 1.0}


def test_範囲外のthresholdは形としては受け付けてグラフ検証に回す() -> None:
    request = RunRequest.model_validate(_request(threshold=1.05))

    assert request.graph.nodes[1].params == {"threshold": 1.05}


def test_videoはnullを受け付ける() -> None:
    request = RunRequest.model_validate(_request(video=None))

    assert request.graph.nodes[0].params == {"video": None}


@pytest.mark.parametrize("video", [1, True, ["a.mp4"]])
def test_videoが文字列でもnullでもなければ形の不正になる(video: Any) -> None:
    with pytest.raises(ValidationError):
        RunRequest.model_validate(_request(video=video))


def test_既知の種別でparamsのキーが欠けていれば形の不正になる() -> None:
    body = _request()
    body["graph"]["nodes"][0]["params"] = {}

    with pytest.raises(ValidationError):
        RunRequest.model_validate(body)


def test_既知の種別で定義に無いparamsのキーがあれば形の不正になる() -> None:
    body = _request()
    body["graph"]["nodes"][1]["params"] = {"threshold": 0.5, "iou": 0.3}

    with pytest.raises(ValidationError):
        RunRequest.model_validate(body)


def test_未知の種別のノードは形としては受け付けparamsもそのまま残す() -> None:
    body = _request()
    body["graph"]["nodes"].append({"id": "t", "type": "renderer", "params": {"anything": "x"}})

    request = RunRequest.model_validate(body)

    assert request.graph.nodes[2].type == "renderer"
    assert request.graph.nodes[2].params == {"anything": "x"}


@pytest.mark.parametrize("field", ["id", "type"])
def test_ノードのidやtypeが文字列でなければ形の不正になる(field: str) -> None:
    body = _request()
    body["graph"]["nodes"][0][field] = 1

    with pytest.raises(ValidationError):
        RunRequest.model_validate(body)


def test_接続のキーが欠けていれば形の不正になる() -> None:
    body = _request()
    del body["graph"]["edges"][0]["targetPort"]

    with pytest.raises(ValidationError):
        RunRequest.model_validate(body)
