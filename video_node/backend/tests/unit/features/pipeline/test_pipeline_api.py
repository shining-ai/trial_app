"""パイプラインの API（`GET /api/node-types`・`POST /api/pipeline/run`）の単体テスト。

TestClient を使い、差し替えるのは依存の `read_frame` と解析済みの検出の引き出し（lookup）と、
追跡の結果の引き出し（追跡ノードを含まないので呼ばれないことを確かめる偽物）だけ。
動画名の照合を確かめるテストでは `read_frame` は本物（videos service）を使い、
その先の PyAV の読み込み（`read_video_frame`）だけを差し替える。
期待値はプラン 01 の 3 章 API と 5 章 API の項目（検出の引き出しはプラン 02 の 3 章）。
"""

import base64
import io
import json
import re
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from video_node.features.analysis.dependencies import get_lookup
from video_node.features.analysis.detections import Detection
from video_node.features.pipeline.controller import get_read_frame
from video_node.features.pipeline.execution import FrameData
from video_node.features.tracking.dependencies import get_track_frame
from video_node.features.videos import service as videos_service
from video_node.features.videos.frame_index import FrameOutOfRangeError
from video_node.features.videos.video_reader import VideoFrame
from video_node.main import create_app


class FakeReadFrame:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def __call__(self, name: str, index: int) -> FrameData:
        self.calls.append((name, index))
        if self.error is not None:
            raise self.error
        return FrameData(
            rgb=np.full((720, 1280, 3), 128, dtype=np.uint8),
            width=1280,
            height=720,
            frame_count=300,
            fps=30.0,
        )


class FakeLookup:
    """解析済みの検出の引き出しの差し替え。呼び出し（動画名・フレーム番号）を記録する。"""

    def __init__(
        self, detections: list[Detection] | str | None = None, error: Exception | None = None
    ):
        self.detections = detections if detections is not None else []
        self.error = error
        self.calls: list[tuple[str, int]] = []

    def __call__(self, video: str, frame_index: int) -> list[Detection] | str:
        self.calls.append((video, frame_index))
        if self.error is not None:
            raise self.error
        if isinstance(self.detections, str):
            return self.detections
        return list(self.detections)


def _not_tracked(video: str, frame_index: int, threshold: float) -> list[Any]:
    raise AssertionError("track_frame must not be called in a graph without a tracker")


def _client(
    read_frame: FakeReadFrame | None = None, detect: FakeLookup | None = None
) -> TestClient:
    app = create_app()
    if read_frame is not None:
        app.dependency_overrides[get_read_frame] = lambda: read_frame
    if detect is not None:
        app.dependency_overrides[get_lookup] = lambda: detect
    app.dependency_overrides[get_track_frame] = lambda: _not_tracked
    return TestClient(app, raise_server_exceptions=False)


def _video(video: str | None = "a.mp4", node_id: str = "v") -> dict[str, Any]:
    return {"id": node_id, "type": "video_input", "params": {"video": video}}


def _detector(threshold: Any = 0.5, node_id: str = "d") -> dict[str, Any]:
    return {"id": node_id, "type": "person_detector", "params": {"threshold": threshold}}


def _edge() -> dict[str, str]:
    return {"source": "v", "sourcePort": "image", "target": "d", "targetPort": "image"}


