"""グラフの実行（features/pipeline/execution.py）の単体テスト。

`read_frame` と `detect` は、呼ばれた回数と引数を記録する小さな偽の関数で差し替える。
期待値はプラン 01 の 3 章（状態・推論 1 回・最小しきい値）と 5 章の execution の項目。
"""

from typing import Any

import numpy as np
import pytest

from video_node.features.analysis.detections import Detection
from video_node.features.pipeline.detector import GpuUnavailableError
from video_node.features.pipeline.execution import FrameData, execute_graph
from video_node.features.pipeline.request_models import Graph, NodeStatus
from video_node.features.videos.video_reader import VideoUnreadableError


class FakeReadFrame:
    """呼び出しを記録し、決まったフレームを返すか例外を投げる。"""

    def __init__(self, frame: FrameData | None = None, error: Exception | None = None) -> None:
        self.frame = frame if frame is not None else _frame()
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def __call__(self, name: str, index: int) -> FrameData:
        self.calls.append((name, index))
        if self.error is not None:
            raise self.error
        return self.frame


class FakeDetect:
    """呼び出しを記録し、決まった検出を返すか例外を投げる。"""

    def __init__(
        self, detections: list[Detection] | None = None, error: Exception | None = None
    ) -> None:
        self.detections = detections if detections is not None else []
        self.error = error
        self.calls: list[tuple[np.ndarray, float]] = []

    def __call__(self, rgb: np.ndarray, threshold: float) -> list[Detection]:
        self.calls.append((rgb, threshold))
        if self.error is not None:
            raise self.error
        return list(self.detections)


def _frame() -> FrameData:
    return FrameData(
        rgb=np.zeros((720, 1280, 3), dtype=np.uint8),
        width=1280,
        height=720,
        frame_count=300,
        fps=30.0,
    )


def _candidates() -> list[Detection]:
    return [
        Detection(box=(10.0, 20.0, 110.0, 220.0), confidence=0.42),
        Detection(box=(200.0, 50.0, 300.0, 400.0), confidence=0.67),
        Detection(box=(500.0, 60.0, 650.0, 700.0), confidence=0.91),
    ]


def _video(node_id: str = "v", video: str | None = "a.mp4") -> dict[str, Any]:
    return {"id": node_id, "type": "video_input", "params": {"video": video}}


def _detector(node_id: str = "d", threshold: float = 0.5) -> dict[str, Any]:
    return {"id": node_id, "type": "person_detector", "params": {"threshold": threshold}}


def _edge(source: str = "v", target: str = "d") -> dict[str, Any]:
    return {"source": source, "sourcePort": "image", "target": target, "targetPort": "image"}


def _graph(nodes: list[dict[str, Any]], edges: list[dict[str, Any]]) -> Graph:
    return Graph.model_validate({"nodes": nodes, "edges": edges})


def _confidences(output: Any) -> list[float]:
    return [detection.confidence for detection in output]


def test_2ノードを接続すると両方okで動画は読んだフレーム_検出はしきい値で絞った結果() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())

    results = execute_graph(
        _graph([_video(), _detector(threshold=0.5)], [_edge()]), 5, read_frame, detect
    )

    assert results["v"].status == NodeStatus.OK
    assert results["v"].error_code is None
    assert results["v"].output is read_frame.frame
    assert results["d"].status == NodeStatus.OK
    assert _confidences(results["d"].output) == [0.67, 0.91]
    assert read_frame.calls == [("a.mp4", 5)]
    assert len(detect.calls) == 1
    assert detect.calls[0][0] is read_frame.frame.rgb
    assert detect.calls[0][1] == 0.5


def test_ノードの並び順が下流から書かれていてもトポロジカル順に実行する() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())

    results = execute_graph(_graph([_detector(), _video()], [_edge()]), 0, read_frame, detect)

    assert results["v"].status == NodeStatus.OK
    assert results["d"].status == NodeStatus.OK
    assert len(detect.calls) == 1


def test_動画が読めなければ動画はerror_検出はupstream_errorで推論は呼ばない() -> None:
    read_frame = FakeReadFrame(error=VideoUnreadableError("broken"))
    detect = FakeDetect(_candidates())

    results = execute_graph(_graph([_video(), _detector()], [_edge()]), 5, read_frame, detect)

    assert results["v"].status == NodeStatus.ERROR
    assert results["v"].error_code == "video_unreadable"
    assert results["v"].output is None
    assert results["d"].status == NodeStatus.UPSTREAM_ERROR
    assert results["d"].error_code is None
    assert results["d"].output is None
    assert detect.calls == []


def test_接続済みの検出Aと未接続の検出BではAがokでBはunconnected_推論は1回でAのしきい値() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())
    nodes = [_video(), _detector("a", threshold=0.70), _detector("b", threshold=0.10)]

    results = execute_graph(_graph(nodes, [_edge(target="a")]), 5, read_frame, detect)

    assert results["a"].status == NodeStatus.OK
    assert _confidences(results["a"].output) == [0.91]
    assert results["b"].status == NodeStatus.UNCONNECTED
    assert results["b"].output is None
    assert [threshold for _, threshold in detect.calls] == [0.70]


