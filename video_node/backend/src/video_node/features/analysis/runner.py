"""解析のスレッドの持ち主。アプリに 1 つ作り、同時に走る解析を 1 つに保つ（I/O 層）。

走っている解析（動画・範囲・署名・処理済みの検出・止める合図）と、動画ごとの最後の失敗を
`threading.Lock` で守って持つ。解析はデーモンスレッドで `run_job` を走らせ、
完了したときだけ保存する。
スレッドの境界では予期しない例外を再送出しない（受け取る先が無い）。`err` 付きで記録して
失敗（`analysis_failed`。保存の失敗は `save_failed`）にし、
走っている状態は finally で必ず消す（ADR-0003）。
スレッドは contextvars を引き継がないため、冒頭で解析の ID を runId としてログの相関 ID に入れる。
"""

import threading
import time
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field

from video_node.features.analysis.analysis_job import (
    Cancelled,
    Completed,
    Detect,
    Failed,
    JobResult,
    run_job,
)
from video_node.features.analysis.analysis_store import AnalysisStore, SavedAnalysis
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.frame_lookup import RunningFrames
from video_node.features.videos.service import VideoDescription
from video_node.features.videos.video_reader import VideoFrame
from video_node.lib.errors import DomainError
from video_node.lib.logging import log_event, reset_log_context, set_log_context

# 予期しない例外で止まったときの失敗の code
ANALYSIS_FAILED = "analysis_failed"
# 範囲を最後まで解析した後、結果を保存できなかったときの失敗の code（frame_index は範囲の最後）
SAVE_FAILED = "save_failed"

DescribeVideo = Callable[[str], VideoDescription]
IterFrames = Callable[[str, int, int], Iterator[tuple[int, VideoFrame]]]


class AnalysisRunningError(DomainError):
    """解析がすでに走っている（同時に走る解析は 1 つ。FR-009）。"""

    code = "analysis_running"


@dataclass(frozen=True)
class FailureInfo:
    """最後に失敗した解析の、失敗したフレーム番号と理由の code。

    保存の失敗（save_failed）では、範囲の最後のフレーム番号（解析し終えた位置）を入れる。
    """

    frame_index: int
    code: str


@dataclass(frozen=True)
class RunningInfo:
    """走っている解析の要約（処理済みのフレーム数と範囲のフレーム数）。"""

    video: str
    start: int
    end: int
    processed: int
    total: int


@dataclass(eq=False)
class _Job:
    description: VideoDescription
    start: int
    end: int
    frames: list[list[Detection]] = field(default_factory=list)
    stop: threading.Event = field(default_factory=threading.Event)
    thread: threading.Thread | None = None


