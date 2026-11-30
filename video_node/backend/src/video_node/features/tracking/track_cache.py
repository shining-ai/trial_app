"""追跡の結果の記憶（直近 CACHE_MAX_ENTRIES 件の LRU。スレッド安全）。

キーは（保存ファイルの識別・しきい値）。同じ保存済みの結果としきい値なら、範囲全体を追跡し直さない。
ロックは参照と更新の間だけ持ち、追跡の計算はロックの外で行う（同じキーを 2 つの要求が同時に
計算することはありうるが、結果は同じなので後から入れた方で上書きするだけ）。
"""

import threading
from collections import OrderedDict
from collections.abc import Hashable

from video_node.features.tracking.tracks import Track

CACHE_MAX_ENTRIES = 4

TrackedRange = list[list[Track]]


class TrackCache:
    """範囲全体の追跡の結果を、直近の数件だけ持つ。"""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._entries: OrderedDict[Hashable, TrackedRange] = OrderedDict()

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
            while len(self._entries) > CACHE_MAX_ENTRIES:
                self._entries.popitem(last=False)
