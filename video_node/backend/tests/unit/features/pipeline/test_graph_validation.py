"""グラフの意味の検証（features/pipeline/graph_validation.py）の単体テスト。

期待値の code はプラン 01 の 3 章（400 の code 一覧）、上限・刻みの値は同じ章の定義の値。
"""

from typing import Any

import pytest

from video_node.features.pipeline.graph_validation import GraphError, validate_graph
from video_node.features.pipeline.request_models import Graph


def _video(node_id: str = "v") -> dict[str, Any]:
    return {"id": node_id, "type": "video_input", "params": {"video": "a.mp4"}}


def _detector(node_id: str = "d", threshold: float = 0.5) -> dict[str, Any]:
    return {"id": node_id, "type": "person_detector", "params": {"threshold": threshold}}


def _edge(
    source: str = "v",
    target: str = "d",
    source_port: str = "image",
    target_port: str = "image",
) -> dict[str, Any]:
    return {
        "source": source,
        "sourcePort": source_port,
        "target": target,
        "targetPort": target_port,
    }


def _graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> Graph:
    return Graph.model_validate({"nodes": nodes, "edges": edges})


def _codes(errors: list[GraphError]) -> list[str]:
    return [error.code for error in errors]


def test_正しい2ノードの接続ではエラーなし() -> None:
    assert validate_graph(_graph([_video(), _detector()], [_edge()])) == []


def test_追跡の入力には検出結果の出力だけをつなげ_画像の出力はtype_mismatch() -> None:
    tracker = {"id": "t", "type": "tracker", "params": {}}
    from_detector = _edge(
        source="d", target="t", source_port="detections", target_port="detections"
    )
    from_video = _edge(source="v", target="t", source_port="image", target_port="detections")

    accepted = validate_graph(_graph([_video(), _detector(), tracker], [_edge(), from_detector]))
    rejected = validate_graph(_graph([_video(), _detector(), tracker], [_edge(), from_video]))

    assert accepted == []
    assert rejected == [GraphError(code="type_mismatch", node_id="t")]


def test_空のグラフではエラーなし() -> None:
    assert validate_graph(_graph([], [])) == []


def test_動画入力が2つあればtoo_many_instances() -> None:
    errors = validate_graph(_graph([_video("v1"), _video("v2")], []))

    assert errors == [GraphError(code="too_many_instances", node_id="v2")]


def test_人物検出は複数置いてもエラーなし() -> None:
    nodes = [_video(), _detector("d1"), _detector("d2"), _detector("d3")]
    edges = [_edge(target="d1"), _edge(target="d2")]

    assert validate_graph(_graph(nodes, edges)) == []


def test_検出結果の出力を画像入力につなぐとtype_mismatch() -> None:
    edges = [_edge(source="d1", source_port="detections", target="d2")]

    errors = validate_graph(_graph([_detector("d1"), _detector("d2")], edges))

    assert errors == [GraphError(code="type_mismatch", node_id="d2")]


def test_同じ入力に2本つなぐとtoo_many_connections() -> None:
    edges = [_edge(target="d"), _edge(target="d")]

    errors = validate_graph(_graph([_video(), _detector()], edges))

    assert errors == [GraphError(code="too_many_connections", node_id="d")]


def test_未知の種別はunknown_node_type() -> None:
    nodes = [_video(), {"id": "t", "type": "renderer", "params": {}}]

    errors = validate_graph(_graph(nodes, []))

    assert errors == [GraphError(code="unknown_node_type", node_id="t")]


def test_接続が存在しないノードを指すとunknown_node() -> None:
    errors = validate_graph(_graph([_video()], [_edge(target="missing")]))

    assert errors == [GraphError(code="unknown_node", node_id="missing")]


def test_接続元が存在しないノードを指してもunknown_node() -> None:
    errors = validate_graph(_graph([_detector()], [_edge(source="missing")]))

    assert errors == [GraphError(code="unknown_node", node_id="missing")]


def test_定義に無い入力ポートへの接続はunknown_port() -> None:
    errors = validate_graph(_graph([_video(), _detector()], [_edge(target_port="video")]))

    assert errors == [GraphError(code="unknown_port", node_id="d")]


def test_入力ポートを接続元に使うとunknown_port() -> None:
    edges = [_edge(source="d1", source_port="image", target="d2")]

    errors = validate_graph(_graph([_detector("d1"), _detector("d2")], edges))

    assert errors == [GraphError(code="unknown_port", node_id="d1")]


def test_ノードIDの重複はduplicate_node_id() -> None:
    errors = validate_graph(_graph([_video(), _detector("d"), _detector("d")], []))

    assert errors == [GraphError(code="duplicate_node_id", node_id="d")]


def test_ノード100個ちょうどはgraph_too_largeにならない() -> None:
    nodes = [_video()] + [_detector(f"d{i}") for i in range(99)]

    assert validate_graph(_graph(nodes, [])) == []


def test_ノード101個はgraph_too_large() -> None:
    nodes = [_video()] + [_detector(f"d{i}") for i in range(100)]

    assert validate_graph(_graph(nodes, [])) == [GraphError(code="graph_too_large")]


def test_接続200本ちょうどはgraph_too_largeにならない() -> None:
    nodes = [_video(), _detector()]
    edges = [_edge() for _ in range(200)]

    codes = _codes(validate_graph(_graph(nodes, edges)))

    assert "graph_too_large" not in codes
    assert codes == ["too_many_connections"]


def test_接続201本はgraph_too_large() -> None:
    nodes = [_video(), _detector()]
    edges = [_edge() for _ in range(201)]

    assert validate_graph(_graph(nodes, edges)) == [GraphError(code="graph_too_large")]


@pytest.mark.parametrize("threshold", [1.05, 0.00])
def test_範囲外のしきい値はparam_out_of_range(threshold: float) -> None:
    errors = validate_graph(_graph([_detector(threshold=threshold)], []))

    assert errors == [GraphError(code="param_out_of_range", node_id="d")]


@pytest.mark.parametrize("threshold", [0.05, 1.00, 0.30, 0.70, 0.15000000000000002])
def test_範囲の両端と刻みに乗るしきい値はエラーなし(threshold: float) -> None:
    assert validate_graph(_graph([_detector(threshold=threshold)], [])) == []


@pytest.mark.parametrize("threshold", [0.30 + 1e-6, 0.33])
def test_刻みに乗らないしきい値はparam_step_mismatch(threshold: float) -> None:
    errors = validate_graph(_graph([_detector(threshold=threshold)], []))

    assert errors == [GraphError(code="param_step_mismatch", node_id="d")]


def test_複数の不正は全部まとめて返す() -> None:
    nodes = [_video("v1"), _video("v2"), _detector("d", threshold=0.33)]
    edges = [_edge(source="v1", target="nowhere")]

    errors = validate_graph(_graph(nodes, edges))

    assert sorted(errors, key=lambda error: error.code) == [
        GraphError(code="param_step_mismatch", node_id="d"),
        GraphError(code="too_many_instances", node_id="v2"),
        GraphError(code="unknown_node", node_id="nowhere"),
    ]
