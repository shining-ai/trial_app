"""動画ファイルから指定フレームを読む（PyAV。I/O 層）。

照合済みのパスだけを受け取る（名前の解決は service が `video_files` で済ませる）。
フレーム番号は PTS の表（`frame_index`）の位置で、シーク後に目的の PTS までデコードして正確に取る。
ただし AVI は PTS を持てない形式で、B フレームがあるとデコード後の PTS が崩れ、PTS で目的の
フレームを見分けられない（崩れは動画の途中からでも始まる）。AVI と、走査時に先頭をデコードして
PTS の食い違いを見つけた動画は、先頭から枚数を数えてデコードする
（確実だが、後ろのフレームほど遅い）。シークのやり直しが先頭まで尽きたときも数える方式に
切り替え、数えた枚目の PTS が表と一致するかを確かめる。
初回の PTS の走査結果は (パス, サイズ, 更新時刻) をキーに最大 `CACHE_MAX_ENTRIES` 件を LRU で持つ。
同じパスを別の動画で上書きするとサイズか更新時刻が変わり、別のキーになる。
PyAV の例外はここで `err` 付きで記録し、`VideoUnreadableError` として投げ直す
（logging.md ルール 3）。
"""

import threading
import time
from collections import OrderedDict
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

import av
import numpy as np

from video_node.features.videos.frame_index import build_frame_table, pts_for_frame
from video_node.lib.errors import DomainError
from video_node.lib.logging import log_event

CACHE_MAX_ENTRIES = 32
# 走査がこれを超えたら info で記録する（秒）
SLOW_SCAN_SECONDS = 1.0
# 走査時にデコードして PTS の表と照らし合わせる先頭のフレーム数
VERIFY_PREFIX_FRAMES = 32
# PTS を持てないため、常に先頭から数えて読むコンテナ（PyAV の container.format.name）
SEQUENTIAL_FORMATS = frozenset({"avi"})


class VideoUnreadableError(DomainError):
    """動画として開けない・デコードできない。"""

    code = "video_unreadable"


@dataclass(frozen=True, eq=False)
class VideoFrame:
    """読んだ 1 フレームと動画の情報。rgb は (height, width, 3) の uint8 配列。"""

    rgb: np.ndarray
    width: int
    height: int
    frame_count: int
    fps: float


@dataclass(frozen=True)
class _VideoInfo:
    """走査で得た動画の情報。pts_table はフレーム番号 → PTS の表。

    sequential が真なら PTS で目的のフレームを見分けられない動画で、先頭から数えてデコードする。
    """

    pts_table: list[int]
    fps: float
    sequential: bool


_CacheKey = tuple[str, int, int]

_cache: OrderedDict[_CacheKey, _VideoInfo] = OrderedDict()
_key_locks: dict[_CacheKey, threading.Lock] = {}
# _cache と _key_locks の変更を守る。走査中は持たない（走査はキー単位のロックで 1 回にする）
_cache_lock = threading.Lock()


def read_video_frame(path: Path, index: int) -> VideoFrame:
    """path の動画のフレーム番号 index を RGB で返す。範囲外は FrameOutOfRangeError。"""
    try:
        stat = path.stat()
        key: _CacheKey = (str(path), stat.st_size, stat.st_mtime_ns)
        with av.open(str(path)) as container:
            if not container.streams.video:
                raise VideoUnreadableError(f"no video stream: {path.name}")
            stream = container.streams.video[0]
            info = _get_info(key, container, stream)
            pts_for_frame(info.pts_table, index)  # 範囲外ならここで FrameOutOfRangeError
            if info.sequential:
                rgb = _decode_sequential(container, stream, index)
            else:
                rgb = _decode_at(container, stream, info.pts_table, index)
    except VideoUnreadableError as e:
        log_event("videos.readFrame", err=e, path=str(path), index=index)
        raise
    except (av.error.FFmpegError, OSError) as e:
        log_event("videos.readFrame", err=e, path=str(path), index=index)
        raise VideoUnreadableError(f"cannot read video: {path.name}") from e
    # 大きさはデコードした配列から取る（枠の座標はこの配列の座標。ヘッダーの値とずれうる）
    height, width = rgb.shape[:2]
    return VideoFrame(
        rgb=rgb,
        width=width,
        height=height,
        frame_count=len(info.pts_table),
        fps=info.fps,
    )


