"""解析の範囲の検査（FR-001）の単体テスト（プラン 02 の 5 章 B4）。"""

import pytest

from video_node.features.analysis.service import validate_range


@pytest.mark.parametrize(
    ("start", "end", "valid"),
    [
        (0, 29, True),
        (29, 29, True),
        (0, 30, False),
        (5, 4, False),
    ],
)
def test_範囲は0以上で開始が終了以下かつ終了が総フレーム数未満のときだけ通る(
    start: int, end: int, valid: bool
) -> None:
    assert validate_range(start, end, frame_count=30) is valid
