"""人物検出器（features/pipeline/detector.py）の単体テスト。

差し替えるのは外部ライブラリの境界だけ: `sys.modules` に偽の `torch`（`cuda.is_available`）・
`ultralytics`（`YOLO`）・`ultralytics.utils`（`SETTINGS`）を入れる。本物の torch と ultralytics は
読み込まない。detector 自身の関数は差し替えない。
期待値はプラン 01 の 3 章 detector と 5 章 detector の項目。
"""

import subprocess
import sys
import types
from collections.abc import Callable
from typing import Any

import numpy as np
import pytest

from video_node.features.pipeline import detector
from video_node.features.pipeline.detections import Detection
from video_node.features.pipeline.detector import (
    GpuUnavailableError,
    InferenceFailedError,
    ModelUnavailableError,
    detect_persons,
)


class _Tensor:
    """`.cpu().tolist()` だけを持つ、テンソルの代わりの値。"""

    def __init__(self, values: list[Any]) -> None:
        self._values = values

    def cpu(self) -> "_Tensor":
        return self

    def tolist(self) -> list[Any]:
        return self._values


class _Boxes:
    def __init__(self, xyxy: list[list[float]], conf: list[float]) -> None:
        self.xyxy = _Tensor(xyxy)
        self.conf = _Tensor(conf)


class _Result:
    def __init__(self, boxes: _Boxes) -> None:
        self.boxes = boxes


class FakeModel:
    """predict の引数を記録し、決まった結果か例外を返す。"""

    def __init__(
        self,
        xyxy: list[list[float]] | None = None,
        conf: list[float] | None = None,
        error: Exception | None = None,
    ) -> None:
        self.result = _Result(_Boxes(xyxy or [], conf or []))
        self.error = error
        self.calls: list[tuple[np.ndarray, dict[str, Any]]] = []

    def predict(self, source: np.ndarray, **kwargs: Any) -> list[_Result]:
        self.calls.append((source, kwargs))
        if self.error is not None:
            raise self.error
        return [self.result]


class FakeLibs:
    """偽の torch / ultralytics。呼ばれた順を events に記録する。"""

    def __init__(self) -> None:
        self.cuda = True
        self.create: Callable[[str], Any] = lambda path: FakeModel()
        self.events: list[tuple[str, Any]] = []

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        torch = types.ModuleType("torch")
        torch.cuda = types.SimpleNamespace(is_available=lambda: self.cuda)  # type: ignore[attr-defined]

        def yolo(path: str) -> Any:
            self.events.append(("YOLO", path))
            return self.create(path)

        ultralytics = types.ModuleType("ultralytics")
        ultralytics.YOLO = yolo  # type: ignore[attr-defined]
        utils = types.ModuleType("ultralytics.utils")
        utils.SETTINGS = types.SimpleNamespace(  # type: ignore[attr-defined]
            update=lambda values: self.events.append(("SETTINGS.update", values))
        )
        monkeypatch.setitem(sys.modules, "torch", torch)
        monkeypatch.setitem(sys.modules, "ultralytics", ultralytics)
        monkeypatch.setitem(sys.modules, "ultralytics.utils", utils)

    def yolo_paths(self) -> list[Any]:
        return [value for name, value in self.events if name == "YOLO"]


@pytest.fixture
def libs(monkeypatch: pytest.MonkeyPatch, tmp_path: Any) -> FakeLibs:
    """テスト間で読み込み済みのモデルを持ち越さず、重みのパスを一時ディレクトリにする。"""
    monkeypatch.setattr(detector, "_model", None)
    monkeypatch.setenv("VIDEO_NODE_MODEL_PATH", str(tmp_path / "model.pt"))
    fake = FakeLibs()
    fake.install(monkeypatch)
    return fake


def _frame() -> np.ndarray:
    frame = np.zeros((4, 6, 3), dtype=np.uint8)
    frame[:, :, 0] = 10  # R
    frame[:, :, 2] = 30  # B
    return frame


def test_CUDAが使えないときはGpuUnavailableErrorで設定も変えずモデルを作らない(
    libs: FakeLibs,
) -> None:
    libs.cuda = False

    with pytest.raises(GpuUnavailableError) as raised:
        detect_persons(_frame(), 0.5)

    assert raised.value.code == "gpu_unavailable"
    assert libs.events == []


