"""グラフの実行（features/pipeline/execution.py）の単体テスト。

`read_frame`・`lookup`（解析済みの検出の引き出し）・`track_frame`（追跡の結果の引き出し）は、
呼ばれた回数と引数を記録する小さな偽の関数で差し替える。期待値はプラン 01 の 3 章（状態）、
プラン 02 の 3 章 execution・5 章 B6、プラン 03 の 5 章 B5 の項目。
"""

from typing import Any

import numpy as np
import pytest

from video_node.features.analysis.detections import Detection
from video_node.features.pipeline.execution import FrameData, TrackedFrame, execute_graph
from video_node.features.pipeline.request_models import Graph, NodeStatus
from video_node.features.tracking.tracks import Track
from video_node.features.videos.video_files import VideoNotFoundError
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


class FakeLookup:
    """呼び出しを記録し、決まった検出か code を返すか、例外を投げる。"""

    def __init__(
        self, found: list[Detection] | str | None = None, error: Exception | None = None
    ) -> None:
        self.found = found if found is not None else []
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def __call__(self, video: str, frame_index: int) -> list[Detection] | str:
        self.calls.append((video, frame_index))
        if self.error is not None:
            raise self.error
        return self.found if isinstance(self.found, str) else list(self.found)


class FakeTrackFrame:
    """呼び出しを記録し、決まった追跡の結果か code を返す。"""

    def __init__(self, found: list[Track] | str | None = None) -> None:
        self.found = found if found is not None else []
        self.calls: list[tuple[str, int, float]] = []

    def __call__(self, video: str, frame_index: int, threshold: float) -> list[Track] | str:
        self.calls.append((video, frame_index, threshold))
        return self.found


def _not_tracked(video: str, frame_index: int, threshold: float) -> list[Track] | str:
    raise AssertionError("track_frame must not be called in a graph without a tracker")


def _execute(
    graph: Graph,
    frame_index: int,
    read_frame: Any,
    lookup: Any,
    track_frame: Any = _not_tracked,
) -> dict[str, Any]:
    """追跡ノードの無いテストでは、追跡の引き出しが呼ばれないことも確かめる。"""
    return execute_graph(graph, frame_index, read_frame, lookup, track_frame)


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


def test_2ノードを接続すると両方okで動画は読んだフレーム_検出は引いた結果をしきい値で絞る() -> None:
    read_frame = FakeReadFrame()
    lookup = FakeLookup(_candidates())

    results = _execute(
        _graph([_video(), _detector(threshold=0.5)], [_edge()]), 5, read_frame, lookup
    )

    assert results["v"].status == NodeStatus.OK
    assert results["v"].output is read_frame.frame
    assert read_frame.calls == [("a.mp4", 5)]
    assert results["d"].status == NodeStatus.OK
    assert _confidences(results["d"].output) == [0.67, 0.91]
    assert lookup.calls == [("a.mp4", 5)]


def test_ノードの並び順が下流から書かれていてもトポロジカル順に実行する() -> None:
    lookup = FakeLookup(_candidates())

    results = _execute(_graph([_detector(), _video()], [_edge()]), 0, FakeReadFrame(), lookup)

    assert results["v"].status == NodeStatus.OK
    assert results["d"].status == NodeStatus.OK
    assert lookup.calls == [("a.mp4", 0)]


def test_動画が読めなければ動画はerror_検出はupstream_errorで検出を引かない() -> None:
    read_frame = FakeReadFrame(error=VideoUnreadableError("broken"))
    lookup = FakeLookup(_candidates())

    results = _execute(_graph([_video(), _detector()], [_edge()]), 5, read_frame, lookup)

    assert results["v"].status == NodeStatus.ERROR
    assert results["v"].error_code == "video_unreadable"
    assert results["v"].output is None
    assert results["d"].status == NodeStatus.UPSTREAM_ERROR
    assert results["d"].error_code is None
    assert results["d"].output is None
    assert lookup.calls == []


def test_接続済みの検出Aと未接続の検出BではAがokでBはunconnected() -> None:
    lookup = FakeLookup(_candidates())
    nodes = [_video(), _detector("a", threshold=0.70), _detector("b", threshold=0.10)]

    results = _execute(_graph(nodes, [_edge(target="a")]), 5, FakeReadFrame(), lookup)

    assert results["a"].status == NodeStatus.OK
    assert _confidences(results["a"].output) == [0.91]
    assert results["b"].status == NodeStatus.UNCONNECTED
    assert results["b"].output is None
    assert lookup.calls == [("a.mp4", 5)]


def test_未接続の検出しか無ければ検出を引かない() -> None:
    lookup = FakeLookup(_candidates())

    results = _execute(_graph([_video(), _detector()], []), 5, FakeReadFrame(), lookup)

    assert results["v"].status == NodeStatus.OK
    assert results["d"].status == NodeStatus.UNCONNECTED
    assert lookup.calls == []


def test_動画入力が無く検出だけなら検出はunconnectedで何も呼ばない() -> None:
    read_frame = FakeReadFrame()
    lookup = FakeLookup(_candidates())

    results = _execute(_graph([_detector()], []), 5, read_frame, lookup)

    assert results == {"d": results["d"]}
    assert results["d"].status == NodeStatus.UNCONNECTED
    assert read_frame.calls == []
    assert lookup.calls == []