def _body(frame_index: Any = 5, nodes: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    graph = {"nodes": nodes if nodes is not None else [_video(), _detector()], "edges": [_edge()]}
    body: dict[str, Any] = {"graph": graph}
    if frame_index is not None:
        body["frameIndex"] = frame_index
    return body


def test_ノード種別の定義がプランの値で返る() -> None:
    response = _client().get("/api/node-types")

    assert response.status_code == 200
    by_type = {item["type"]: item for item in response.json()}
    assert set(by_type) == {"video_input", "person_detector", "tracker"}

    video = by_type["video_input"]
    assert video["label"] == "動画入力"
    assert video["maxInstances"] == 1
    assert video["inputs"] == []
    assert video["outputs"] == [{"id": "image", "dataType": "image"}]
    assert video["params"] == [{"id": "video", "kind": "video"}]

    detector = by_type["person_detector"]
    assert detector["label"] == "人物検出"
    assert detector["maxInstances"] is None
    assert detector["inputs"] == [{"id": "image", "dataType": "image", "maxConnections": 1}]
    assert detector["outputs"] == [{"id": "detections", "dataType": "detections"}]
    assert detector["params"] == [
        {
            "id": "threshold",
            "kind": "number",
            "min": 0.05,
            "max": 1.0,
            "step": 0.05,
            "default": 0.5,
        }
    ]


def test_正常な実行は200で状態と元座標の枠と縮小した画像を返す() -> None:
    read_frame = FakeReadFrame()
    detect = FakeLookup([Detection(box=(10.0, 20.0, 1110.0, 620.0), confidence=0.875)])

    response = _client(read_frame, detect).post("/api/pipeline/run", json=_body(frame_index=5))

    assert response.status_code == 200
    body = response.json()
    assert re.fullmatch(r"[0-9a-f]{32}", body["runId"])
    assert read_frame.calls == [("a.mp4", 5)]
    assert detect.calls == [("a.mp4", 5)]

    video = body["nodes"]["v"]
    assert video["status"] == "ok"
    assert "error" not in video
    assert video["output"]["source"] == {
        "width": 1280,
        "height": 720,
        "frameCount": 300,
        "fps": 30.0,
    }
    image = video["output"]["image"]
    assert (image["width"], image["height"]) == (640, 360)
    decoded = Image.open(io.BytesIO(base64.b64decode(image["jpegBase64"])))
    assert decoded.format == "JPEG"
    assert decoded.size == (640, 360)

    person = body["nodes"]["d"]
    assert person["status"] == "ok"
    assert person["output"] == {
        "detections": [{"box": [10.0, 20.0, 1110.0, 620.0], "confidence": 0.875}]
    }


def test_実行ごとに異なるrunIdを返す() -> None:
    client = _client(FakeReadFrame(), FakeLookup())

    first = client.post("/api/pipeline/run", json=_body()).json()["runId"]
    second = client.post("/api/pipeline/run", json=_body()).json()["runId"]

    assert first != second


def test_動画の読み込み失敗はノードのerrorになり検出ノードは上流エラーになる() -> None:
    read_frame = FakeReadFrame(error=FrameOutOfRangeError("out of range"))
    detect = FakeLookup()

    response = _client(read_frame, detect).post("/api/pipeline/run", json=_body(frame_index=300))

    assert response.status_code == 200
    nodes = response.json()["nodes"]
    assert nodes["v"] == {"status": "error", "error": {"code": "frame_out_of_range"}}
    assert nodes["d"] == {"status": "upstream_error"}
    assert detect.calls == []


def test_未解析のフレームでは検出ノードがnot_analyzedになり動画は成功する() -> None:
    detect = FakeLookup("not_analyzed")

    response = _client(FakeReadFrame(), detect).post("/api/pipeline/run", json=_body())

    nodes = response.json()["nodes"]
    assert nodes["v"]["status"] == "ok"
    assert nodes["d"] == {"status": "error", "error": {"code": "not_analyzed"}}


@pytest.mark.parametrize("name", ["../x.mp4", "sub/a.mp4", "/etc/passwd", "a.mp4/"])
def test_動画名に区切り文字があるとvideo_not_foundで読み込みに到達しない(
    name: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    videos_dir = tmp_path / "videos"
    (videos_dir / "sub").mkdir(parents=True)
    (videos_dir / "a.mp4").write_bytes(b"x")
    (videos_dir / "sub" / "a.mp4").write_bytes(b"x")
    (tmp_path / "x.mp4").write_bytes(b"x")
    monkeypatch.setenv("VIDEO_NODE_DATA_DIR", str(tmp_path))
    reached: list[Path] = []

    def spy(path: Path, index: int) -> VideoFrame:
        reached.append(path)
        raise AssertionError("reader must not be reached")

    monkeypatch.setattr(videos_service, "read_video_frame", spy)
    detect = FakeLookup()

    response = _client(detect=detect).post(
        "/api/pipeline/run", json=_body(nodes=[_video(name), _detector()])
    )

    assert response.status_code == 200
    nodes = response.json()["nodes"]
    assert nodes["v"] == {"status": "error", "error": {"code": "video_not_found"}}
    assert nodes["d"] == {"status": "upstream_error"}
    assert reached == []


def test_動画未選択はvideo_not_selectedになる() -> None:
    response = _client(FakeReadFrame(), FakeLookup()).post(
        "/api/pipeline/run", json=_body(nodes=[_video(None), _detector()])
    )

    assert response.json()["nodes"]["v"] == {
        "status": "error",
        "error": {"code": "video_not_selected"},
    }


def test_不正なグラフは400でcodeを返し読み込みも検出も呼ばれない() -> None:
    read_frame = FakeReadFrame()
    detect = FakeLookup()
    nodes = [_video(node_id="v"), _video(node_id="v2"), _detector()]

    response = _client(read_frame, detect).post("/api/pipeline/run", json=_body(nodes=nodes))

    assert response.status_code == 400
    assert response.json() == {"errors": [{"code": "too_many_instances", "nodeId": "v2"}]}
    assert read_frame.calls == []
    assert detect.calls == []


def test_刻みに合わないしきい値は400のparam_step_mismatchになる() -> None:
    response = _client(FakeReadFrame(), FakeLookup()).post(
        "/api/pipeline/run", json=_body(nodes=[_video(), _detector(threshold=0.33)])
    )

    assert response.status_code == 400
    assert response.json() == {"errors": [{"code": "param_step_mismatch", "nodeId": "d"}]}


@pytest.mark.parametrize("frame_index", [-1, 1.5, "5", True])
def test_frameIndexが非負の整数でなければ422になる(frame_index: Any) -> None:
    read_frame = FakeReadFrame()

    response = _client(read_frame, FakeLookup()).post(
        "/api/pipeline/run", json=_body(frame_index=frame_index)
    )

    assert response.status_code == 422
    assert read_frame.calls == []


def test_frameIndexが無ければ422になる() -> None:
    response = _client(FakeReadFrame(), FakeLookup()).post(
        "/api/pipeline/run", json=_body(frame_index=None)
    )

    assert response.status_code == 422


def test_しきい値が文字列なら422になる() -> None:
    response = _client(FakeReadFrame(), FakeLookup()).post(
        "/api/pipeline/run", json=_body(nodes=[_video(), _detector(threshold="0.5")])
    )

    assert response.status_code == 422


def test_しきい値がNaNなら422になる() -> None:
    body = json.dumps(_body(nodes=[_video(), _detector(threshold=float("nan"))]))
    assert "NaN" in body

    response = _client(FakeReadFrame(), FakeLookup()).post(
        "/api/pipeline/run", content=body, headers={"Content-Type": "application/json"}
    )

    assert response.status_code == 422
    locs = [item["loc"] for item in response.json()["detail"]]
    assert ["body", "graph", "nodes", 1] in locs
    assert "input" not in response.text


def test_予期しない例外は500になりrunId付きでerrを記録する(
    capsys: pytest.CaptureFixture[str],
) -> None:
    detect = FakeLookup(error=RuntimeError("boom"))

    response = _client(FakeReadFrame(), detect).post("/api/pipeline/run", json=_body())

    assert response.status_code == 500
    records = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line]
    failures = [r for r in records if r.get("name") == "pipeline.run" and "err" in r]
    assert len(failures) == 1
    assert failures[0]["err"]["name"] == "RuntimeError"
    assert failures[0]["err"]["message"] == "boom"
    assert failures[0]["level"] == "error"
    assert re.fullmatch(r"[0-9a-f]{32}", failures[0]["runId"])


def test_実行の開始と終了をinfoで記録しグラフと画像は載せない(
    capsys: pytest.CaptureFixture[str],
) -> None:
    response = _client(FakeReadFrame(), FakeLookup()).post("/api/pipeline/run", json=_body())

    run_id = response.json()["runId"]
    output = capsys.readouterr().out
    records = [json.loads(line) for line in output.splitlines() if line]
    names = [r["name"] for r in records if r.get("runId") == run_id]
    assert names == ["pipeline.run.start", "pipeline.run.end"]
    end = next(r for r in records if r["name"] == "pipeline.run.end")
    assert end["level"] == "info"
    assert isinstance(end["ms"], (int, float))
    assert "jpegBase64" not in output
