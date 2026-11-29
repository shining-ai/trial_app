"""フレームの検出をどの結果から引くかを決める規則（純粋。FR-002・FR-005・FR-008）。

1. その動画の解析が走っていて、フレームが走っている範囲に入るとき:
   処理済みならその検出、未処理なら未解析
2. 1 に当たらず保存済みの結果があるとき: 範囲内ならその検出、範囲外なら解析範囲外
3. どちらも無いとき: 未解析
走っている範囲では保存済みの結果に戻らない（どちらの結果を見ているかを取り違えないため）。
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from video_node.features.analysis.detections import Detection

NOT_ANALYZED = "not_analyzed"
OUT_OF_ANALYZED_RANGE = "out_of_analyzed_range"

# 動画名とフレーム番号から、検出のリストか結果が無い理由の code を返す関数（pipeline が受け取る形）
LookupDetections = Callable[[str, int], list[Detection] | str]


@dataclass(frozen=True)
class SavedFrames:
    """保存済みの結果。frames[i] はフレーム start + i の検出。"""

    start: int
    end: int
    frames: Sequence[list[Detection]]


@dataclass(frozen=True)
class RunningFrames:
    """走っている解析の写し。frames は start から処理済みの分だけ並ぶ。"""

    start: int
    end: int
    frames: Sequence[list[Detection]]


@dataclass(frozen=True)
class Signature:
    """動画ファイルの署名（大きさ・更新日時）。変わっていたら保存済みの結果を使わない。"""

    size: int
    mtime_ns: int


def signature_matches(saved: Signature, current: Signature) -> bool:
    """保存したときの署名と今の動画の署名が一致するか。"""
    return saved == current


def resolve_frame(
    saved: SavedFrames | None, running: RunningFrames | None, frame_index: int
) -> list[Detection] | str:
    """フレームの検出のリストか、結果が無い理由の code を返す。"""
    if running is not None and running.start <= frame_index <= running.end:
        offset = frame_index - running.start
        if offset < len(running.frames):
            return running.frames[offset]
        return NOT_ANALYZED
    if saved is None:
        return NOT_ANALYZED
    if saved.start <= frame_index <= saved.end:
        return saved.frames[frame_index - saved.start]
    return OUT_OF_ANALYZED_RANGE
