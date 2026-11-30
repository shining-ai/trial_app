"""解析の 1 ジョブ（範囲のフレームを順に検出して渡す）の単体テスト（プラン 02 の 5 章 B3・B11）。"""

from collections.abc import Iterator

import numpy as np

from video_node.features.analysis.analysis_job import Completed, Failed, run_job
from video_node.features.analysis.detections import Detection
from video_node.lib.errors import DomainError


class InferenceFailed(DomainError):
    code = "inference_failed"


def frames(start: int, end: int) -> Iterator[tuple[int, np.ndarray]]:
    for index in range(start, end + 1):
        rgb = np.zeros((2, 2, 3), dtype=np.uint8)
        rgb[0, 0, 0] = index
        yield index, rgb


def test_保存するのは信頼度0_05以上の候補だけ() -> None:
    received: list[tuple[int, list[Detection]]] = []
    requested_thresholds: list[float] = []
    candidates = [
        Detection(box=(0.0, 0.0, 1.0, 1.0), confidence=0.0499),
        Detection(box=(1.0, 0.0, 2.0, 1.0), confidence=0.05),
        Detection(box=(2.0, 0.0, 3.0, 1.0), confidence=0.9),
    ]

    result = run_job(
        start=0,
        frames=frames(0, 0),
        detect=lambda rgb, min_threshold: (
            requested_thresholds.append(min_threshold) or list(candidates)
        ),
        on_frame=lambda index, detections: received.append((index, detections)),
        should_stop=lambda: False,
    )

    assert result == Completed()
    # 検出器には保存の下限 0.05 を渡し、返った候補も 0.05 以上だけを残す
    assert requested_thresholds == [0.05]
    assert received == [(0, [candidates[1], candidates[2]])]


def test_検出器が途中で失敗したらそのフレームで止まりcodeを返す() -> None:
    received: list[int] = []
    error = InferenceFailed("boom")

    def detect(rgb: np.ndarray, min_threshold: float) -> list[Detection]:
        if int(rgb[0, 0, 0]) == 3:
            raise error
        return []

    result = run_job(
        start=0,
        frames=frames(0, 9),
        detect=detect,
        on_frame=lambda index, detections: received.append(index),
        should_stop=lambda: False,
    )

    assert isinstance(result, Failed)
    assert (result.frame_index, result.code, result.error) == (3, "inference_failed", error)
    assert received == [0, 1, 2]
