"""動画ファイルの一覧と名前の解決（features/videos/video_files.py）の単体テスト。"""

import pytest

from video_node.features.videos.video_files import (
    VideoNotFoundError,
    resolve_video_name,
    select_video_names,
)


def test_対象拡張子のファイルだけを大文字小文字を無視した名前順で返す() -> None:
    names = ["e.avi", "a.mp4", "D.MKV", "b.MOV", "x.mp4.txt", ".mp4", "mp4", "f.webm"]

    assert select_video_names(names) == ["a.mp4", "b.MOV", "D.MKV", "e.avi"]


def test_一覧が空なら空の一覧を返す() -> None:
    assert select_video_names([]) == []


@pytest.mark.parametrize(
    "requested",
    ["../a.mp4", "/data/videos/a.mp4", "sub/a.mp4", "a.mp4/", "a.mp4\u0000", "A.mp4"],
)
def test_パス区切りや大文字違いの要求名は一覧に完全一致しないので動画が見つからない扱いにする(
    requested: str,
) -> None:
    with pytest.raises(VideoNotFoundError) as excinfo:
        resolve_video_name(requested, ["a.mp4"])

    assert excinfo.value.code == "video_not_found"


def test_一覧に完全一致する名前はそのまま返す() -> None:
    assert resolve_video_name("a.mp4", ["a.mp4"]) == "a.mp4"
