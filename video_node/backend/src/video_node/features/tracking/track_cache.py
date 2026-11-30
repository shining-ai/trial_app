"""追跡の結果の記憶（LRU。スレッド安全）。

キーは（保存ファイルの識別・範囲・しきい値）。同じ保存済みの結果としきい値なら、
範囲全体を追跡し直さない。件数は CACHE_MAX_ENTRIES まで、持つ追跡の総数は CACHE_MAX_TRACKS まで
（長い動画で 1 件が大きくなってもメモリが際限なく増えないようにする）。
直近の 1 件は総数を超えても残す（今見ている範囲を毎回計算し直さない）。
`_lock` は参照と更新の間だけ持つ。`compute_lock` は範囲全体の計算を同時に 1 本に絞るために
service が使う（記憶と同じアプリに 1 つ）。
"""

import threading
from collections import OrderedDict
from collections.abc import Hashable

from video_node.features.tracking.tracks import Track

CACHE_MAX_ENTRIES = 4
# 1 件あたり数百バイト。50 万件でおよそ 150 MB
CACHE_MAX_TRACKS = 500_000

TrackedRange = list[list[Track]]


class TrackCache:
    """範囲全体の追跡の結果を、直近の数件だけ持つ。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self.compute_lock = threading.Lock()
        self._entries: OrderedDict[Hashable, TrackedRange] = OrderedDict()
        self._sizes: dict[Hashable, int] = {}

    def get(self, key: Hashable) -> TrackedRange | None:
        with self._lock:
            tracked = self._entries.get(key)
            if tracked is not None:
                self._entries.move_to_end(key)
            return tracked

    def put(self, key: Hashable, tracked: TrackedRange) -> None:
        with self._lock:
            self._entries[key] = tracked
            self._entries.move_to_end(key)
            self._sizes[key] = sum(len(tracks) for tracks in tracked)
            while len(self._entries) > 1 and (
                len(self._entries) > CACHE_MAX_ENTRIES
                or sum(self._sizes.values()) > CACHE_MAX_TRACKS
            ):
                oldest, _ = self._entries.popitem(last=False)
                del self._sizes[oldest]
