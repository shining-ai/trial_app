"""追跡の FastAPI の依存（pipeline が使う追跡の結果の引き出し）の置き場所。

追跡の記憶はアプリに 1 つで、最初に使われたときに作って `app.state` に載せる
（analysis の runner と同じ形）。
"""

import functools
import threading
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from video_node.features.analysis.dependencies import get_lookup_sequence
from video_node.features.analysis.frame_lookup import LookupSequence
from video_node.features.tracking import service
from video_node.features.tracking.track_cache import TrackCache
from video_node.features.tracking.tracks import Track

_create_lock = threading.Lock()


def get_track_cache(request: Request) -> TrackCache:
    """アプリの追跡の記憶を返す。"""
    state = request.app.state
    with _create_lock:
        cache = getattr(state, "track_cache", None)
        if cache is None:
            cache = TrackCache()
            state.track_cache = cache
    return cache


def get_track_frame(
    cache: Annotated[TrackCache, Depends(get_track_cache)],
    lookup_sequence: Annotated[LookupSequence, Depends(get_lookup_sequence)],
) -> Callable[[str, int, float], list[Track] | str]:
    """pipeline に渡す追跡の結果の引き出し。

    記憶と保存済みの列の引き出しを `service.track_frame` に束ねる。返す関数の形は pipeline の
    `TrackFrame`（動画名・フレーム番号・しきい値 → 追跡の結果か code）。
    """
    return functools.partial(service.track_frame, cache, lookup_sequence)
