"""解析の結果をファイル（`<保存先>/<動画名>.json`）に保存し、読み込む（I/O 層）。

形式: `{"formatVersion": 1, "video": {"name", "size", "mtimeNs"},
"range": {"start", "end"}, "minConfidence": 0.05,
"frames": [[[x1, y1, x2, y2, confidence], ...], ...]}`。frames[i] はフレーム start + i。
書き込みは同じディレクトリの一時ファイルに書いてから `os.replace` で置き換える
（途中で止まっても壊れたファイルを残さない）。
読めない・形が違う・版が違う・シンボリックリンクのファイルは無いものとして扱い、
`err` 付きで 1 回だけ記録する。
読み込みの結果は（パス・大きさ・更新日時）をキーに LRU で持つ。毎回 stat を見るので、
手で消せば次から無いものになる。
受け取る名前は service が動画の一覧と照合済みのものだけだが、パスを作る前にもう一度確かめる。
"""

import json
import os
import stat
import threading
import uuid
from collections import OrderedDict
from dataclasses import dataclass
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StrictInt, StrictStr, ValidationError
from pydantic.alias_generators import to_camel

from video_node.features.analysis.constants import MIN_SAVED_CONFIDENCE
from video_node.features.analysis.detections import Detection
from video_node.lib.logging import log_event

FORMAT_VERSION = 1
CACHE_MAX_ENTRIES = 4

_Finite = Annotated[float, Field(allow_inf_nan=False)]
_Count = Annotated[int, Field(strict=True, ge=0)]


@dataclass(frozen=True)
class SavedAnalysis:
    """保存済みの解析の結果。frames[i] はフレーム start + i の検出。

    size・mtime_ns は解析したときの動画の署名。
    """

    video_name: str
    size: int
    mtime_ns: int
    start: int
    end: int
    frames: list[list[Detection]]


class _FileModel(BaseModel):
    model_config = ConfigDict(alias_generator=to_camel, populate_by_name=True, extra="forbid")


class _FileVideo(_FileModel):
    name: StrictStr
    size: StrictInt
    mtime_ns: StrictInt


class _FileRange(_FileModel):
    start: _Count
    end: _Count


class _File(_FileModel):
    format_version: Literal[1]
    video: _FileVideo
    range: _FileRange
    min_confidence: _Finite
    frames: list[list[tuple[_Finite, _Finite, _Finite, _Finite, _Finite]]]


class InvalidSavedFileError(ValueError):
    """保存ファイルの中身が形式に合わない（範囲と frames の長さ・ファイル名と動画名の食い違い）。"""


# 保存ファイルの識別（パス・大きさ・更新日時）。読み込みの LRU のキーで、追跡の記憶のキーにも使う
StoreKey = tuple[str, int, int]


class AnalysisStore:
    """1 つの保存先ディレクトリの読み書き。読み込みのキャッシュはインスタンスごと。"""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self._cache: OrderedDict[StoreKey, SavedAnalysis | None] = OrderedDict()
        self._lock = threading.Lock()

    def save(self, analysis: SavedAnalysis) -> None:
        """結果を書き込み、同じ動画の前の結果を置き換える。"""
        path = self._path(analysis.video_name)
        temporary = self.directory / f".{analysis.video_name}.json.tmp-{uuid.uuid4().hex}"
        payload = {
            "formatVersion": FORMAT_VERSION,
            "video": {
                "name": analysis.video_name,
                "size": analysis.size,
                "mtimeNs": analysis.mtime_ns,
            },
            "range": {"start": analysis.start, "end": analysis.end},
            "minConfidence": MIN_SAVED_CONFIDENCE,
            "frames": [
                [[*detection.box, detection.confidence] for detection in detections]
                for detections in analysis.frames
            ],
        }
        try:
            self.directory.mkdir(parents=True, exist_ok=True)
            temporary.write_text(json.dumps(payload, allow_nan=False), encoding="utf-8")
            os.replace(temporary, path)
        except (OSError, ValueError) as e:
            log_event("analysis.store.save", err=e, video=analysis.video_name)
            temporary.unlink(missing_ok=True)
            raise

    def load(self, name: str) -> SavedAnalysis | None:
        """保存済みの結果を返す。無い・読めない・形が違う・保存先に置けない名前のときは None。"""
        loaded = self.load_with_key(name)
        return loaded[0] if loaded is not None else None

    def load_with_key(self, name: str) -> tuple[SavedAnalysis, StoreKey] | None:
        """保存済みの結果と、その保存ファイルの識別を返す。無いときは `load` と同じく None。

        同じ範囲を解析し直して保存が置き換われば、識別も変わる。
        """
        try:
            path = self._path(name)
        except ValueError as e:
            # 動画の一覧には載るが保存ファイルの名前にできない（`\` を含むなど）。未解析として扱う
            log_event("analysis.store.load", err=e, video=name)
            return None
        try:
            info = path.lstat()
        except FileNotFoundError:
            return None
        except OSError as e:
            log_event("analysis.store.load", err=e, video=name)
            return None
        key: StoreKey = (str(path), info.st_size, info.st_mtime_ns)
        with self._lock:
            if key in self._cache:
                self._cache.move_to_end(key)
                cached = self._cache[key]
                return (cached, key) if cached is not None else None
        analysis = self._read(path, name, is_symlink=stat.S_ISLNK(info.st_mode))
        with self._lock:
            self._cache[key] = analysis
            while len(self._cache) > CACHE_MAX_ENTRIES:
                self._cache.popitem(last=False)
        return (analysis, key) if analysis is not None else None

    def _read(self, path: Path, name: str, *, is_symlink: bool) -> SavedAnalysis | None:
        try:
            if is_symlink:
                raise InvalidSavedFileError(f"symbolic link is not allowed: {path.name}")
            parsed = _File.model_validate_json(path.read_bytes())
            if parsed.video.name != name:
                raise InvalidSavedFileError(f"video name mismatch: {parsed.video.name}")
            if parsed.range.start > parsed.range.end or len(parsed.frames) != (
                parsed.range.end - parsed.range.start + 1
            ):
                raise InvalidSavedFileError("frames do not match the range")
        except (OSError, ValidationError, InvalidSavedFileError) as e:
            # 無いものとして扱う（未解析）。解析し直せば上書きで直る。記録はキャッシュで 1 回だけ
            log_event("analysis.store.load", err=e, video=name)
            return None
        return SavedAnalysis(
            video_name=name,
            size=parsed.video.size,
            mtime_ns=parsed.video.mtime_ns,
            start=parsed.range.start,
            end=parsed.range.end,
            frames=[
                [Detection(box=(x1, y1, x2, y2), confidence=c) for x1, y1, x2, y2, c in detections]
                for detections in parsed.frames
            ],
        )

    def _path(self, name: str) -> Path:
        """名前から保存ファイルのパスを作る。保存先の外を指しうる名前は拒む（二重の守り）。"""
        if name in ("", ".", "..") or any(char in name for char in ("/", "\\", "\0")):
            raise ValueError(f"invalid video name for the store: {name!r}")
        path = self.directory / f"{name}.json"
        if path.resolve().parent != self.directory.resolve():
            raise ValueError(f"invalid video name for the store: {name!r}")
        return path