class AnalysisRunner:
    """解析の開始・止める合図・状態の写しを受け持つ。依存はコンストラクタで受け取る。"""

    def __init__(
        self,
        *,
        describe_video: DescribeVideo,
        iter_frames: IterFrames,
        detect: Detect,
        store: AnalysisStore,
    ) -> None:
        self.describe_video = describe_video
        self.store = store
        self._iter_frames = iter_frames
        self._detect = detect
        self._lock = threading.Lock()
        self._job: _Job | None = None
        self._failures: dict[str, FailureInfo] = {}

    def start(self, description: VideoDescription, start: int, end: int) -> None:
        """解析をバックグラウンドで始める。走っている解析があれば AnalysisRunningError。"""
        with self._lock:
            if self._job is not None:
                raise AnalysisRunningError(f"analysis is running: {self._job.description.name}")
            self._failures.pop(description.name, None)
            job = _Job(description=description, start=start, end=end)
            job.thread = threading.Thread(target=self._run, args=(job,), daemon=True)
            self._job = job
        try:
            job.thread.start()
        except BaseException:
            # スレッドを作れなかったときに「解析中」のまま残さない
            with self._lock:
                if self._job is job:
                    self._job = None
            raise

    def request_stop(self, video: str) -> None:
        """走っている解析がその動画のものなら、止める合図を出す（次のフレームの前に止まる）。"""
        with self._lock:
            if self._job is not None and self._job.description.name == video:
                self._job.stop.set()

    def wait_idle(self, timeout: float) -> bool:
        """走っている解析が終わるまで最大 timeout 秒待つ。終わっていれば（何も無ければ）真。"""
        with self._lock:
            job = self._job
        if job is None or job.thread is None:
            return True
        job.thread.join(timeout)
        return not job.thread.is_alive()

    def running_info(self) -> RunningInfo | None:
        """走っている解析の要約。動画に関係なく全体で 0 か 1 つ。"""
        with self._lock:
            job = self._job
            if job is None:
                return None
            return RunningInfo(
                video=job.description.name,
                start=job.start,
                end=job.end,
                processed=len(job.frames),
                total=job.end - job.start + 1,
            )

    def running_frames(self, video: str) -> RunningFrames | None:
        """その動画の解析が走っていれば、処理済みの検出の写しを返す。"""
        with self._lock:
            job = self._job
            if job is None or job.description.name != video:
                return None
            return RunningFrames(start=job.start, end=job.end, frames=list(job.frames))

    def failure(self, video: str) -> FailureInfo | None:
        """その動画で最後に失敗した解析の情報（次の解析を始めるまで持つ）。"""
        with self._lock:
            return self._failures.get(video)

    def _append(self, job: _Job, detections: list[Detection]) -> None:
        with self._lock:
            job.frames.append(detections)

    def _run(self, job: _Job) -> None:
        name = job.description.name
        token = set_log_context(run_id=uuid.uuid4().hex)
        started = time.perf_counter()
        source: Iterator[tuple[int, VideoFrame]] | None = None
        log_event("analysis.run.start", video=name, start=job.start, end=job.end)
        try:
            try:
                source = self._iter_frames(name, job.start, job.end)
            except DomainError as e:
                # 始める前の照合で失敗した（動画が一覧から消えたなど）。理由の code を残す
                result: JobResult = Failed(frame_index=job.start, code=e.code, error=e)
            else:
                result = run_job(
                    start=job.start,
                    frames=((index, frame.rgb) for index, frame in source),
                    detect=self._detect,
                    on_frame=lambda _index, detections: self._append(job, detections),
                    should_stop=job.stop.is_set,
                )
            elapsed = round((time.perf_counter() - started) * 1000)
            if isinstance(result, Completed):
                self._save(job, elapsed)
            elif isinstance(result, Cancelled):
                log_event("analysis.run.cancel", ms=elapsed, frameCount=len(job.frames))
            else:
                # DomainError は I/O 層（videos・detector）で err 付きで記録済み。ここでは code だけ
                self._record_failure(name, FailureInfo(result.frame_index, result.code))
                log_event(
                    "analysis.run.fail",
                    level="error",
                    ms=elapsed,
                    code=result.code,
                    frameIndex=result.frame_index,
                )
        except Exception as e:
            frame_index = job.start + len(job.frames)
            self._record_failure(name, FailureInfo(frame_index, ANALYSIS_FAILED))
            log_event("analysis.run.fail", err=e, code=ANALYSIS_FAILED, frameIndex=frame_index)
        finally:
            # 走っている状態は、後始末の失敗に関係なく必ず消す（以後の解析が 409 で詰まらない）
            with self._lock:
                if self._job is job:
                    self._job = None
            if source is not None and hasattr(source, "close"):
                try:
                    source.close()
                except Exception as e:
                    log_event("analysis.run.close", err=e)
            reset_log_context(token)

    def _save(self, job: _Job, elapsed: int) -> None:
        """完了した解析を保存する。失敗はフレームに結び付けず save_failed にする。"""
        name = job.description.name
        try:
            self.store.save(
                SavedAnalysis(
                    video_name=name,
                    size=job.description.size,
                    mtime_ns=job.description.mtime_ns,
                    start=job.start,
                    end=job.end,
                    frames=list(job.frames),
                )
            )
        except (OSError, ValueError):
            # 記録は store で err 付きで済んでいる。ここでは code だけ
            self._record_failure(name, FailureInfo(job.end, SAVE_FAILED))
            log_event(
                "analysis.run.fail", level="error", ms=elapsed, code=SAVE_FAILED, frameIndex=job.end
            )
            return
        except Exception as e:
            # store が記録しない予期しない例外。err を付けて記録する
            self._record_failure(name, FailureInfo(job.end, SAVE_FAILED))
            log_event("analysis.run.fail", err=e, ms=elapsed, code=SAVE_FAILED, frameIndex=job.end)
            return
        log_event("analysis.run.end", ms=elapsed, frameCount=len(job.frames))

    def _record_failure(self, video: str, failure: FailureInfo) -> None:
        with self._lock:
            self._failures[video] = failure


def create_runner() -> AnalysisRunner:
    """本物の依存（動画・検出器・保存先）を配線した runner を作る。"""
    from video_node.features.analysis.detector import detect_persons
    from video_node.features.videos import service as videos_service
    from video_node.lib.config import get_data_dir

    return AnalysisRunner(
        describe_video=videos_service.describe_video,
        iter_frames=videos_service.iter_frames,
        detect=detect_persons,
        store=AnalysisStore(get_data_dir() / "analyses"),
    )
