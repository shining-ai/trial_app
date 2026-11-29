"""解析の結果の保存と読み込み（FR-008）の結合テスト（プラン 02 の 5 章 B9・B10）。

一時ディレクトリに実ファイルの動画と保存ファイルを作る。GPU・ネットワークは使わない。
"""

import os
from pathlib import Path

import av
import numpy as np
import pytest

from video_node.features.analysis import service
from video_node.features.analysis.analysis_store import AnalysisStore, SavedAnalysis
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.runner import AnalysisRunner
from video_node.features.videos import service as videos_service

VIDEO = "clip.mp4"


def write_video(path: Path, frame_count: int) -> None:
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("mpeg4", rate=10)
        stream.width = 64
        stream.height = 48
        stream.pix_fmt = "yuv420p"
        for number in range(frame_count):
            gray = np.full((48, 64, 3), number * 10, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(gray, format="rgb24")
            frame.pts = number
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def frames_for(start: int, end: int, base: float) -> list[list[Detection]]:
    return [
        [Detection(box=(base + i, 1.0, base + i + 10.0, 20.0), confidence=0.5 + i / 100)]
        for i in range(end - start + 1)
    ]


def test_保存した結果を別のstoreで読め_新しい保存で置き換わる(tmp_path: Path) -> None:
    directory = tmp_path / "analyses"
    first = AnalysisStore(directory)
    first.save(
        SavedAnalysis(
            video_name=VIDEO, size=10, mtime_ns=20, start=0, end=29, frames=frames_for(0, 29, 0.0)
        )
    )
    replacement = frames_for(10, 19, 500.0)
    first.save(
        SavedAnalysis(video_name=VIDEO, size=10, mtime_ns=20, start=10, end=19, frames=replacement)
    )

    # 再起動の代わりに、メモリを共有しない新しい store で読む
    loaded = AnalysisStore(directory).load(VIDEO)

    assert loaded == SavedAnalysis(
        video_name=VIDEO, size=10, mtime_ns=20, start=10, end=19, frames=replacement
    )


@pytest.mark.parametrize("change", ["size", "mtime"])
def test_動画の大きさか更新日時が変わった保存結果は使わない(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    monkeypatch.setenv("VIDEO_NODE_DATA_DIR", str(tmp_path))
    video = tmp_path / "videos" / VIDEO
    video.parent.mkdir()
    write_video(video, 10)
    stat = video.stat()
    store = AnalysisStore(tmp_path / "analyses")
    store.save(
        SavedAnalysis(
            video_name=VIDEO,
            size=stat.st_size,
            mtime_ns=stat.st_mtime_ns,
            start=0,
            end=9,
            frames=frames_for(0, 9, 0.0),
        )
    )
    runner = AnalysisRunner(
        describe_video=videos_service.describe_video,
        iter_frames=videos_service.iter_frames,
        detect=lambda rgb, min_threshold: [],
        store=store,
    )
    saved_before = service.get_status(runner, VIDEO).saved
    assert saved_before is not None
    assert (saved_before.start, saved_before.end) == (0, 9)

    if change == "size":
        # 中身（大きさ）だけを変え、更新日時は元に戻す
        write_video(video, 12)
        assert video.stat().st_size != stat.st_size
        os.utime(video, ns=(stat.st_atime_ns, stat.st_mtime_ns))
    else:
        os.utime(video, ns=(stat.st_atime_ns, stat.st_mtime_ns + 1_000_000_000))

    assert service.get_status(runner, VIDEO).saved is None
    assert service.lookup(runner, VIDEO, 5) == "not_analyzed"
