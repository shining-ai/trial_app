"""動画の公開関数。pipeline と analysis はここの関数だけを使う（architecture.md の境界）。

`data/videos/` 直下の通常ファイルだけを動画として扱う。
ディレクトリ・シンボリックリンク・サブディレクトリの中は対象外。
要求された名前は一覧に照合してからパスを作る（パストラバーサルを防ぐ）。
"""

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from video_node.features.videos.video_files import resolve_video_name, select_video_names
from video_node.features.videos.video_reader import (
    VideoFrame,
    describe_video_file,
    iter_video_frames,
    read_video_frame,
)
from video_node.lib.config import get_data_dir


@dataclass(frozen=True)
class VideoDescription:
    """照合済みの動画名と、総フレーム数・ファイルの署名（大きさ・更新日時）。"""

    name: str
    frame_count: int
    size: int
    mtime_ns: int


def list_videos() -> list[str]:
    """動画の名前を、大文字小文字を無視した名前順で返す。"""
    directory = _videos_dir()
    if not directory.is_dir():
        return []
    names = [
        entry.name for entry in directory.iterdir() if entry.is_file() and not entry.is_symlink()
    ]
    return select_video_names(names)


def read_frame(name: str, index: int) -> VideoFrame:
    """名前の動画のフレーム番号 index を読む。一覧に無い名前は VideoNotFoundError。"""
    resolved = resolve_video_name(name, list_videos())
    return read_video_frame(_videos_dir() / resolved, index)


def describe_video(name: str) -> VideoDescription:
    """名前の動画の総フレーム数と署名を返す。一覧に無い名前は VideoNotFoundError。"""
    resolved = resolve_video_name(name, list_videos())
    frame_count, size, mtime_ns = describe_video_file(_videos_dir() / resolved)
    return VideoDescription(name=resolved, frame_count=frame_count, size=size, mtime_ns=mtime_ns)


def iter_frames(name: str, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
    """名前の動画のフレーム start〜end を番号どおりに返す。一覧に無い名前は VideoNotFoundError。"""
    resolved = resolve_video_name(name, list_videos())
    return iter_video_frames(_videos_dir() / resolved, start, end)


def _videos_dir() -> Path:
    return get_data_dir() / "videos"
