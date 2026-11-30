"""解析中の追跡の受け入れテスト（`docs/requirements/tracking.md` シナリオ 4・FR-005）。

E2E では 10 フレームの解析が 1 秒未満で終わり「処理済みで未完了」の時点を作れないため、ここで守る
（プラン 03 の 5 章 B1）。差し替えるのは解析の外側の依存（動画の説明・フレームの列・検出器・
フレームの読み込み）だけ。runner・service・store（一時ディレクトリ）・追跡の service と
ByteTrack は本物。
スレッドとの同期は threading.Event で行い、時間では待たない。
"""

import functools
import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np

from video_node.features.analysis import service as analysis_service
from video_node.features.analysis.analysis_store import AnalysisStore, SavedAnalysis
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.runner import AnalysisRunner
from video_node.features.pipeline.execution import FrameData, execute_graph
from video_node.features.pipeline.request_models import Graph, NodeStatus
from video_node.features.tracking import service as tracking_service
from video_node.features.tracking.track_cache import TrackCache
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoFrame

VIDEO = "people.mp4"
FRAME_COUNT = 30
SIZE = 4_096
MTIME_NS = 1_700_000_000_000_000_000
WAIT_SECONDS = 10

PERSON_A = (100.0, 100.0, 200.0, 400.0)
PERSON_B = (600.0, 120.0, 700.0, 420.0)


def describe_video(name: str) -> VideoDescription:
    assert name == VIDEO
    return VideoDescription(name=VIDEO, frame_count=FRAME_COUNT, size=SIZE, mtime_ns=MTIME_NS)


def small_frame() -> VideoFrame:
    return VideoFrame(
        rgb=np.zeros((2, 2, 3), dtype=np.uint8),
        width=2,
        height=2,
        frame_count=FRAME_COUNT,
        fps=30.0,
    )


def read_frame(name: str, index: int) -> FrameData:
    assert name == VIDEO
    return FrameData(
        rgb=np.zeros((2, 2, 3), dtype=np.uint8),
        width=2,
        height=2,
        frame_count=FRAME_COUNT,
        fps=30.0,
    )


def detect(rgb: np.ndarray, min_threshold: float) -> list[Detection]:
    # 走っている解析（範囲 10〜19）は人物のいない無地のフレーム
    return []


def save_previous_result(store: AnalysisStore) -> None:
    """前提: 範囲 0〜29 の保存済みの結果。0〜9 は静止した 2 人、10〜29 は人物なし。"""
    people = [
        Detection(box=PERSON_A, confidence=0.9),
        Detection(box=PERSON_B, confidence=0.8),
    ]
    frames = [list(people) if i < 10 else [] for i in range(30)]
    store.save(
        SavedAnalysis(
            video_name=VIDEO, size=SIZE, mtime_ns=MTIME_NS, start=0, end=29, frames=frames
        )
    )


def tracking_graph() -> Graph:
    return Graph.model_validate(
        {
            "nodes": [
                {"id": "v", "type": "video_input", "params": {"video": VIDEO}},
                {"id": "d", "type": "person_detector", "params": {"threshold": 0.5}},
                {"id": "t", "type": "tracker", "params": {}},
            ],
            "edges": [
                {"source": "v", "sourcePort": "image", "target": "d", "targetPort": "image"},
                {
                    "source": "d",
                    "sourcePort": "detections",
                    "target": "t",
                    "targetPort": "detections",
                },
            ],
        }
    )


def test_解析中は処理済みで解析中_未処理で上流エラー_範囲外は保存済みから追跡し_終了後は上流エラー(
    tmp_path: Path,
) -> None:
    store = AnalysisStore(tmp_path / "analyses")
    save_previous_result(store)
    reached = threading.Event()
    release = threading.Event()

    def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
        for index in range(start, end + 1):
            if index == 16:
                # フレーム 10〜15 を処理し終えたところで止まる
                reached.set()
                assert release.wait(WAIT_SECONDS)
            yield index, small_frame()

    runner = AnalysisRunner(
        describe_video=describe_video, iter_frames=iter_frames, detect=detect, store=store
    )
    lookup = functools.partial(analysis_service.lookup, runner)
    track_frame = functools.partial(
        tracking_service.track_frame,
        TrackCache(),
        functools.partial(analysis_service.lookup_sequence, runner),
    )
    graph = tracking_graph()

    def run(frame_index: int):
        return execute_graph(graph, frame_index, read_frame, lookup, track_frame)

    try:
        analysis_service.start(runner, VIDEO, 10, 19)
        assert reached.wait(WAIT_SECONDS)

        # 処理済みのフレーム 15: 人物検出は検出数 0、追跡は「解析中」で結果を出さない
        results = run(15)
        assert results["d"].status == NodeStatus.OK
        assert results["d"].output == []
        assert results["t"].status == NodeStatus.ERROR
        assert results["t"].error_code == "analysis_in_progress"
        assert results["t"].output is None

        # 未処理のフレーム 17: 人物検出は未解析、追跡は上流でエラー
        results = run(17)
        assert results["d"].status == NodeStatus.ERROR
        assert results["d"].error_code == "not_analyzed"
        assert results["t"].status == NodeStatus.UPSTREAM_ERROR

        # 走っている範囲の外のフレーム 5: 保存済みの 0〜29 から追跡する
        results = run(5)
        assert results["t"].status == NodeStatus.OK
        tracks = results["t"].output.tracks
        assert [(track.track_id, track.box) for track in tracks] == [
            (1, PERSON_A),
            (2, PERSON_B),
        ]
    finally:
        release.set()
        assert runner.wait_idle(WAIT_SECONDS)

    # 解析が終わると保存済みは 10〜19 になり、フレーム 5 は解析範囲外 → 追跡は上流でエラー
    results = run(5)
    assert results["d"].status == NodeStatus.ERROR
    assert results["d"].error_code == "out_of_analyzed_range"
    assert results["t"].status == NodeStatus.UPSTREAM_ERROR
