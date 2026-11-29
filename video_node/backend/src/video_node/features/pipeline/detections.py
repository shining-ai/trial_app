"""人物検出の結果（枠と信頼度）をしきい値で絞り込む。

枠の座標 box は元動画の座標（x1, y1, x2, y2）。
"""

from collections.abc import Sequence
from dataclasses import dataclass

# float32 で表した信頼度（例: 0.70 は 0.6999999880791）を、
# 同じ値のしきい値で落とさないための許容差。しきい値ちょうどの検出は残す（判定は >=）。
THRESHOLD_TOLERANCE = 1e-6


@dataclass(frozen=True)
class Detection:
    """1 件の検出。box は元動画の座標 (x1, y1, x2, y2)。"""

    box: tuple[float, float, float, float]
    confidence: float


def filter_by_threshold(detections: Sequence[Detection], threshold: float) -> list[Detection]:
    """信頼度がしきい値以上（許容差を含む）の検出だけを、入力の順序を保って返す。"""
    return [
        detection
        for detection in detections
        if detection.confidence >= threshold - THRESHOLD_TOLERANCE
    ]
