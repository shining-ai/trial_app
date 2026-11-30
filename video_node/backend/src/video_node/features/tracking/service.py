"""フレームの追跡の結果を、保存済みの解析の結果から求める（tracking.md FR-002・FR-005）。

保存済みの範囲の全フレームを、上流の人物検出のしきい値で絞ってから先頭から順に追跡し、
指定のフレームの分を返す。範囲全体を一度に計算して記憶するので、見たフレームの順序に依らず
同じ結果になる（ADR-0004）。結果はファイルに保存しない（FR-007）。
予期しない例外は捕まえない（pipeline の service が `err` 付きで記録して 500 にする）。
"""

import time
from collections.abc import Sequence

from video_node.features.analysis.detections import Detection, filter_by_threshold
from video_node.features.analysis.frame_lookup import LookupSequence
from video_node.features.tracking.byte_tracker import track_sequence
from video_node.features.tracking.track_cache import TrackCache
from video_node.features.tracking.tracks import Track
from video_node.lib.logging import log_event

# これより長くかかった追跡の計算だけを info に記録する（logging.md ルール 5）
SLOW_COMPUTE_MS = 1000
# 記憶のキーに使うしきい値の桁。検証が許す刻みのずれ（1e-9 未満）で別のキーにならないよう丸める
THRESHOLD_KEY_DIGITS = 6


def track_frame(
    cache: TrackCache,
    lookup_sequence: LookupSequence,
    video: str,
    frame_index: int,
    threshold: float,
) -> list[Track] | str:
    """フレームの追跡中の人物か、追跡できない理由の code（解析中・未解析・解析範囲外）を返す。"""
    found = lookup_sequence(video, frame_index)
    if isinstance(found, str):
        return found
    saved = found.saved
    # 範囲もキーに入れる（保存ファイルの識別と中身がずれても、別の長さの結果を引かない）
    key = (found.key, saved.start, saved.end, round(threshold, THRESHOLD_KEY_DIGITS))
    tracked = cache.get(key)
    if tracked is None:
        # 計算は同時に 1 本だけ（しきい値を続けて動かしたとき、範囲全体の計算が並んでメモリと CPU を
        # 食い合わないようにする）。待っていた要求は、先の計算が記憶に入れた結果を使う
        with cache.compute_lock:
            tracked = cache.get(key)
            if tracked is None:
                tracked = _compute(saved.frames, threshold, video)
                cache.put(key, tracked)
    return tracked[frame_index - saved.start]


def _compute(frames: Sequence[list[Detection]], threshold: float, video: str) -> list[list[Track]]:
    """範囲の全フレームをしきい値で絞ってから先頭から順に追跡する。遅かったときだけ記録する。"""
    started = time.perf_counter()
    tracked = track_sequence([filter_by_threshold(detections, threshold) for detections in frames])
    ms = round((time.perf_counter() - started) * 1000)
    if ms > SLOW_COMPUTE_MS:
        log_event("tracking.compute", ms=ms, frameCount=len(frames), video=video)
    return tracked
