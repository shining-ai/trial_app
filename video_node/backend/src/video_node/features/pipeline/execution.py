"""検証済みのグラフを 1 フレーム分実行し、ノードごとの状態と出力を決める。

フレームの読み込みと、保存済みの検出の引き出し（I/O）は引数の関数で受け取り、このモジュールは順序と
状態の判定だけを持つ。状態の判定（上流でエラー・未接続）はここ 1 箇所に置く（ADR-0001・ADR-0003）。
推論はしない。人物検出ノードは解析済みの検出を引き、ノードのしきい値で絞るだけ（ADR-0003）。
追跡ノードは、つないだ人物検出のしきい値を渡して追跡の結果を引くだけ（ADR-0004）。
副作用は 1 つだけ: I/O の呼び出し中、ログの相関 ID（nodeId）を contextvars に設定する。

前提: グラフは graph_validation を通っている（種別・ポート・接続数・パラメータが定義どおり）。
DomainError 以外の予期しない例外は捕まえない。上位の service が記録して 500 にする。
"""

from collections import deque
from collections.abc import Callable
from dataclasses import dataclass

import numpy as np

from video_node.features.analysis.detections import Detection, filter_by_threshold
from video_node.features.analysis.frame_lookup import LookupDetections
from video_node.features.pipeline.node_types import (
    PERSON_DETECTOR,
    THRESHOLD_PARAM_ID,
    TRACKER,
    VIDEO_INPUT,
    VIDEO_PARAM_ID,
)
from video_node.features.pipeline.request_models import Graph, GraphEdge, GraphNode, NodeStatus
from video_node.features.tracking.tracks import Track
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
class TrackedFrame:
    """追跡ノードの出力。tracks は追跡 ID の昇順。"""

    tracks: list[Track]


@dataclass(frozen=True)
class NodeResult:
    """ノード 1 つの実行結果。

    output は動画入力なら FrameData、人物検出なら list[Detection]、追跡なら TrackedFrame。
    """

    status: NodeStatus
    error_code: str | None = None
    output: FrameData | list[Detection] | TrackedFrame | None = None


ReadFrame = Callable[[str, int], FrameData]
# 動画名・フレーム番号・上流の人物検出のしきい値から、追跡の結果か結果が無い理由の code を返す関数
TrackFrame = Callable[[str, int, float], list[Track] | str]


def execute_graph(
    graph: Graph,
    frame_index: int,
    read_frame: ReadFrame,
    lookup: LookupDetections,
    track_frame: TrackFrame,
) -> dict[str, NodeResult]:
    """グラフをトポロジカル順に実行し、ノード ID → 結果を返す。"""
    nodes_by_id = {node.id: node for node in graph.nodes}
    sources = _input_sources(graph.edges)

    results: dict[str, NodeResult] = {}
    for node in _topological_order(graph):
        if node.type == VIDEO_INPUT.type:
            results[node.id] = _run_video_input(node, frame_index, read_frame)
            continue

        # 人物検出・追跡は、ただ 1 つの入力がつながり、上流が成功しているときだけ実行する
        source_id = sources.get(node.id)
        if source_id is None:
            results[node.id] = NodeResult(status=NodeStatus.UNCONNECTED)
            continue
        if results[source_id].status != NodeStatus.OK:
            results[node.id] = NodeResult(status=NodeStatus.UPSTREAM_ERROR)
            continue

        if node.type == PERSON_DETECTOR.type:
            video = nodes_by_id[source_id].params[VIDEO_PARAM_ID]
            results[node.id] = _run_person_detector(node, video, frame_index, lookup)
        elif node.type == TRACKER.type:
            detector = nodes_by_id[source_id]
            video = nodes_by_id[sources[detector.id]].params[VIDEO_PARAM_ID]
            threshold = detector.params[THRESHOLD_PARAM_ID]
            results[node.id] = _run_tracker(node, video, frame_index, threshold, track_frame)
        else:
            # graph_validation が未知の種別を拒むので、ここに来たら定義と実行の食い違い
            raise ValueError(f"no executor for node type: {node.type}")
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


def _run_person_detector(
    node: GraphNode, video: str, frame_index: int, lookup: LookupDetections
) -> NodeResult:
    """解析済みの検出を引き、ノードのしきい値で絞る。結果が無ければ理由の code で error にする。"""
    token = set_log_context(node_id=node.id)
    try:
        found = lookup(video, frame_index)
    except DomainError as e:
        return NodeResult(status=NodeStatus.ERROR, error_code=e.code)
    finally:
        reset_log_context(token)
    if isinstance(found, str):
        # 未解析・解析範囲外（ADR-0003。状態は増やさず error の code で表す）
        return NodeResult(status=NodeStatus.ERROR, error_code=found)
    return NodeResult(
        status=NodeStatus.OK, output=filter_by_threshold(found, node.params[THRESHOLD_PARAM_ID])
    )


def _run_tracker(
    node: GraphNode, video: str, frame_index: int, threshold: float, track_frame: TrackFrame
) -> NodeResult:
    """上流の人物検出のしきい値で追跡の結果を引く。結果が無ければ理由の code で error にする。"""
    token = set_log_context(node_id=node.id)
    try:
        found = track_frame(video, frame_index, threshold)
    except DomainError as e:
        return NodeResult(status=NodeStatus.ERROR, error_code=e.code)
    finally:
        reset_log_context(token)
    if isinstance(found, str):
        # 解析中など（ADR-0004。状態は増やさず error の code で表す）
        return NodeResult(status=NodeStatus.ERROR, error_code=found)
    return NodeResult(status=NodeStatus.OK, output=TrackedFrame(tracks=found))


def _input_sources(edges: list[GraphEdge]) -> dict[str, str]:
    """入力ポートのある各ノード ID → その入力につながった接続元のノード ID。

    今の種別はどれも入力ポートが 1 つで、接続数の上限は 1（node_types の定義。
    graph_validation で検査済み）なので 1 対 1。
    """
    return {edge.target: edge.source for edge in edges}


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
        # 現在の定義（画像 → 検出結果 → 追跡結果のみ）では循環は作れない。
        # 作れたなら検証の抜けなので止める
        raise ValueError("graph has a cycle")
    return order
