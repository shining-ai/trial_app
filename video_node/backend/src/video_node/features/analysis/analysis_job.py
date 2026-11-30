"""解析の 1 ジョブ: 範囲のフレームを順に検出し、保存する下限以上の検出を 1 フレームずつ渡す。

フレームの列・検出・結果の受け取り・止める合図は引数の関数で受け取り、このモジュールは順序と
終わり方（完了・中断・失敗）の判定だけを持つ。副作用は、各フレームの処理中にログの相関 ID
（frameIndex）を contextvars に設定することだけ。
DomainError 以外の予期しない例外は捕まえない（呼び出し側の runner が記録して失敗にする）。
"""

from collections.abc import Callable, Iterator
from dataclasses import dataclass

import numpy as np

from video_node.features.analysis.constants import MIN_SAVED_CONFIDENCE
from video_node.features.analysis.detections import Detection, filter_by_threshold
from video_node.lib.errors import DomainError
from video_node.lib.logging import reset_log_context, set_log_context

# 第 2 引数は必要な信頼度の下限。NMS 向けに少し下げるのは detector 側の責務
Detect = Callable[[np.ndarray, float], list[Detection]]


@dataclass(frozen=True)
class Completed:
    """範囲の最後のフレームまで処理した。"""


@dataclass(frozen=True)
class Cancelled:
    """止める合図で、範囲の途中で止めた。"""


@dataclass(frozen=True, eq=False)
class Failed:
    """frame_index のフレームの読み込みか検出が DomainError で失敗した。"""

    frame_index: int
    code: str
    error: DomainError


JobResult = Completed | Cancelled | Failed


def run_job(
    *,
    start: int,
    frames: Iterator[tuple[int, np.ndarray]],
    detect: Detect,
    on_frame: Callable[[int, list[Detection]], None],
    should_stop: Callable[[], bool],
) -> JobResult:
    """フレームの列を最後まで、または止める合図か失敗まで処理する。

    失敗したフレームの番号は「次に処理するはずだった番号」。読み込みで失敗したとき、
    列は番号を返せないため、処理済みの数から求める。
    """
    next_index = start
    while True:
        if should_stop():
            return Cancelled()
        token = set_log_context(frame_index=next_index)
        try:
            item = next(frames, None)
            if item is None:
                return Completed()
            index, rgb = item
            detections = filter_by_threshold(
                detect(rgb, MIN_SAVED_CONFIDENCE), MIN_SAVED_CONFIDENCE
            )
        except DomainError as e:
            # 記録は I/O 層（videos・detector）で済んでいる。ここでは失敗の結果に変えるだけ
            return Failed(frame_index=next_index, code=e.code, error=e)
        finally:
            reset_log_context(token)
        on_frame(index, detections)
        next_index = index + 1
