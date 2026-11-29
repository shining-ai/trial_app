"""解析の FastAPI の依存（runner と、pipeline が使う検出の引き出し）の置き場所。

analysis と pipeline の controller はここから依存を取る（受け口どうしで import しない）。
runner はアプリに 1 つで、最初に使われたときに作って `app.state` に載せる
（環境変数を読むのは使われたときだけにし、`create_app` を設定なしで呼べるようにする）。
"""

import functools
import threading
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, Request

from video_node.features.analysis import service
from video_node.features.analysis.detections import Detection
from video_node.features.analysis.runner import AnalysisRunner, create_runner

# 動画名とフレーム番号から、検出のリストか結果が無い理由の code を返す関数
LookupDetections = Callable[[str, int], list[Detection] | str]

_create_lock = threading.Lock()


def get_runner(request: Request) -> AnalysisRunner:
    """アプリの runner を返す。テストでは `app.dependency_overrides` で差し替える。"""
    state = request.app.state
    with _create_lock:
        runner = getattr(state, "analysis_runner", None)
        if runner is None:
            runner = create_runner()
            state.analysis_runner = runner
    return runner


def get_lookup(runner: Annotated[AnalysisRunner, Depends(get_runner)]) -> LookupDetections:
    """pipeline に渡す検出の引き出し（runner を束ねた `service.lookup`）。"""
    return functools.partial(service.lookup, runner)