def test_未接続の検出しか無ければ推論は呼ばない() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())

    results = execute_graph(_graph([_video(), _detector()], []), 5, read_frame, detect)

    assert results["v"].status == NodeStatus.OK
    assert results["d"].status == NodeStatus.UNCONNECTED
    assert detect.calls == []


def test_動画入力が無く検出だけなら検出はunconnectedで何も呼ばない() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())

    results = execute_graph(_graph([_detector()], []), 5, read_frame, detect)

    assert results == {"d": results["d"]}
    assert results["d"].status == NodeStatus.UNCONNECTED
    assert read_frame.calls == []
    assert detect.calls == []


def test_しきい値0_50と0_70の検出を接続すると推論は1回で最小の0_50を渡し2件と1件になる() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())
    nodes = [_video(), _detector("high", threshold=0.70), _detector("low", threshold=0.50)]
    edges = [_edge(target="high"), _edge(target="low")]

    results = execute_graph(_graph(nodes, edges), 5, read_frame, detect)

    assert [threshold for _, threshold in detect.calls] == [0.50]
    assert _confidences(results["low"].output) == [0.67, 0.91]
    assert _confidences(results["high"].output) == [0.91]


def test_推論がGPU不可で失敗すると接続された検出はすべてerrorで動画はok() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(error=GpuUnavailableError("no cuda"))
    nodes = [_video(), _detector("d1"), _detector("d2", threshold=0.7), _detector("free")]
    edges = [_edge(target="d1"), _edge(target="d2")]

    results = execute_graph(_graph(nodes, edges), 5, read_frame, detect)

    assert results["v"].status == NodeStatus.OK
    for node_id in ("d1", "d2"):
        assert results[node_id].status == NodeStatus.ERROR
        assert results[node_id].error_code == "gpu_unavailable"
        assert results[node_id].output is None
    assert results["free"].status == NodeStatus.UNCONNECTED
    assert len(detect.calls) == 1


def test_人物が0人ならokで空の検出結果() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect([])

    results = execute_graph(_graph([_video(), _detector()], [_edge()]), 15, read_frame, detect)

    assert results["d"].status == NodeStatus.OK
    assert results["d"].output == []


def test_動画が未選択ならvideo_not_selectedで読み込みも推論も呼ばない() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(_candidates())

    results = execute_graph(
        _graph([_video(video=None), _detector()], [_edge()]), 5, read_frame, detect
    )

    assert results["v"].status == NodeStatus.ERROR
    assert results["v"].error_code == "video_not_selected"
    assert results["d"].status == NodeStatus.UPSTREAM_ERROR
    assert read_frame.calls == []
    assert detect.calls == []


def test_ドメイン例外以外の予期しない例外は捕まえずに上位へ投げる() -> None:
    read_frame = FakeReadFrame(error=RuntimeError("unexpected"))
    detect = FakeDetect(_candidates())

    with pytest.raises(RuntimeError, match="unexpected"):
        execute_graph(_graph([_video(), _detector()], [_edge()]), 5, read_frame, detect)


def test_推論のドメイン例外以外の予期しない例外も捕まえずに上位へ投げる() -> None:
    read_frame = FakeReadFrame()
    detect = FakeDetect(error=RuntimeError("cuda crashed"))

    with pytest.raises(RuntimeError, match="cuda crashed"):
        execute_graph(_graph([_video(), _detector()], [_edge()]), 5, read_frame, detect)


def test_読み込みと推論のログには呼び出し元のノードIDが載り_終わると外れる(
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    from video_node.lib.logging import log_event

    def read_frame(name: str, index: int) -> FrameData:
        log_event("test.read")
        return _frame()

    def detect(rgb: np.ndarray, threshold: float) -> list[Detection]:
        log_event("test.detect")
        return []

    graph = Graph.model_validate(
        {"nodes": [_video("v1"), _detector("d1")], "edges": [_edge("v1", "d1")]}
    )

    execute_graph(graph, 0, read_frame, detect)
    log_event("test.after")

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    node_ids = {line["name"]: line.get("nodeId") for line in lines}
    assert node_ids == {"test.read": "v1", "test.detect": "d1", "test.after": None}


def test_読み込みが失敗してもログのノードIDは外れる(capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from video_node.lib.logging import log_event

    def read_frame(name: str, index: int) -> FrameData:
        log_event("test.read")
        raise VideoUnreadableError("broken")

    graph = Graph.model_validate(
        {"nodes": [_video("v1"), _detector("d1")], "edges": [_edge("v1", "d1")]}
    )

    results = execute_graph(graph, 0, read_frame, FakeDetect())
    log_event("test.after")

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {line["name"]: line.get("nodeId") for line in lines} == {
        "test.read": "v1",
        "test.after": None,
    }
    assert results["v1"].status == NodeStatus.ERROR
