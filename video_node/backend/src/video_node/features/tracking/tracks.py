"""追跡の結果（追跡 ID の付いた枠）。"""

from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Track:
    """1 フレームの追跡中の人物 1 人。

    box と confidence は、対応づいた入力の検出の値（box は元動画の座標）。
    """

    box: tuple[float, float, float, float]
    track_id: int
    confidence: float


# 動画名・フレーム番号・上流の人物検出のしきい値から、追跡の結果か結果が無い理由の code を返す関数。
# 提供するのは tracking（`dependencies.get_track_frame`）、使うのは pipeline の実行
TrackFrame = Callable[[str, int, float], list[Track] | str]
