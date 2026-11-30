"""フレームの検出をどの結果から引くかを決める規則（純粋。FR-002・FR-005・FR-008）。

1. その動画の解析が走っていて、フレームが走っている範囲に入るとき:
   処理済みならその検出、未処理なら未解析
2. 1 に当たらず保存済みの結果があるとき: 範囲内ならその検出、範囲外なら解析範囲外
3. どちらも無いとき: 未解析
走っている範囲では保存済みの結果に戻らない（どちらの結果を見ているかを取り違えないため）。

追跡（tracking）は 1 フレームではなく保存済みの列全体を使う。`resolve_sequence` はその列を返す。
走っている範囲の中では追跡しない（解析中。tracking.md FR-005）。保存済みの範囲の判定は
`resolve_frame` と共通（`_saved_range_code`）。
"""

from collections.abc import Callable, Hashable, Sequence
from dataclasses import dataclass

from video_node.features.analysis.detections import Detection

NOT_ANALYZED = "not_analyzed"
OUT_OF_ANALYZED_RANGE = "out_of_analyzed_range"
ANALYSIS_IN_PROGRESS = "analysis_in_progress"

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
class SavedSequence:
    """追跡に渡す保存済みの列。key は保存ファイルの識別で、保存が置き換われば変わる。

    key の型を store の `StoreKey` にしないのは、純粋な規則のこのモジュールを
    I/O 層に依存させないため。
    """

    key: Hashable
    saved: SavedFrames


# 動画名とフレーム番号から、保存済みの列か追跡できない理由の code を返す関数（tracking が使う）
LookupSequence = Callable[[str, int], SavedSequence | str]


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
    code = _saved_range_code(saved, frame_index)
    if code is not None:
        return code
    assert saved is not None
    return saved.frames[frame_index - saved.start]


def resolve_sequence(
    saved: SavedFrames | None, running: RunningFrames | None, frame_index: int
) -> SavedFrames | str:
    """追跡に使う保存済みの列か、追跡できない理由の code を返す。

    走っている範囲の中は、処理済みかどうかに依らず解析中（処理済みの分では追跡しない）。
    未処理のフレームでは上流の人物検出が先に未解析になるので、追跡がこの code を見せることはない。
    """
    if running is not None and running.start <= frame_index <= running.end:
        return ANALYSIS_IN_PROGRESS
    code = _saved_range_code(saved, frame_index)
    if code is not None:
        return code
    assert saved is not None
    return saved


def _saved_range_code(saved: SavedFrames | None, frame_index: int) -> str | None:
    """保存済みの範囲の中なら None、無ければ未解析、範囲の外なら解析範囲外の code。"""
    if saved is None:
        return NOT_ANALYZED
    if saved.start <= frame_index <= saved.end:
        return None
    return OUT_OF_ANALYZED_RANGE
