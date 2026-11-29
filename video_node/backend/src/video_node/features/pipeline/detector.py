"""人物検出（YOLO11m）の読み込みと推論。GPU とモデルの重みに触れる I/O 層。

`ultralytics` と `torch` は import に時間がかかり数 GB あるため、関数の中で読む。
これにより単体テストと `import video_node.main` が torch を読み込まない（architecture.md）。
GPU が無いときは CPU で動かさず `gpu_unavailable` にする（重みも取りに行かない）。
重みが無ければ ultralytics が `VIDEO_NODE_MODEL_PATH` へ自動ダウンロードする（ADR-0002）。
"""

import threading
import time
from pathlib import Path
from typing import Any

import numpy as np

from video_node.features.analysis.detections import Detection
from video_node.lib.config import get_model_path
from video_node.lib.errors import DomainError
from video_node.lib.logging import log_event

# COCO の person クラス
PERSON_CLASS_ID = 0
# ultralytics の NMS は `conf > conf_thres` で絞る。しきい値ちょうどの検出を落とさないよう少し下げる
# （最終的な判定は detections.filter_by_threshold の `>=`）
CONF_MARGIN = 0.001
CUDA_DEVICE = 0


class GpuUnavailableError(DomainError):
    """CUDA の GPU が使えない。"""

    code = "gpu_unavailable"


class ModelUnavailableError(DomainError):
    """モデルの重みを読み込めない（ダウンロード失敗・壊れた重みなど）。"""

    code = "model_unavailable"


class InferenceFailedError(DomainError):
    """推論が例外で失敗した。"""

    code = "inference_failed"


_model: Any = None
# 読み込みを 1 回にする。失敗は覚えず、次の呼び出しで再試行する
_load_lock = threading.Lock()
# GPU の呼び出しを直列化する
_infer_lock = threading.Lock()


def get_detector():
    """FastAPI の依存。テストでは `app.dependency_overrides` で差し替える。"""
    return detect_persons


def detect_persons(rgb: np.ndarray, min_threshold: float) -> list[Detection]:
    """RGB のフレームから人物を検出する。

    min_threshold は呼び出し側が必要とするしきい値の最小値。この値以上の検出をすべて返し、
    ノードごとの絞り込みは呼び出し側が行う。box は入力フレームの座標。
    """
    model = _get_model()
    # ultralytics は ndarray を BGR（OpenCV 流儀）として扱うため、RGB のチャンネルを入れ替える
    bgr = np.ascontiguousarray(rgb[:, :, ::-1])
    conf = max(0.0, min_threshold - CONF_MARGIN)
    try:
        with _infer_lock:
            results = model.predict(
                bgr, conf=conf, classes=[PERSON_CLASS_ID], device=CUDA_DEVICE, verbose=False
            )
            boxes = results[0].boxes
            xyxy = boxes.xyxy.cpu().tolist()
            confidences = boxes.conf.cpu().tolist()
    except Exception as e:
        log_event("detector.predict", err=e)
        raise InferenceFailedError("person detection failed") from e
    return [
        Detection(box=(box[0], box[1], box[2], box[3]), confidence=confidence)
        for box, confidence in zip(xyxy, confidences, strict=True)
    ]


def _get_model() -> Any:
    """読み込み済みのモデルを返す。未読み込みなら GPU を確認してから 1 回だけ読み込む。"""
    global _model
    with _load_lock:
        if _model is not None:
            return _model
        try:
            cuda = _cuda_available()
        except Exception as e:
            # torch の import 失敗（共有ライブラリ不足など）も GPU 不可として扱う
            log_event("detector.load", err=e)
            raise GpuUnavailableError("cannot import torch") from e
        if not cuda:
            error = GpuUnavailableError("CUDA is not available")
            log_event("detector.load", err=error)
            raise error
        try:
            path = get_model_path()
        except Exception as e:  # 設定の不足は run 全体の 500 にせず、検出ノードの失敗にとどめる
            log_event("detector.load", err=e)
            raise ModelUnavailableError("model path is not configured") from e
        started = time.perf_counter()
        try:
            model = _create_model(path)
        except Exception as e:
            log_event("detector.load", err=e, path=str(path))
            raise ModelUnavailableError(f"cannot load model: {path.name}") from e
        _model = model
        log_event("detector.load", ms=round((time.perf_counter() - started) * 1000), path=str(path))
        return _model


def _cuda_available() -> bool:
    """CUDA が使えるか。torch の import をここに閉じ込める。"""
    import torch

    return torch.cuda.is_available()


def _create_model(path: Path) -> Any:
    """YOLO のモデルを作る。重みが無ければ ultralytics が path へダウンロードする。"""
    from ultralytics import YOLO
    from ultralytics.utils import SETTINGS

    # 利用状況の送信（sync）を無効にする
    SETTINGS.update({"sync": False})
    return YOLO(str(path))
