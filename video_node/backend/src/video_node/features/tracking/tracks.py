"""追跡の結果（追跡 ID の付いた枠）。"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    """1 フレームの追跡中の人物 1 人。

    box と confidence は、対応づいた入力の検出の値（box は元動画の座標）。
    """

    box: tuple[float, float, float, float]
    track_id: int
    confidence: float