def test_人物検出は引いた検出をしきい値で絞り_無い理由のcodeや例外はノードのerrorにする() -> None:
    nodes = [_video(), _detector("high", threshold=0.70), _detector("low", threshold=0.50)]
    edges = [_edge(target="high"), _edge(target="low")]

    results = _execute(_graph(nodes, edges), 5, FakeReadFrame(), FakeLookup(_candidates()))

    assert _confidences(results["low"].output) == [0.67, 0.91]
    assert _confidences(results["high"].output) == [0.91]

    not_analyzed = _execute(_graph(nodes, edges), 5, FakeReadFrame(), FakeLookup("not_analyzed"))

    assert not_analyzed["v"].status == NodeStatus.OK
    for node_id in ("high", "low"):
        assert not_analyzed[node_id].status == NodeStatus.ERROR
        assert not_analyzed[node_id].error_code == "not_analyzed"

    missing = _execute(
        _graph(nodes, edges),
        5,
        FakeReadFrame(),
        FakeLookup(error=VideoNotFoundError("gone")),
    )

    assert missing["high"].status == NodeStatus.ERROR
    assert missing["high"].error_code == "video_not_found"


def test_人物が0人ならokで空の検出結果() -> None:
    results = _execute(
        _graph([_video(), _detector()], [_edge()]), 15, FakeReadFrame(), FakeLookup([])
    )

    assert results["d"].status == NodeStatus.OK
    assert results["d"].output == []


def test_動画が未選択ならvideo_not_selectedで読み込みも検出の引き出しも呼ばない() -> None:
    read_frame = FakeReadFrame()
    lookup = FakeLookup(_candidates())

    results = _execute(_graph([_video(video=None), _detector()], [_edge()]), 5, read_frame, lookup)

    assert results["v"].status == NodeStatus.ERROR
    assert results["v"].error_code == "video_not_selected"
    assert results["d"].status == NodeStatus.UPSTREAM_ERROR
    assert read_frame.calls == []
    assert lookup.calls == []


def test_ドメイン例外以外の予期しない例外は捕まえずに上位へ投げる() -> None:
    with pytest.raises(RuntimeError, match="unexpected"):
        _execute(
            _graph([_video(), _detector()], [_edge()]),
            5,
            FakeReadFrame(error=RuntimeError("unexpected")),
            FakeLookup(_candidates()),
        )
    with pytest.raises(RuntimeError, match="lookup crashed"):
        _execute(
            _graph([_video(), _detector()], [_edge()]),
            5,
            FakeReadFrame(),
            FakeLookup(error=RuntimeError("lookup crashed")),
        )


def test_読み込みと検出の引き出しのログには呼び出し元のノードIDが載り_終わると外れる(
    capsys: pytest.CaptureFixture[str],
) -> None:
    import json

    from video_node.lib.logging import log_event

    def read_frame(name: str, index: int) -> FrameData:
        log_event("test.read")
        return _frame()

    def lookup(video: str, frame_index: int) -> list[Detection]:
        log_event("test.lookup")
        return []

    graph = Graph.model_validate(
        {"nodes": [_video("v1"), _detector("d1")], "edges": [_edge("v1", "d1")]}
    )

    _execute(graph, 0, read_frame, lookup)
    log_event("test.after")

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    node_ids = {line["name"]: line.get("nodeId") for line in lines}
    assert node_ids == {"test.read": "v1", "test.lookup": "d1", "test.after": None}


def test_読み込みが失敗してもログのノードIDは外れる(capsys: pytest.CaptureFixture[str]) -> None:
    import json

    from video_node.lib.logging import log_event

    def read_frame(name: str, index: int) -> FrameData:
        log_event("test.read")
        raise VideoUnreadableError("broken")

    graph = Graph.model_validate(
        {"nodes": [_video("v1"), _detector("d1")], "edges": [_edge("v1", "d1")]}
    )

    results = _execute(graph, 0, read_frame, FakeLookup())
    log_event("test.after")

    lines = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {line["name"]: line.get("nodeId") for line in lines} == {
        "test.read": "v1",
        "test.after": None,
    }
    assert results["v1"].status == NodeStatus.ERROR


def _tracker(node_id: str = "t") -> dict[str, Any]:
    return {"id": node_id, "type": "tracker", "params": {}}


def _detections_edge(source: str = "d", target: str = "t") -> dict[str, Any]:
    return {
        "source": source,
        "sourcePort": "detections",
        "target": target,
        "targetPort": "detections",
    }


def test_追跡ノードは未接続ならunconnected_つながれば人物検出のしきい値で追跡を引く() -> None:
    tracks = [Track(box=(200.0, 50.0, 300.0, 400.0), track_id=3, confidence=0.91)]
    track_frame = FakeTrackFrame(tracks)
    nodes = [_video(), _detector(threshold=0.7), _tracker("t"), _tracker("u")]
    graph = _graph(nodes, [_edge(), _detections_edge()])

    results = _execute(graph, 5, FakeReadFrame(), FakeLookup(_candidates()), track_frame)

    assert results["t"].status == NodeStatus.OK
    assert results["t"].output == TrackedFrame(tracks=tracks)
    assert track_frame.calls == [("a.mp4", 5, 0.7)]
    assert results["u"].status == NodeStatus.UNCONNECTED
    assert results["u"].output is None
