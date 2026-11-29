"""フレーム番号と PTS の対応表（features/videos/frame_index.py）の単体テスト。"""

import pytest

from video_node.features.videos.frame_index import (
    FrameOutOfRangeError,
    build_frame_table,
    pts_for_frame,
)


def test_PTSの表はNoneを除いて昇順に並べる() -> None:
    assert build_frame_table([0, 3000, 1000, 2000, None]) == [0, 1000, 2000, 3000]


def test_表の先頭と末尾の番号から対応するPTSを返す() -> None:
    table = build_frame_table([0, 3000, 1000, 2000, None])

    assert pts_for_frame(table, 0) == 0
    assert pts_for_frame(table, 3) == 3000


def test_表の範囲外の番号はFrameOutOfRangeErrorにする() -> None:
    table = build_frame_table([0, 3000, 1000, 2000, None])

    with pytest.raises(FrameOutOfRangeError) as excinfo:
        pts_for_frame(table, 4)

    assert excinfo.value.code == "frame_out_of_range"


def test_負の番号は末尾を返さずFrameOutOfRangeErrorにする() -> None:
    table = build_frame_table([0, 3000, 1000, 2000, None])

    with pytest.raises(FrameOutOfRangeError) as excinfo:
        pts_for_frame(table, -1)

    assert excinfo.value.code == "frame_out_of_range"


def test_重複したPTSは1つにまとめる() -> None:
    assert build_frame_table([0, 1000, 1000]) == [0, 1000]


def test_PTSが空なら空の表になり0番目も範囲外になる() -> None:
    table = build_frame_table([])

    assert len(table) == 0
    with pytest.raises(FrameOutOfRangeError):
        pts_for_frame(table, 0)
