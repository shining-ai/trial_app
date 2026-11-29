"""動画の公開関数（features/videos/service.py）と `GET /api/videos` の単体テスト。

`VIDEO_NODE_DATA_DIR` は一時ディレクトリ。PyAV の読み込み（`read_video_frame`）だけを差し替える。
"""

from pathlib import Path

import numpy as np
import pytest
from fastapi.testclient import TestClient

from video_node.features.videos import service
from video_node.features.videos.frame_index import FrameOutOfRangeError
from video_node.features.videos.video_files import VideoNotFoundError
from video_node.features.videos.video_reader import VideoFrame
from video_node.main import create_app


@pytest.fixture
def videos_dir(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setenv("VIDEO_NODE_DATA_DIR", str(tmp_path))
    directory = tmp_path / "videos"
    directory.mkdir()
    return directory


def _populate(videos_dir: Path) -> None:
    (videos_dir / "b.MP4").write_bytes(b"x")
    (videos_dir / "a.mp4").write_bytes(b"x")
    (videos_dir / "notes.txt").write_bytes(b"x")
    (videos_dir / ".mp4").write_bytes(b"x")
    (videos_dir / "dir.mp4").mkdir()
    (videos_dir / "sub").mkdir()
    (videos_dir / "sub" / "c.mp4").write_bytes(b"x")
    (videos_dir / "link.mp4").symlink_to(videos_dir / "a.mp4")


def test_一覧は直下の対象ファイルだけを名前順で返す(videos_dir: Path) -> None:
    _populate(videos_dir)

    assert service.list_videos() == ["a.mp4", "b.MP4"]


def test_videosディレクトリが無ければ空の一覧を返す(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("VIDEO_NODE_DATA_DIR", str(tmp_path))

    assert service.list_videos() == []


def test_GETの動画一覧はnameの配列で返る(videos_dir: Path) -> None:
    _populate(videos_dir)

    response = TestClient(create_app()).get("/api/videos")

    assert response.status_code == 200
    assert response.json() == {"videos": [{"name": "a.mp4"}, {"name": "b.MP4"}]}


def test_GETの動画一覧は動画が無ければ空になる(videos_dir: Path) -> None:
    response = TestClient(create_app()).get("/api/videos")

    assert response.status_code == 200
    assert response.json() == {"videos": []}


def test_照合した名前のパスで読み込みを呼ぶ(
    videos_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _populate(videos_dir)
    calls: list[tuple[Path, int]] = []
    frame = VideoFrame(
        rgb=np.zeros((2, 2, 3), dtype=np.uint8), width=2, height=2, frame_count=3, fps=1.0
    )

    def fake_read(path: Path, index: int) -> VideoFrame:
        calls.append((path, index))
        return frame

    monkeypatch.setattr(service, "read_video_frame", fake_read)

    assert service.read_frame("b.MP4", 2) is frame
    assert calls == [(videos_dir / "b.MP4", 2)]


@pytest.mark.parametrize("name", ["link.mp4", "dir.mp4", "sub/c.mp4", "../a.mp4", "A.mp4"])
def test_一覧に無い名前はVideoNotFoundErrorで読み込みを呼ばない(
    name: str, videos_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _populate(videos_dir)
    calls: list[Path] = []
    monkeypatch.setattr(service, "read_video_frame", lambda path, index: calls.append(path))

    with pytest.raises(VideoNotFoundError):
        service.read_frame(name, 0)

    assert calls == []


def test_範囲外の番号はFrameOutOfRangeErrorがそのまま伝わる(
    videos_dir: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _populate(videos_dir)

    def fake_read(path: Path, index: int) -> VideoFrame:
        raise FrameOutOfRangeError("out of range")

    monkeypatch.setattr(service, "read_video_frame", fake_read)

    with pytest.raises(FrameOutOfRangeError):
        service.read_frame("a.mp4", 99)
