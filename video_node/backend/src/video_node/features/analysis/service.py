"""解析の公開関数（工程 C の仮置き。工程 D で実装する）。"""


def start(runner, video, start, end):
    raise NotImplementedError


def get_status(runner, video):
    raise NotImplementedError


def cancel(runner, video):
    raise NotImplementedError


def lookup(runner, video, frame_index):
    raise NotImplementedError