def test_torchを読み込めないときはGpuUnavailableErrorになり500にしない(
    libs: FakeLibs, monkeypatch: pytest.MonkeyPatch
) -> None:
    # sys.modules の値が None だと import は ImportError になる（共有ライブラリ不足などの代わり）
    monkeypatch.setitem(sys.modules, "torch", None)

    with pytest.raises(GpuUnavailableError):
        detect_persons(_frame(), 0.5)

    assert libs.yolo_paths() == []


def test_重みのパスが未設定ならModelUnavailableErrorになりモデルを作らない(
    libs: FakeLibs, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("VIDEO_NODE_MODEL_PATH")

    with pytest.raises(ModelUnavailableError):
        detect_persons(_frame(), 0.5)

    assert libs.yolo_paths() == []


def test_利用状況の送信を無効にしてから設定のパスでYOLOを作る(
    libs: FakeLibs, tmp_path: Any
) -> None:
    detect_persons(_frame(), 0.5)

    assert libs.events == [
        ("SETTINGS.update", {"sync": False}),
        ("YOLO", str(tmp_path / "model.pt")),
    ]


def test_モデルの生成に失敗するとModelUnavailableErrorになり次の呼び出しで再試行する(
    libs: FakeLibs,
) -> None:
    model = FakeModel(xyxy=[[1.0, 2.0, 3.0, 4.0]], conf=[0.9])

    def create(path: str) -> FakeModel:
        if len(libs.yolo_paths()) == 1:
            raise RuntimeError("download failed")
        return model

    libs.create = create

    with pytest.raises(ModelUnavailableError) as raised:
        detect_persons(_frame(), 0.5)
    assert raised.value.code == "model_unavailable"
    assert isinstance(raised.value.__cause__, RuntimeError)

    result = detect_persons(_frame(), 0.5)

    assert len(libs.yolo_paths()) == 2
    assert len(result) == 1


def test_モデルは1回だけ読み込む(libs: FakeLibs, tmp_path: Any) -> None:
    detect_persons(_frame(), 0.5)
    detect_persons(_frame(), 0.5)

    assert libs.yolo_paths() == [str(tmp_path / "model.pt")]


def test_最小しきい値より少し低いconfで人物クラスだけをGPU0で推論する(libs: FakeLibs) -> None:
    model = FakeModel()
    libs.create = lambda path: model
    frame = _frame()

    detect_persons(frame, 0.5)

    assert len(model.calls) == 1
    source, kwargs = model.calls[0]
    assert kwargs == {"conf": pytest.approx(0.499), "classes": [0], "device": 0, "verbose": False}
    # ultralytics は ndarray を BGR として扱うので、RGB のフレームはチャンネルを入れ替えて渡す
    assert np.array_equal(source, frame[:, :, ::-1])


def test_しきい値0のときconfは負にならず0になる(libs: FakeLibs) -> None:
    model = FakeModel()
    libs.create = lambda path: model

    detect_persons(_frame(), 0.0)

    assert model.calls[0][1]["conf"] == 0.0


def test_推論結果を枠と信頼度の検出の一覧に変換する(libs: FakeLibs) -> None:
    model = FakeModel(xyxy=[[10.0, 20.0, 110.0, 220.0], [0.5, 1.5, 2.5, 3.5]], conf=[0.875, 0.5])
    libs.create = lambda path: model

    result = detect_persons(_frame(), 0.5)

    assert result == [
        Detection(box=(10.0, 20.0, 110.0, 220.0), confidence=0.875),
        Detection(box=(0.5, 1.5, 2.5, 3.5), confidence=0.5),
    ]


def test_人物が0件なら空の一覧を返す(libs: FakeLibs) -> None:
    assert detect_persons(_frame(), 0.5) == []


def test_推論が例外を投げるとInferenceFailedErrorになる(libs: FakeLibs) -> None:
    model = FakeModel(error=RuntimeError("CUDA out of memory"))
    libs.create = lambda path: model

    with pytest.raises(InferenceFailedError) as raised:
        detect_persons(_frame(), 0.5)

    assert raised.value.code == "inference_failed"
    assert isinstance(raised.value.__cause__, RuntimeError)


def test_アプリを読み込んでもtorchとultralyticsは読み込まれない() -> None:
    # 別プロセスで確かめる（このプロセスには偽のモジュールが入りうる）
    code = (
        "import sys, video_node.main; "
        "print(sorted(m for m in ('torch', 'ultralytics') if m in sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], capture_output=True, text=True, check=True
    )

    assert result.stdout.strip() == "[]"
