"""検証済みのグラフを 1 フレーム分実行し、ノードごとの状態と出力を決める。

フレームの読み込みと推論（I/O）は引数の関数で受け取り、このモジュールは順序と状態の判定だけを持つ。
状態の判定（上流でエラー・未接続）はここ 1 箇所に置く（ADR-0001）。
副作用は 1 つだけ: I/O の呼び出し中、ログの相関 ID（nodeId）を contextvars に設定する。

前提: グラフは graph_validation を通っている（種別・ポート・接続数・パラメータが定義どおり）。
DomainError 以外の予期しない例外は捕まえない。上位の service が記録して 500 にする。
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from video_node.features.analysis.detections import Detection, filter_by_threshold
from video_node.features.pipeline.node_types import (
    IMAGE_PORT_ID,
    PERSON_DETECTOR,
    THRESHOLD_PARAM_ID,
    VIDEO_INPUT,
    VIDEO_PARAM_ID,
)
from video_node.features.pipeline.request_models import Graph, GraphEdge, GraphNode, NodeStatus
from video_node.lib.errors import DomainError
from video_node.lib.logging import reset_log_context, set_log_context

# 動画入力の video が null（未選択）のときの error.code
VIDEO_NOT_SELECTED = "video_not_selected"


@dataclass(frozen=True, eq=False)
class FrameData:
    """動画入力ノードの出力。rgb は (height, width, 3) の uint8 配列。"""

    rgb: np.ndarray
    width: int
    height: int
    frame_count: int
    fps: float


@dataclass(frozen=True)
class NodeResult:
    """ノード 1 つの実行結果。output は動画入力なら FrameData、人物検出なら list[Detection]。"""

    status: NodeStatus
    error_code: str | None = None
    output: FrameData | list[Detection] | None = None


ReadFrame = Callable[[str, int], FrameData]
# 第 2 引数は推論に渡すしきい値の最小値。NMS 向けに conf を少し下げるのは detector 側の責務
Detect = Callable[[np.ndarray, float], list[Detection]]


@dataclass
class _Inference:
    """1 run で 1 回だけ行う推論の結果。detections か error_code のどちらかが入る。"""

    detections: list[Detection] | None = None
    error_code: str | None = None


def execute_graph(
    graph: Graph, frame_index: int, read_frame: ReadFrame, detect: Detect
) -> dict[str, NodeResult]:
    """グラフをトポロジカル順に実行し、ノード ID → 結果を返す。"""
    nodes_by_id = {node.id: node for node in graph.nodes}
    image_sources = _image_sources(graph.edges)
    min_threshold = _min_threshold_of_detectors_on_video(nodes_by_id, image_sources)

    results: dict[str, NodeResult] = {}
    inference: _Inference | None = None
    for node in _topological_order(graph):
        if node.type == VIDEO_INPUT.type:
            results[node.id] = _run_video_input(node, frame_index, read_frame)
            continue

        # 人物検出
        source_id = image_sources.get(node.id)
        if source_id is None:
            results[node.id] = NodeResult(status=NodeStatus.UNCONNECTED)
            continue
        source = results[source_id]
        if source.status != NodeStatus.OK or not isinstance(source.output, FrameData):
            results[node.id] = NodeResult(status=NodeStatus.UPSTREAM_ERROR)
            continue
        if inference is None:
            # min_threshold は「動画入力につながった検出」から求めており、ここに来た時点で必ずある
            assert min_threshold is not None
            # 推論は 1 run で 1 回。ログの nodeId は推論のきっかけになった最初の検出ノードにする
            inference = _infer(detect, source.output, min_threshold, node.id)
        if inference.error_code is not None:
            results[node.id] = NodeResult(status=NodeStatus.ERROR, error_code=inference.error_code)
            continue
        assert inference.detections is not None
        results[node.id] = NodeResult(
            status=NodeStatus.OK,
            output=filter_by_threshold(inference.detections, node.params[THRESHOLD_PARAM_ID]),
        )
    return results


def _run_video_input(node: GraphNode, frame_index: int, read_frame: ReadFrame) -> NodeResult:
    video = node.params[VIDEO_PARAM_ID]
    if video is None:
        return NodeResult(status=NodeStatus.ERROR, error_code=VIDEO_NOT_SELECTED)
    token = set_log_context(node_id=node.id)
    try:
        frame = read_frame(video, frame_index)
    except DomainError as e:
        # 記録は I/O 層で済んでいる。ここではノードの error 状態に変えるだけ（logging.md ルール 3）
        return NodeResult(status=NodeStatus.ERROR, error_code=e.code)
    finally:
        reset_log_context(token)
    return NodeResult(status=NodeStatus.OK, output=frame)


def _infer(detect: Detect, frame: FrameData, min_threshold: float, node_id: str) -> _Inference:
    # I/O 層のエラーログに nodeId を載せる（logging.md。値は contextvars で届く）
    token = set_log_context(node_id=node_id)
    try:
        return _Inference(detections=detect(frame.rgb, min_threshold))
    except DomainError as e:
        return _Inference(error_code=e.code)
    finally:
        reset_log_context(token)


def _image_sources(edges: list[GraphEdge]) -> dict[str, str]:
    """画像入力ポートのある各ノード ID → その入力につながった接続元のノード ID。

    画像入力の接続数の上限は 1（node_types の定義。graph_validation で検査済み）なので 1 対 1。
    """
    return {edge.target: edge.source for edge in edges if edge.target_port == IMAGE_PORT_ID}


def _min_threshold_of_detectors_on_video(
    nodes_by_id: dict[str, GraphNode], image_sources: dict[str, str]
) -> float | None:
    """動画入力に直接つながった人物検出のしきい値の最小値。該当が無ければ None。

    推論を 1 run で 1 回にするため、全検出ノードの結果を最小しきい値の 1 回の推論から絞り込む。
    これは「画像の入力元は動画入力 1 つだけ」（FR-002。動画入力は最大 1 つ）を前提にしている。
    画像を出す種別が増えたり動画入力を複数置けるようになったら、入力元の画像ごとに推論する形へ直す。
    未接続の検出ノードは推論に影響させない（最小値に含めない）。
    """
    thresholds = [
        node.params[THRESHOLD_PARAM_ID]
        for node in nodes_by_id.values()
        if node.type == PERSON_DETECTOR.type
        and node.id in image_sources
        and image_sources[node.id] in nodes_by_id
        and nodes_by_id[image_sources[node.id]].type == VIDEO_INPUT.type
    ]
    return min(thresholds) if thresholds else None


def _topological_order(graph: Graph) -> list[GraphNode]:
    """接続元が先になる順にノードを並べる（Kahn 法。同順位は要求の並び順を保つ）。"""
    nodes_by_id = {node.id: node for node in graph.nodes}
    indegree = {node.id: 0 for node in graph.nodes}
    downstream: dict[str, list[str]] = {node.id: [] for node in graph.nodes}
    for edge in graph.edges:
        downstream[edge.source].append(edge.target)
        indegree[edge.target] += 1

    ready = deque(node.id for node in graph.nodes if indegree[node.id] == 0)
    order: list[GraphNode] = []
    while ready:
        node_id = ready.popleft()
        order.append(nodes_by_id[node_id])
        for target in downstream[node_id]:
            indegree[target] -= 1
            if indegree[target] == 0:
                ready.append(target)
    if len(order) != len(graph.nodes):
        # 現在の定義（画像 → 検出結果のみ）では循環は作れない。作れたなら検証の抜けなので止める
        raise ValueError("graph has a cycle")
    return order
