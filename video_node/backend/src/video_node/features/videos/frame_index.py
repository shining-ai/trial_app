"""フレーム番号と PTS（表示時刻）の対応表。

表は動画の PTS を昇順・重複なしに並べたもので、フレーム番号はその位置を指す。
"""

from collections.abc import Iterable, Sequence

from video_node.lib.errors import DomainError


class FrameOutOfRangeError(DomainError):
    """フレーム番号が表の範囲（0 以上 表の長さ未満）の外にある。"""

    code = "frame_out_of_range"


def build_frame_table(pts_values: Iterable[int | None]) -> list[int]:
    """PTS の値から、None を除き重複を 1 つにまとめ、昇順に並べた表を作る。"""
    return sorted({pts for pts in pts_values if pts is not None})


def pts_for_frame(table: Sequence[int], index: int) -> int:
    """フレーム番号に対応する PTS を返す。範囲外なら例外にする。

    負の番号は Python の添字として末尾を返してしまうので、範囲を明示的に検査する。
    """
    if 0 <= index < len(table):
        return table[index]
    raise FrameOutOfRangeError(f"frame index {index} is out of range for {len(table)} frames")
