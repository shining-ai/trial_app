"""検出の列を ByteTrack（Ultralytics の `BYTETracker`）で先頭から順に追跡する薄い包み。

`ultralytics` は import に torch を伴い時間がかかるため、関数の中で読む
（`analysis/detector.py` と同じ作法。単体テストの収集と `import video_node.main` で
torch を読まない）。
依存の `lap` はプロジェクトの依存に入れてあり、Ultralytics が実行時に自動でインストールしない。
設定は `bytetrack.yaml` の既定値をそのまま使う（追跡ノードはパラメータを持たない。プラン 03）。
見失いの猶予 `track_buffer` はフレーム数として効く
（8.4 系の `BYTETracker(args)` は fps を受け取らない）。
"""

from collections.abc import Sequence
from typing import Any

import numpy as np

from video_node.features.analysis.detections import Detection
from video_node.features.tracking.tracks import Track

# BYTETracker.update の出力の行 [x1, y1, x2, y2, track_id, score, cls, idx] の列番号
_TRACK_ID_COLUMN = 4
_INDEX_COLUMN = 7
# 人物だけを渡すので、クラスは 1 種類（値は使われない）
_PERSON_CLASS = 0.0


class _DetectionBatch:
    """1 フレームの検出を、BYTETracker.update が受け取る形に詰めたもの。

    `conf`・`xywh`・`cls` の配列を持ち、真偽値の配列で添字を取れる。
    """

    def __init__(self, conf: np.ndarray, xywh: np.ndarray, cls: np.ndarray) -> None:
        self.conf = conf
        self.xywh = xywh
        self.cls = cls

    @classmethod
    def from_detections(cls, detections: Sequence[Detection]) -> "_DetectionBatch":
        boxes = np.asarray([d.box for d in detections], dtype=np.float32).reshape(-1, 4)
        xywh = np.empty_like(boxes)
        xywh[:, 0] = (boxes[:, 0] + boxes[:, 2]) / 2
        xywh[:, 1] = (boxes[:, 1] + boxes[:, 3]) / 2
        xywh[:, 2] = boxes[:, 2] - boxes[:, 0]
        xywh[:, 3] = boxes[:, 3] - boxes[:, 1]
        conf = np.asarray([d.confidence for d in detections], dtype=np.float32)
        return cls(conf=conf, xywh=xywh, cls=np.full(len(detections), _PERSON_CLASS))

    def __len__(self) -> int:
        return len(self.conf)

    def __getitem__(self, index: Any) -> "_DetectionBatch":
        return _DetectionBatch(conf=self.conf[index], xywh=self.xywh[index], cls=self.cls[index])


def _new_tracker() -> Any:
    """既定の設定で新しい tracker を作る。ID は tracker ごとに 1 から振られる。"""
    from ultralytics.trackers.byte_tracker import BYTETracker
    from ultralytics.utils import YAML, IterableSimpleNamespace
    from ultralytics.utils.checks import check_yaml

    args = IterableSimpleNamespace(**YAML.load(check_yaml("bytetrack.yaml")))
    return BYTETracker(args)


def track_sequence(frames: Sequence[Sequence[Detection]]) -> list[list[Track]]:
    """フレームごとの検出の列を先頭から順に追跡し、フレームごとの追跡中の人物を返す。

    各 Track の box・confidence は、そのフレームで対応づいた入力の検出の値をそのまま使う。
    並びは追跡 ID の昇順。呼ぶたびに新しい tracker を作るので、呼び出しどうしで状態を共有しない。
    """
    tracker = _new_tracker()
    results: list[list[Track]] = []
    for detections in frames:
        rows = tracker.update(_DetectionBatch.from_detections(detections))
        tracks = [
            Track(
                box=detections[int(row[_INDEX_COLUMN])].box,
                track_id=int(row[_TRACK_ID_COLUMN]),
                confidence=detections[int(row[_INDEX_COLUMN])].confidence,
            )
            for row in rows
        ]
        results.append(sorted(tracks, key=lambda track: track.track_id))
    return results
