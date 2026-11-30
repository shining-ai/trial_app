"""解析の公開関数（状態の取得・開始・中断・フレームの検出の引き出し・追跡に使う列の引き出し）。

runner（とその store）は引数で受け取る。どれも動画の説明（一覧との完全一致の照合を含む）を取り、
照合済みの名前と署名だけを store に渡す（パストラバーサルを防ぐ）。例外は cancel の止める合図で、
走っている解析の名前との完全一致でしか効かないため、照合の前に出す。
pipeline は `lookup` を（`dependencies.get_lookup` 経由）、tracking は `lookup_sequence` を
（`dependencies.get_lookup_sequence` 経由）使う。
"""

from dataclasses import dataclass

from video_node.features.analysis.analysis_store import SavedAnalysis, StoreKey
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.frame_lookup import (
    SavedFrames,
    SavedSequence,
    Signature,
    resolve_frame,
    resolve_sequence,
    signature_matches,
)
from video_node.features.analysis.runner import AnalysisRunner, FailureInfo, RunningInfo
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoUnreadableError
from video_node.lib.errors import DomainError
from video_node.lib.logging import log_event

# 中断のとき、スレッドが止まるまで待つ上限（秒）。ふつうはフレーム 1 枚分で止まる
CANCEL_WAIT_SECONDS = 10.0


class InvalidRangeError(DomainError):
    """解析の範囲が不正（0 ≤ 開始 ≤ 終了 ≤ 総フレーム数 - 1 でない）。"""

    code = "invalid_range"


@dataclass(frozen=True)
class AnalyzedRange:
    start: int
    end: int


@dataclass(frozen=True)
class AnalysisStatus:
    """動画の解析の状態。running は動画に関係なく全体で走っている解析。"""

    video: str
    saved: AnalyzedRange | None
    running: RunningInfo | None
    failure: FailureInfo | None


def validate_range(start: int, end: int, frame_count: int) -> bool:
    """解析の範囲が 0 ≤ start ≤ end ≤ frame_count - 1 か。"""
    return 0 <= start <= end < frame_count


def get_status(runner: AnalysisRunner, video: str) -> AnalysisStatus:
    """動画の解析の状態を返す。一覧に無い名前は VideoNotFoundError（400）。

    開けない動画は保存済みの結果なしとして扱う（名前の照合は済んでいる。全体の running を返し、
    画面が別の動画の解析中のロックを効かせられるようにする）。
    """
    try:
        description = runner.describe_video(video)
    except VideoUnreadableError:
        return _status_without_saved(runner, video)
    return _status(runner, description)


def start(runner: AnalysisRunner, video: str, start: int, end: int) -> AnalysisStatus:
    """範囲を検査して解析を始める。走っている解析があれば AnalysisRunningError。"""
    description = runner.describe_video(video)
    if not validate_range(start, end, description.frame_count):
        raise InvalidRangeError(f"invalid range {start}-{end} for {description.frame_count} frames")
    runner.start(description, start, end)
    return _status(runner, description)


def cancel(runner: AnalysisRunner, video: str) -> AnalysisStatus:
    """その動画の解析が走っていれば止め、止まるまで待ってから状態を返す。

    止める合図は名前を照合する前に出す（解析中に動画が一覧から消えても止められるように）。
    request_stop は走っている解析の名前との完全一致でしか動かず、パスも作らない。
    状態の組み立てでは名前を照合し、一覧に無い名前は止めた後で VideoNotFoundError（400）にする。
    """
    running = runner.running_info()
    if running is not None and running.video == video:
        runner.request_stop(video)
        if not runner.wait_idle(CANCEL_WAIT_SECONDS):
            # 初回のモデルの読み込み中などで止まらない。合図は残り、次のフレームの前に効く
            log_event("analysis.cancel.timeout", video=video)
    try:
        description = runner.describe_video(video)
    except VideoUnreadableError:
        return _status_without_saved(runner, video)
    return _status(runner, description)


def lookup(runner: AnalysisRunner, video: str, frame_index: int) -> list[Detection] | str:
    """フレームの検出（保存する下限以上）か、結果が無い理由の code を返す。"""
    description = runner.describe_video(video)
    # 走っている解析を先に読む（読む間に完了して保存されても、後の読み込みが新しい結果を見る）
    running = runner.running_frames(description.name)
    saved = _current_saved(runner, description)
    saved_frames = (
        SavedFrames(start=saved.start, end=saved.end, frames=saved.frames) if saved else None
    )
    return resolve_frame(saved_frames, running, frame_index)


def lookup_sequence(runner: AnalysisRunner, video: str, frame_index: int) -> SavedSequence | str:
    """追跡に使う保存済みの列（保存ファイルの識別つき）か、追跡できない理由の code を返す。"""
    description = runner.describe_video(video)
    # 走っている解析を先に読む（`lookup` と同じ理由）。逆の順だと、解析が完了する瞬間に
    # 古い保存済みの列を読んだ後で走っている状態が消え、「解析中」の代わりに古い列で追跡してしまう
    running = runner.running_frames(description.name)
    loaded = _current_saved_with_key(runner, description)
    if loaded is None:
        return resolve_sequence(None, running, frame_index)
    saved, key = loaded
    resolved = resolve_sequence(
        SavedFrames(start=saved.start, end=saved.end, frames=saved.frames), running, frame_index
    )
    if isinstance(resolved, str):
        return resolved
    return SavedSequence(key=key, saved=resolved)


def _status(runner: AnalysisRunner, description: VideoDescription) -> AnalysisStatus:
    running = runner.running_info()
    saved = _current_saved(runner, description)
    return AnalysisStatus(
        video=description.name,
        saved=AnalyzedRange(start=saved.start, end=saved.end) if saved else None,
        running=running,
        failure=runner.failure(description.name),
    )


def _status_without_saved(runner: AnalysisRunner, video: str) -> AnalysisStatus:
    return AnalysisStatus(
        video=video, saved=None, running=runner.running_info(), failure=runner.failure(video)
    )


def _current_saved(runner: AnalysisRunner, description: VideoDescription) -> SavedAnalysis | None:
    """保存済みの結果のうち、署名が今の動画と一致するものだけを返す（FR-008）。"""
    loaded = _current_saved_with_key(runner, description)
    return loaded[0] if loaded is not None else None


def _current_saved_with_key(
    runner: AnalysisRunner, description: VideoDescription
) -> tuple[SavedAnalysis, StoreKey] | None:
    """署名が今の動画と一致する保存済みの結果と、その保存ファイルの識別を返す（FR-008）。"""
    loaded = runner.store.load_with_key(description.name)
    if loaded is None:
        return None
    saved, key = loaded
    current = Signature(size=description.size, mtime_ns=description.mtime_ns)
    if not signature_matches(Signature(size=saved.size, mtime_ns=saved.mtime_ns), current):
        return None
    return saved, key
