"""グラフの意味の検証（純粋関数）。400 応答の errors を作る。

判定に使うのは node_types の定義の値（ポートのデータ種別・接続数と配置数の上限・
パラメータの範囲と刻み）だけで、種別名をここに直書きしない。
値の型・キーの過不足は request_models（422）で検査済みである前提。
"""

from collections import Counter
from dataclasses import dataclass

from video_node.features.pipeline.node_types import NodeType, NumberParam, find_node_type
from video_node.features.pipeline.request_models import Graph, GraphNode

# 1 回の要求で受け付けるグラフの大きさの上限
MAX_NODES = 100
MAX_EDGES = 200

# 刻みに乗っているかの判定の許容誤差（0.70 / 0.05 = 13.999999999999998 を刻みに乗っているとみなす）
STEP_TOLERANCE = 1e-9


@dataclass(frozen=True)
class GraphError:
    """グラフの不正 1 件。node_id は特定のノードに結びつかない不正（graph_too_large）では None。"""

    code: str
    node_id: str | None = None


def validate_graph(graph: Graph) -> list[GraphError]:
    """グラフの不正をすべて返す。不正が無ければ空のリスト。

    大きすぎるグラフは、それ以上の検査をせず graph_too_large だけを返す。
    """
    if len(graph.nodes) > MAX_NODES or len(graph.edges) > MAX_EDGES:
        return [GraphError(code="graph_too_large")]

    errors: list[GraphError] = []
    errors.extend(_duplicate_node_ids(graph))

    # ID が重複していても、種別の判定には最初に現れたノードを使う（重複自体は上で報告済み）
    known_types: dict[str, NodeType | None] = {}
    for node in graph.nodes:
        known_types.setdefault(node.id, find_node_type(node.type))

    errors.extend(_unknown_types_and_instances(graph))
    for node in graph.nodes:
        node_type = find_node_type(node.type)
        if node_type is not None:
            errors.extend(_param_errors(node, node_type))
    errors.extend(_edge_errors(graph, known_types))
    return errors


def _duplicate_node_ids(graph: Graph) -> list[GraphError]:
    counts = Counter(node.id for node in graph.nodes)
    return [
        GraphError(code="duplicate_node_id", node_id=node_id)
        for node_id, count in counts.items()
        if count > 1
    ]


def _unknown_types_and_instances(graph: Graph) -> list[GraphError]:
    errors: list[GraphError] = []
    placed: Counter[str] = Counter()
    for node in graph.nodes:
        node_type = find_node_type(node.type)
        if node_type is None:
            errors.append(GraphError(code="unknown_node_type", node_id=node.id))
            continue
        placed[node.type] += 1
        if node_type.max_instances is not None and placed[node.type] > node_type.max_instances:
            errors.append(GraphError(code="too_many_instances", node_id=node.id))
    return errors


def _param_errors(node: GraphNode, node_type: NodeType) -> list[GraphError]:
    errors: list[GraphError] = []
    for param in node_type.params:
        if not isinstance(param, NumberParam):
            continue
        value = node.params[param.id]
        if value < param.min or value > param.max:
            errors.append(GraphError(code="param_out_of_range", node_id=node.id))
        elif not _is_on_step(value, param.step):
            errors.append(GraphError(code="param_step_mismatch", node_id=node.id))
    return errors


def _is_on_step(value: float, step: float) -> bool:
    ratio = value / step
    return abs(ratio - round(ratio)) < STEP_TOLERANCE


def _edge_errors(graph: Graph, known_types: dict[str, NodeType | None]) -> list[GraphError]:
    errors: list[GraphError] = []
    connections: Counter[tuple[str, str]] = Counter()
    for edge in graph.edges:
        missing = [node_id for node_id in (edge.source, edge.target) if node_id not in known_types]
        if missing:
            errors.extend(GraphError(code="unknown_node", node_id=node_id) for node_id in missing)
            continue
        source_type = known_types[edge.source]
        target_type = known_types[edge.target]
        if source_type is None or target_type is None:
            # 未知の種別のノードはポートを判定できない（unknown_node_type は報告済み）
            continue

        output = next((port for port in source_type.outputs if port.id == edge.source_port), None)
        target_input = next(
            (port for port in target_type.inputs if port.id == edge.target_port), None
        )
        if output is None:
            errors.append(GraphError(code="unknown_port", node_id=edge.source))
        if target_input is None:
            errors.append(GraphError(code="unknown_port", node_id=edge.target))
        if output is None or target_input is None:
            continue

        if output.data_type != target_input.data_type:
            errors.append(GraphError(code="type_mismatch", node_id=edge.target))
            continue

        key = (edge.target, edge.target_port)
        connections[key] += 1
        limit = target_input.max_connections
        # 上限を超えた最初の 1 本だけ報告し、同じ入力について重ねて報告しない
        if limit is not None and connections[key] == limit + 1:
            errors.append(GraphError(code="too_many_connections", node_id=edge.target))
    return errors