def describe_video_file(path: Path) -> tuple[int, int, int]:
    """path の動画の (総フレーム数, 大きさ, 更新日時 ns) を返す。走査はキャッシュを使う。"""
    try:
        stat = path.stat()
        key: _CacheKey = (str(path), stat.st_size, stat.st_mtime_ns)
        with _cache_lock:
            cached = _cache_get(key)
        if cached is None:
            with av.open(str(path)) as container:
                if not container.streams.video:
                    raise VideoUnreadableError(f"no video stream: {path.name}")
                cached = _get_info(key, container, container.streams.video[0])
    except VideoUnreadableError as e:
        log_event("videos.describe", err=e, path=str(path))
        raise
    except (av.error.FFmpegError, OSError) as e:
        log_event("videos.describe", err=e, path=str(path))
        raise VideoUnreadableError(f"cannot read video: {path.name}") from e
    return len(cached.pts_table), stat.st_size, stat.st_mtime_ns


def iter_video_frames(path: Path, start: int, end: int) -> Iterator[tuple[int, VideoFrame]]:
    """path の動画のフレーム start〜end を、番号どおりに 1 枚ずつ RGB で返す（一括解析用）。

    フレームごとにシークし直すと GOP の分のデコードが重なるため、start に着地した後は
    続けて順にデコードする。番号が飛んだら（目的のフレームが出なかったら）VideoUnreadableError。
    範囲外は FrameOutOfRangeError（返し始める前に出る）。
    """
    try:
        stat = path.stat()
        key: _CacheKey = (str(path), stat.st_size, stat.st_mtime_ns)
        with av.open(str(path)) as container:
            if not container.streams.video:
                raise VideoUnreadableError(f"no video stream: {path.name}")
            stream = container.streams.video[0]
            info = _get_info(key, container, stream)
            pts_for_frame(info.pts_table, start)
            pts_for_frame(info.pts_table, end)
            if start > end:
                return
            if info.sequential:
                decoded = _decode_sequential_range(container, stream, start, end)
            else:
                decoded = _decode_range(container, stream, info.pts_table, start, end)
            for index, rgb in decoded:
                height, width = rgb.shape[:2]
                yield (
                    index,
                    VideoFrame(
                        rgb=rgb,
                        width=width,
                        height=height,
                        frame_count=len(info.pts_table),
                        fps=info.fps,
                    ),
                )
    except VideoUnreadableError as e:
        log_event("videos.iterFrames", err=e, path=str(path), start=start, end=end)
        raise
    except (av.error.FFmpegError, OSError) as e:
        log_event("videos.iterFrames", err=e, path=str(path), start=start, end=end)
        raise VideoUnreadableError(f"cannot read video: {path.name}") from e


def _get_info(key: _CacheKey, container: av.container.InputContainer, stream) -> _VideoInfo:
    """キャッシュに無ければ走査して入れる。同じキーの走査はキー単位のロックで 1 回だけ。"""
    with _cache_lock:
        cached = _cache_get(key)
        if cached is not None:
            return cached
        key_lock = _key_locks.setdefault(key, threading.Lock())
    with key_lock:
        with _cache_lock:
            cached = _cache_get(key)
        if cached is not None:
            return cached
        try:
            info = _scan(container, stream, key)
        except BaseException:
            # 走査に失敗したキーはキャッシュに入らないので、ロックもここで捨てる
            with _cache_lock:
                _key_locks.pop(key, None)
            raise
        with _cache_lock:
            _cache[key] = info
            while len(_cache) > CACHE_MAX_ENTRIES:
                evicted, _ = _cache.popitem(last=False)
                _key_locks.pop(evicted, None)
        return info


def _cache_get(key: _CacheKey) -> _VideoInfo | None:
    """_cache_lock を持った状態で呼ぶ。ヒットしたら最近使った側へ寄せる。"""
    info = _cache.get(key)
    if info is not None:
        _cache.move_to_end(key)
    return info


def _scan(container: av.container.InputContainer, stream, key: _CacheKey) -> _VideoInfo:
    """全パケットの PTS を集めて表にし、先頭をデコードして表と食い違わないかを確かめる。"""
    started = time.perf_counter()
    packet_pts: list[int | None] = []
    decoded_pts: list[int | None] = []
    for packet in container.demux(stream):
        packet_pts.append(packet.pts)
        if len(decoded_pts) < VERIFY_PREFIX_FRAMES:
            decoded_pts.extend(frame.pts for frame in packet.decode())
    table = build_frame_table(packet_pts)
    prefix = decoded_pts[:VERIFY_PREFIX_FRAMES]
    sequential = container.format.name in SEQUENTIAL_FORMATS or prefix != table[: len(prefix)]
    elapsed = time.perf_counter() - started
    if elapsed > SLOW_SCAN_SECONDS or sequential:
        log_event(
            "videos.scan",
            ms=round(elapsed * 1000),
            path=key[0],
            frames=len(table),
            sequential=sequential,
        )
    rate = stream.average_rate
    return _VideoInfo(
        pts_table=table,
        fps=float(rate) if rate is not None else 0.0,
        sequential=sequential,
    )


