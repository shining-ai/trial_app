"""動画ファイル名の選別と、要求された名前の解決。

名前は `data/videos/` 直下のファイル名だけを扱う。
パス区切りを含む要求は一覧に完全一致しないため弾かれる。
"""

from collections.abc import Iterable, Sequence

from video_node.lib.errors import DomainError

# 対象の動画拡張子（小文字・ドット無し）
VIDEO_EXTENSIONS: frozenset[str] = frozenset({"mp4", "mov", "avi", "mkv"})


class VideoNotFoundError(DomainError):
    """要求された動画が一覧に無い。"""

    code = "video_not_found"


def select_video_names(names: Iterable[str]) -> list[str]:
    """対象拡張子のファイル名だけを、大文字小文字を無視した名前順で返す。

    拡張子だけの名前（`.mp4`）と拡張子の無い名前（`mp4`）は除外する。
    """
    selected = []
    for name in names:
        stem, dot, extension = name.rpartition(".")
        if not dot or not stem:
            continue
        if extension.lower() in VIDEO_EXTENSIONS:
            selected.append(name)
    return sorted(selected, key=str.lower)


def resolve_video_name(name: str, available: Sequence[str]) -> str:
    """要求名が一覧に完全一致すればその名前を返し、無ければ例外にする。"""
    if name in available:
        return name
    raise VideoNotFoundError(f"video not found: {name!r}")
