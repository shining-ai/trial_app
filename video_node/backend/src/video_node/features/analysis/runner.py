"""解析のスレッドの管理（工程 C の仮置き。工程 D で実装する）。"""


class AnalysisRunner:
    def __init__(self, *, describe_video, iter_frames, detect, store) -> None:
        raise NotImplementedError

    def request_stop(self, video: str) -> None:
        raise NotImplementedError

    def wait_idle(self, timeout: float) -> bool:
        raise NotImplementedError
