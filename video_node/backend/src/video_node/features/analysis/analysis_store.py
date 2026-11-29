"""解析の結果の保存と読み込み（工程 C の仮置き。工程 D で実装する）。"""

from dataclasses import dataclass
from pathlib import Path

from video_node.features.analysis.detections import Detection


@dataclass(frozen=True)
class SavedAnalysis:
    """保存済みの解析の結果。frames[i] はフレーム start + i の検出。"""

    video_name: str
    size: int
    mtime_ns: int
    start: int
    end: int
    frames: list[list[Detection]]


class AnalysisStore:
    def __init__(self, directory: Path) -> None:
        self.directory = directory

    def save(self, analysis: SavedAnalysis) -> None:
        raise NotImplementedError

    def load(self, name: str) -> SavedAnalysis | None:
        raise NotImplementedError