def _decode_at(
    container: av.container.InputContainer, stream, pts_table: list[int], index: int
) -> np.ndarray:
    """シークして目的の PTS のフレームまでデコードし、そのフレームを RGB で返す。

    B フレームがあるとキーフレームのパケットが先頭の PTS より後ろに並び、バックワードのシークが
    「目的より後ろの I フレーム」に着地することがある。その場合、目的のフレーム（前の GOP を参照する
    B フレーム）は出力されず、目的より後ろのフレームが先に出る。これを検出したら、
    シーク先を表の上で 1・2・4… 枚ずつ手前へ広げてやり直す。
    """
    target_pts = pts_table[index]
    back = 0
    while True:
        seek_pts = pts_table[max(0, index - back)]
        container.seek(seek_pts, stream=stream, backward=True)
        for packet in container.demux(stream):
            for frame in packet.decode():
                if frame.pts is None or frame.pts < target_pts:
                    continue
                if frame.pts == target_pts:
                    return frame.to_ndarray(format="rgb24")
                break  # 目的のフレームが出力されずに通り過ぎた
            else:
                continue
            break
        if index - back <= 0:
            # 先頭からのシークでも出ない（コンテナのシークが PTS とずれる）。
            # 枚数を数える方式に切り替える
            return _decode_sequential(container, stream, index, expected_pts=target_pts)
        back = max(1, back * 2)


def _decode_sequential(
    container: av.container.InputContainer,
    stream,
    index: int,
    expected_pts: int | None = None,
) -> np.ndarray:
    """先頭から順にデコードし、index 枚目（0 始まり）のフレームを RGB で返す。

    expected_pts を渡したとき（PTS が当てになる動画から切り替えたとき）は、数えた枚目の PTS が
    表の値と一致するかを確かめ、違えば別のフレームを返さず VideoUnreadableError にする。
    """
    container.seek(0)
    for count, frame in enumerate(container.decode(stream)):
        if count == index:
            if expected_pts is not None and frame.pts != expected_pts:
                raise VideoUnreadableError(
                    f"frame {index} has pts {frame.pts}, expected {expected_pts}"
                )
            return frame.to_ndarray(format="rgb24")
    raise VideoUnreadableError(f"frame {index} could not be decoded")


def _decode_range(
    container: av.container.InputContainer, stream, pts_table: list[int], start: int, end: int
) -> Iterator[tuple[int, np.ndarray]]:
    """start に着地してから end まで順にデコードし、(番号, RGB) を返す。

    着地の前に目的より後ろのフレームが出たら（`_decode_at` と同じ B フレームの事情）、
    シーク先を表の上で手前へ広げてやり直す。先頭まで尽きたら枚数を数える方式に切り替える。
    着地した後に番号が飛んだら、別のフレームを返さず VideoUnreadableError にする。
    """
    index_by_pts = {pts: number for number, pts in enumerate(pts_table)}
    back = 0
    while True:
        container.seek(pts_table[max(0, start - back)], stream=stream, backward=True)
        expected = start
        for frame in container.decode(stream):
            number = index_by_pts.get(frame.pts) if frame.pts is not None else None
            if number is None or number < expected:
                continue
            if number > expected:
                if expected == start:
                    break  # 着地の前に目的のフレームを通り過ぎた。シーク先を広げる
                raise VideoUnreadableError(f"frame {expected} could not be decoded")
            yield number, frame.to_ndarray(format="rgb24")
            if number == end:
                return
            expected += 1
        else:
            if expected == start:
                raise VideoUnreadableError(f"frame {start} could not be decoded")
            raise VideoUnreadableError(f"frame {expected} could not be decoded")
        if start - back <= 0:
            yield from _decode_sequential_range(
                container, stream, start, end, expected_pts=pts_table
            )
            return
        back = max(1, back * 2)


def _decode_sequential_range(
    container: av.container.InputContainer,
    stream,
    start: int,
    end: int,
    expected_pts: list[int] | None = None,
) -> Iterator[tuple[int, np.ndarray]]:
    """先頭から枚数を数えてデコードし、start〜end 枚目（0 始まり）を (番号, RGB) で返す。

    expected_pts を渡したときは、数えた枚目の PTS が表の値と一致するかを確かめる。
    """
    container.seek(0)
    for count, frame in enumerate(container.decode(stream)):
        if count < start:
            continue
        if expected_pts is not None and frame.pts != expected_pts[count]:
            raise VideoUnreadableError(
                f"frame {count} has pts {frame.pts}, expected {expected_pts[count]}"
            )
        yield count, frame.to_ndarray(format="rgb24")
        if count == end:
            return
    raise VideoUnreadableError(f"frames {start}-{end} could not be decoded")
