"""解析の runner と service の受け入れテスト（シナリオ 2-1・2-2）。

差し替えるのは runner の外側の依存（動画の説明・フレームの列・検出器）だけ。store は一時ディレクトリの本物を使う。
スレッドとの同期は threading.Event で行い、時間では待たない。
期待値の出典は `docs/requirements/batch-analysis.md` シナリオ 2-1・2-2 とプラン 02 の 5 章 B1・B2。
"""

import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from video_node.features.analysis import service
from video_node.features.analysis.analysis_store import AnalysisStore, SavedAnalysis
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.runner import AnalysisRunner
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoFrame, VideoUnreadableError

VIDEO = "long.mp4"
FRAME_COUNT = 300
SIZE = 123_456
MTIME_NS = 1_700_000_000_000_000_000
WAIT_SECONDS = 10


def describe_video(name: str) -> VideoDescription:
    assert name == VIDEO
    return VideoDescription(name=VIDEO, frame_count=FRAME_COUNT, size=SIZE, mtime_ns=MTIME_NS)


def frame_with_index(index: int) -> VideoFrame:
    """フレーム番号を画素に埋め込んだ小さなフレーム（検出器の差し替えが番号を読み出す）。"""
    rgb = np.zeros((2, 2, 3), dtype=np.uint8)
    rgb[0, 0, 0] = index // 256
    rgb[0, 0, 1] = index % 256
    return VideoFrame(rgb=rgb, width=2, height=2, frame_count=FRAME_COUNT, fps=30.0)


def index_of(rgb: np.ndarray) -> int:
    return int(rgb[0, 0, 0]) * 256 + int(rgb[0, 0, 1])


def detection_for(index: int) -> list[Detection]:
    """走っている解析で、フレーム番号ごとに見分けられる検出。"""
    return [Detection(box=(float(index), 0.0, float(index) + 1.0, 1.0), confidence=0.9)]


def detect(rgb: np.ndarray, min_threshold: float) -> list[Detection]:
    return detection_for(index_of(rgb))


def save_previous_result(store: AnalysisStore) -> list[list[Detection]]:
    """前提: 範囲 0〜29 の保存済みの結果（走っている解析とは違う枠）。"""
    frames = [
        [Detection(box=(1000.0 + i, 0.0, 1001.0 + i, 1.0), confidence=0.8)] for i in range(30)
    ]
    store.save(
        SavedAnalysis(
            video_name=VIDEO, size=SIZE, mtime_ns=MTIME_NS, start=0, end=29, frames=frames
        )
    )
    return frames


@pytest.fixture
def store(tmp_path: Path) -> AnalysisStore:
    return AnalysisStore(tmp_path / "analyses")


def test_解析中は処理済みのフレームの結果と未処理の未解析が引け_中断すると前の結果に戻り保存されない(
    store: AnalysisStore,
) -> None:
    previous = save_previous_result(store)
    reached = threading.Event()
    release = threading.Event()

    def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
        for index in range(start, end + 1):
            if index == 101:
                # フレーム 0〜100 を処理し終えたところで止まる
                reached.set()
                assert release.wait(WAIT_SECONDS)
            yield index, frame_with_index(index)

    runner = AnalysisRunner(
        describe_video=describe_video, iter_frames=iter_frames, detect=detect, store=store
    )
    try:
        service.start(runner, VIDEO, 0, 299)
        assert reached.wait(WAIT_SECONDS)

        status = service.get_status(runner, VIDEO)
        assert status.running is not None
        assert (status.running.video, status.running.start, status.running.end) == (VIDEO, 0, 299)
        assert status.running.processed == 101
        assert status.running.total == 300
        assert service.lookup(runner, VIDEO, 50) == detection_for(50)
        assert service.lookup(runner, VIDEO, 200) == "not_analyzed"

        # 中断: 止める合図を出してから、止まっていたフレームの列を進め、止まるまで待つ
        runner.request_stop(VIDEO)
        release.set()
        status = service.cancel(runner, VIDEO)
    finally:
        release.set()
        runner.wait_idle(WAIT_SECONDS)

    assert status.running is None
    assert status.saved is not None
    assert (status.saved.start, status.saved.end) == (0, 29)
    assert status.failure is None
    assert service.lookup(runner, VIDEO, 200) == "out_of_analyzed_range"
    assert service.lookup(runner, VIDEO, 5) == previous[5]
    # 中断した解析の結果は保存されず、前の結果のまま
    saved = AnalysisStore(store.directory).load(VIDEO)
    assert saved is not None
    assert (saved.start, saved.end) == (0, 29)
    assert saved.frames == previous


def test_途中のフレームが読めなければその場で止まり_フレーム番号と理由を残して保存しない(
    store: AnalysisStore,
) -> None:
    previous = save_previous_result(store)

    def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
        for index in range(start, end + 1):
            if index == 120:
                raise VideoUnreadableError("frame 120 cannot be decoded")
            yield index, frame_with_index(index)

    runner = AnalysisRunner(
        describe_video=describe_video, iter_frames=iter_frames, detect=detect, store=store
    )
    service.start(runner, VIDEO, 0, 299)
    assert runner.wait_idle(WAIT_SECONDS)

    status = service.get_status(runner, VIDEO)
    assert status.running is None
    assert status.failure is not None
    assert (status.failure.frame_index, status.failure.code) == (120, "video_unreadable")
    assert status.saved is not None
    assert (status.saved.start, status.saved.end) == (0, 29)
    saved = AnalysisStore(store.directory).load(VIDEO)
    assert saved is not None
    assert (saved.start, saved.end) == (0, 29)
    assert saved.frames == previous
