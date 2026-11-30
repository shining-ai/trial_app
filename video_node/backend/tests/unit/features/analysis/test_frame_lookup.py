"""フレームの結果を決める規則（FR-002・FR-005）の単体テスト。

保存済みだけ・結果なしの場合は E2E（シナリオ 1-1・1-4）が守るので、ここでは
「走っている解析が保存済みの結果より優先される」分岐だけを確かめる（プラン 02 の 5 章 B5）。
"""

from video_node.features.analysis.detections import Detection
from video_node.features.analysis.frame_lookup import RunningFrames, SavedFrames, resolve_frame

SAVED_A = [[Detection(box=(1.0, 1.0, 2.0, 2.0), confidence=0.8)] for _ in range(30)]


def detection_b(index: int) -> list[Detection]:
    return [Detection(box=(float(index), 0.0, float(index) + 1.0, 1.0), confidence=0.9)]


def test_走っている解析は保存済みより優先され_範囲外では保存済みの規則に従う() -> None:
    saved = SavedFrames(start=0, end=29, frames=SAVED_A)
    running = RunningFrames(start=0, end=299, frames=[detection_b(i) for i in range(10)])

    assert resolve_frame(saved, running, 5) == detection_b(5)
    # 走っている範囲の未処理のフレームは、保存済みの結果に戻らず未解析
    assert resolve_frame(saved, running, 20) == "not_analyzed"

    running_elsewhere = RunningFrames(start=100, end=199, frames=[])

    assert resolve_frame(saved, running_elsewhere, 20) == SAVED_A[20]
    assert resolve_frame(saved, running_elsewhere, 250) == "out_of_analyzed_range"
