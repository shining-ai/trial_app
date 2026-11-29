"""解析の API（`POST /api/analysis/start`）の単体テスト（プラン 02 の 5 章 B8）。

TestClient を使い、runner の外側の依存（動画の説明・フレームの列・検出器）と store を差し替える。
"""

import threading
from collections.abc import Iterator
from pathlib import Path

import numpy as np
from fastapi.testclient import TestClient

from video_node.features.analysis.analysis_store import AnalysisStore
from video_node.features.analysis.dependencies import get_runner
from video_node.features.analysis.runner import AnalysisRunner
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoFrame
from video_node.main import create_app

WAIT_SECONDS = 10


def test_解析が走っている間に別の解析を始めると409_analysis_runningを返す(tmp_path: Path) -> None:
    started = threading.Event()
    release = threading.Event()

    def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
        started.set()
        assert release.wait(WAIT_SECONDS)
        for index in range(start, end + 1):
            rgb = np.zeros((2, 2, 3), dtype=np.uint8)
            yield index, VideoFrame(rgb=rgb, width=2, height=2, frame_count=30, fps=30.0)

    runner = AnalysisRunner(
        describe_video=lambda name: VideoDescription(name=name, frame_count=30, size=1, mtime_ns=1),
        iter_frames=iter_frames,
        detect=lambda rgb, min_threshold: [],
        store=AnalysisStore(tmp_path / "analyses"),
    )
    app = create_app()
    app.dependency_overrides[get_runner] = lambda: runner
    client = TestClient(app)
    try:
        first = client.post("/api/analysis/start", json={"video": "a.mp4", "start": 0, "end": 29})
        assert first.status_code == 202
        assert started.wait(WAIT_SECONDS)

        second = client.post("/api/analysis/start", json={"video": "b.mp4", "start": 0, "end": 9})

        assert second.status_code == 409
        assert second.json() == {"errors": [{"code": "analysis_running"}]}
    finally:
        release.set()
        assert runner.wait_idle(WAIT_SECONDS)
