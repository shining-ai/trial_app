"""パイプラインの実行。runId を作り、検証 → 実行 → プレビュー化して応答の形にする。

フレームの読み込み・解析済みの検出の引き出し・追跡の結果の引き出しは、引数
（controller が依存として注入）で受け取る。
予期しない例外は `err` 付きで記録して再送出する（500 になる。logging.md ルール 3）。
"""

import time
import uuid

from video_node.features.analysis.detections import Detection
from video_node.features.analysis.frame_lookup import LookupDetections
from video_node.features.pipeline.execution import (
    FrameData,
    NodeResult,
    ReadFrame,
    TrackedFrame,
    execute_graph,
)
from video_node.features.pipeline.graph_validation import GraphError, validate_graph
from video_node.features.pipeline.preview import make_preview
from video_node.features.pipeline.request_models import (
    DetectionItem,
    NodeError,
    NodeRunResult,
    NodeStatus,
    PersonDetectorOutput,
    PreviewImage,
    RunRequest,
    RunResponse,
    SourceInfo,
    TrackerOutput,
    TrackItem,
    VideoInputOutput,
)
from video_node.features.tracking.tracks import TrackFrame
from video_node.features.videos import service as videos_service
from video_node.lib.logging import log_event, reset_log_context, set_log_context


class InvalidGraphError(Exception):
    """グラフの意味の不正（400）。errors に検証の結果を持つ。"""

    def __init__(self, errors: list[GraphError]) -> None:
        super().__init__(f"invalid graph: {[error.code for error in errors]}")
        self.errors = errors


def read_frame_data(name: str, index: int) -> FrameData:
    """videos の読み込み結果を、グラフ実行が使う FrameData に詰め替える。"""
    frame = videos_service.read_frame(name, index)
    return FrameData(
        rgb=frame.rgb,
        width=frame.width,
        height=frame.height,
        frame_count=frame.frame_count,
        fps=frame.fps,
    )


def run_pipeline(
    request: RunRequest, read_frame: ReadFrame, lookup: LookupDetections, track_frame: TrackFrame
) -> RunResponse:
    """グラフを 1 フレーム分実行して応答を作る。不正なグラフは InvalidGraphError。"""
    run_id = uuid.uuid4().hex
    token = set_log_context(run_id=run_id, frame_index=request.frame_index)
    started = time.perf_counter()
    try:
        log_event(
            "pipeline.run.start",
            nodeCount=len(request.graph.nodes),
            edgeCount=len(request.graph.edges),
        )
        errors = validate_graph(request.graph)
        if errors:
            log_event("pipeline.run.invalid", codes=[error.code for error in errors])
            raise InvalidGraphError(errors)
        results = execute_graph(request.graph, request.frame_index, read_frame, lookup, track_frame)
        response = RunResponse(
            run_id=run_id,
            nodes={node_id: _to_node_result(result) for node_id, result in results.items()},
        )
    except InvalidGraphError:
        raise
    except Exception as e:
        log_event("pipeline.run", err=e, ms=_elapsed_ms(started))
        raise
    else:
        log_event(
            "pipeline.run.end",
            ms=_elapsed_ms(started),
            statuses={node_id: result.status.value for node_id, result in response.nodes.items()},
        )
        return response
    finally:
        reset_log_context(token)


def _elapsed_ms(started: float) -> int:
    return round((time.perf_counter() - started) * 1000)


def _to_node_result(result: NodeResult) -> NodeRunResult:
    error = NodeError(code=result.error_code) if result.error_code is not None else None
    if result.status != NodeStatus.OK:
        return NodeRunResult(status=result.status, error=error)
    if isinstance(result.output, FrameData):
        return NodeRunResult(status=result.status, output=_video_output(result.output))
    if isinstance(result.output, TrackedFrame):
        return NodeRunResult(status=result.status, output=_tracker_output(result.output))
    assert isinstance(result.output, list)
    return NodeRunResult(status=result.status, output=_detector_output(result.output))


def _video_output(frame: FrameData) -> VideoInputOutput:
    preview = make_preview(frame.rgb)
    return VideoInputOutput(
        image=PreviewImage(
            jpeg_base64=preview.jpeg_base64, width=preview.width, height=preview.height
        ),
        source=SourceInfo(
            width=frame.width, height=frame.height, frame_count=frame.frame_count, fps=frame.fps
        ),
    )


def _detector_output(detections: list[Detection]) -> PersonDetectorOutput:
    return PersonDetectorOutput(
        detections=[
            DetectionItem(box=detection.box, confidence=detection.confidence)
            for detection in detections
        ]
    )


def _tracker_output(tracked: TrackedFrame) -> TrackerOutput:
    return TrackerOutput(
        tracks=[
            TrackItem(box=track.box, track_id=track.track_id, confidence=track.confidence)
            for track in tracked.tracks
        ]
    )
