"""解析の service の単体テスト（プラン 02 の 5 章 B4 と、工程 F で足した中断の合図）。"""

import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np
import pytest

from video_node.features.analysis import service
from video_node.features.analysis.analysis_store import AnalysisStore
from video_node.features.analysis.runner import AnalysisRunner
from video_node.features.analysis.service import validate_range
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoFrame

WAIT_SECONDS = 10


@pytest.mark.parametrize(
    ("start", "end", "valid"),
    [
        (0, 29, True),
        (29, 29, True),
        (-1, 29, False),
        (0, 30, False),
        (5, 4, False),
    ],
)
def test_範囲は0以上で開始が終了以下かつ終了が総フレーム数未満のときだけ通る(
    start: int, end: int, valid: bool
) -> None:
    assert validate_range(start, end, frame_count=30) is valid


def test_中断は走っている解析に止める合図を出し_止まってから保存せずに状態を返す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # 合図が出ないとフレームの列は進まず、止まるのを待つ上限（ここでは短くする）を過ぎて
    # running が残る
    monkeypatch.setattr(service, "CANCEL_WAIT_SECONDS", 1.0)
    reached = threading.Event()
    release = threading.Event()

    def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
        for index in range(start, end + 1):
            if index == 1:
                reached.set()
                assert release.wait(WAIT_SECONDS)
            rgb = np.zeros((2, 2, 3), dtype=np.uint8)
            yield index, VideoFrame(rgb=rgb, width=2, height=2, frame_count=30, fps=30.0)

    store = AnalysisStore(tmp_path / "analyses")
    runner = AnalysisRunner(
        describe_video=lambda name: VideoDescription(name=name, frame_count=30, size=1, mtime_ns=1),
        iter_frames=iter_frames,
        detect=lambda rgb, min_threshold: [],
        store=store,
    )
    original_request_stop = runner.request_stop

    def request_stop_then_release(video: str) -> None:
        original_request_stop(video)
        release.set()

    runner.request_stop = request_stop_then_release  # type: ignore[method-assign]
    try:
        service.start(runner, "a.mp4", 0, 29)
        assert reached.wait(WAIT_SECONDS)

        status = service.cancel(runner, "a.mp4")
    finally:
        release.set()
        runner.wait_idle(WAIT_SECONDS)

    assert status.running is None
    assert status.saved is None
    assert status.failure is None
    assert store.load("a.mp4") is None
