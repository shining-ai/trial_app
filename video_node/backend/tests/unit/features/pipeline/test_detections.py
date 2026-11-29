"""検出結果のしきい値フィルタ（features/pipeline/detections.py）の単体テスト。"""

import numpy as np

from video_node.features.analysis.detections import Detection, filter_by_threshold


def _detections(confidences: list[float]) -> list[Detection]:
    return [
        Detection(box=(10.0, 20.0, 30.0, 40.0), confidence=confidence) for confidence in confidences
    ]


def _confidences(detections: list[Detection]) -> list[float]:
    return [detection.confidence for detection in detections]


def test_しきい値0_50では0_42を落として0_67と0_91を残す() -> None:
    result = filter_by_threshold(_detections([0.42, 0.67, 0.91]), 0.50)

    assert _confidences(result) == [0.67, 0.91]


def test_しきい値0_70では0_91だけを残す() -> None:
    result = filter_by_threshold(_detections([0.42, 0.67, 0.91]), 0.70)

    assert _confidences(result) == [0.91]


def test_信頼度としきい値がちょうど同じ値なら残す() -> None:
    result = filter_by_threshold(_detections([0.42, 0.67, 0.91]), 0.67)

    assert _confidences(result) == [0.67, 0.91]


def test_しきい値0_00なら全件を残す() -> None:
    result = filter_by_threshold(_detections([0.42, 0.67, 0.91]), 0.00)

    assert len(result) == 3


def test_しきい値1_00なら全件を落とす() -> None:
    result = filter_by_threshold(_detections([0.42, 0.67, 0.91]), 1.00)

    assert result == []


def test_検出が空なら空を返す() -> None:
    assert filter_by_threshold([], 0.50) == []


def test_float32の0_70はしきい値0_70で残す() -> None:
    result = filter_by_threshold(_detections([float(np.float32(0.70))]), 0.70)

    assert len(result) == 1


def test_0_69はしきい値0_70で落とす() -> None:
    result = filter_by_threshold(_detections([0.69]), 0.70)

    assert result == []


def test_残す検出の順序は入力の順序を保つ() -> None:
    result = filter_by_threshold(_detections([0.91, 0.10, 0.67, 0.95]), 0.50)

    assert _confidences(result) == [0.91, 0.67, 0.95]


def test_許容差の下端ちょうどの信頼度は残し_そこから下は落とす() -> None:
    # 0.70 - 1e-6 を float で表した値。判定は >= なので、ちょうどの値は残る
    at_edge = filter_by_threshold(_detections([0.6999989999999999]), 0.70)
    below_edge = filter_by_threshold(_detections([0.6999988]), 0.70)

    assert len(at_edge) == 1
    assert below_edge == []
