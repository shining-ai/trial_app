"""動画の読み込み（features/videos/video_reader.py）の結合テスト。

実際に mpeg4（GOP 5・B フレーム 2）の動画ファイルを一時ディレクトリに作り、PyAV で読む。
GPU・ネットワークは使わない。期待値はプラン 01 の 5 章の結合テストの項目。

各フレームは「番号 × 20」の一様な輝度で塗る。圧縮の誤差を見込み、輝度は ±10 で比べる。
"""

from pathlib import Path

import av
import numpy as np
import pytest

from video_node.features.videos.frame_index import FrameOutOfRangeError
from video_node.features.videos.video_reader import (
    VideoUnreadableError,
    iter_video_frames,
    read_video_frame,
)

WIDTH = 64
HEIGHT = 48
LUMA_STEP = 20
LUMA_TOLERANCE = 10


def _write_video(path: Path, frame_count: int) -> None:
    """輝度が「番号 × 20」の一様なフレームを並べた mpeg4 動画を書く。"""
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("mpeg4", rate=10)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.codec_context.gop_size = 5
        stream.codec_context.max_b_frames = 2
        for number in range(frame_count):
            gray = np.full((HEIGHT, WIDTH, 3), number * LUMA_STEP, dtype=np.uint8)
            frame = av.VideoFrame.from_ndarray(gray, format="rgb24")
            frame.pts = number
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def _mean_luma(rgb: np.ndarray) -> float:
    return float(rgb.mean())


def test_動画の総数と大きさを返す(tmp_path: Path) -> None:
    video = tmp_path / "ten.mp4"
    _write_video(video, 10)

    frame = read_video_frame(video, 0)

    assert frame.frame_count == 10
    assert (frame.width, frame.height) == (WIDTH, HEIGHT)
    assert frame.rgb.shape == (HEIGHT, WIDTH, 3)
    assert frame.fps == pytest.approx(10.0)


def test_指定したフレームを順不同で正確に読める(tmp_path: Path) -> None:
    video = tmp_path / "ten.mp4"
    _write_video(video, 10)

    # 9 → 2 → 5 の順に読む（後ろ → 前 → 中間のシークを通す）
    luma_by_index = {index: _mean_luma(read_video_frame(video, index).rgb) for index in (9, 2, 5)}

    assert luma_by_index[9] == pytest.approx(180, abs=LUMA_TOLERANCE)
    assert luma_by_index[2] == pytest.approx(40, abs=LUMA_TOLERANCE)
    assert luma_by_index[5] == pytest.approx(100, abs=LUMA_TOLERANCE)


def test_総数と同じ番号は範囲外になる(tmp_path: Path) -> None:
    video = tmp_path / "ten.mp4"
    _write_video(video, 10)

    with pytest.raises(FrameOutOfRangeError):
        read_video_frame(video, 10)


def test_同じパスを別の動画で上書きすると総数が更新される(tmp_path: Path) -> None:
    video = tmp_path / "replaced.mp4"
    _write_video(video, 10)
    assert read_video_frame(video, 0).frame_count == 10

    video.unlink()
    _write_video(video, 6)

    frame = read_video_frame(video, 0)
    assert frame.frame_count == 6
    with pytest.raises(FrameOutOfRangeError):
        read_video_frame(video, 6)


def test_動画として読めないファイルはVideoUnreadableErrorになる(tmp_path: Path) -> None:
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(np.random.default_rng(0).bytes(64 * 1024))

    with pytest.raises(VideoUnreadableError) as raised:
        read_video_frame(broken, 0)

    assert raised.value.code == "video_unreadable"
    assert isinstance(raised.value.__cause__, av.error.FFmpegError)


# コンテナ・コーデックの組み合わせ（FR-004 の対象拡張子のうち B フレームを持てるもの）。
# AVI は B フレームの PTS を正しく持てず、デコード後の PTS が崩れる（libx264）・
# パケットの PTS と食い違う（mpeg4）ことがある。どの形式でも番号どおりの画像を返すこと。
FORMATS = [
    ("mp4", "mpeg4", {"bf": "2", "g": "5"}),
    ("mkv", "libx264", {"bf": "3", "g": "10"}),
    ("avi", "mpeg4", {"bf": "2", "g": "5"}),
    ("avi", "libx264", {"bf": "3", "g": "10"}),
]
FORMAT_FRAMES = 20
FORMAT_LUMA_STEP = 12


def _write_format_video(path: Path, codec: str, options: dict[str, str]) -> None:
    """輝度が「番号 × 12」の一様なフレームを 20 枚並べた動画を、指定のコーデックで書く。"""
    with av.open(str(path), mode="w") as container:
        stream = container.add_stream(codec, rate=30)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.options = options
        if codec == "mpeg4":
            stream.codec_context.max_b_frames = int(options["bf"])
            # 既定のビットレートでは隣のフレームの輝度が潰れて見分けられないため上げる
            stream.bit_rate = 4_000_000
        for number in range(FORMAT_FRAMES):
            gray = np.full((HEIGHT, WIDTH, 3), number * FORMAT_LUMA_STEP, dtype=np.uint8)
            for packet in stream.encode(av.VideoFrame.from_ndarray(gray, format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


@pytest.mark.parametrize(("ext", "codec", "options"), FORMATS, ids=lambda v: str(v))
def test_B_フレームを含むどの形式でも全フレームを番号どおりに読める(
    tmp_path: Path, ext: str, codec: str, options: dict[str, str]
) -> None:
    video = tmp_path / f"formats.{ext}"
    _write_format_video(video, codec, options)

    # 正解は「先頭から順にデコードした i 枚目」（フレーム番号の定義そのもの）。画素まで一致させる
    with av.open(str(video)) as container:
        stream = container.streams.video[0]
        expected = [f.to_ndarray(format="rgb24") for f in container.decode(stream)]
    assert len(expected) == FORMAT_FRAMES
    # 正解そのものが書いた内容（輝度 = 番号 × 12）と対応していることを確かめる
    for index, rgb in enumerate(expected):
        assert _mean_luma(rgb) == pytest.approx(index * FORMAT_LUMA_STEP, abs=FORMAT_LUMA_STEP / 2)

    # 後ろから・飛び飛びの順で読み、シークを毎回効かせる
    order = [19, 3, 11, 0, 7, 18, 1, 12, 5, 16, 2, 9, 14, 6, 17, 4, 10, 15, 8, 13]
    wrong = [i for i in order if not np.array_equal(read_video_frame(video, i).rgb, expected[i])]

    assert read_video_frame(video, 0).frame_count == FORMAT_FRAMES
    assert wrong == []


def test_先頭は並べ替えが無く後半にBフレームが現れるAVIでも全フレームを番号どおりに読める(
    tmp_path: Path,
) -> None:
    # 先頭 45 枚は乱数の画（B フレームが使われない）、残り 35 枚は緩やかに変わる画
    # （B フレームが使われる）。
    # デコード後の PTS が崩れるのは後半だけなので、先頭だけを確かめる判定ではすり抜ける
    video = tmp_path / "late_b.avi"
    rng = np.random.default_rng(1)
    with av.open(str(video), mode="w") as container:
        stream = container.add_stream("libx264", rate=30)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.options = {"bf": "3", "g": "250", "b-adapt": "1"}
        for number in range(80):
            if number < 45:
                image = rng.integers(0, 255, (HEIGHT, WIDTH, 3), dtype=np.uint8)
            else:
                image = np.full((HEIGHT, WIDTH, 3), (number - 45) * 6, dtype=np.uint8)
            for packet in stream.encode(av.VideoFrame.from_ndarray(image, format="rgb24")):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)
    with av.open(str(video)) as container:
        stream = container.streams.video[0]
        expected = [f.to_ndarray(format="rgb24") for f in container.decode(stream)]
    assert len(expected) == 80

    wrong = [
        i for i in range(80) if not np.array_equal(read_video_frame(video, i).rgb, expected[i])
    ]

    assert wrong == []


def test_順の読み出しは範囲のフレームを番号どおりに1枚ずつ返す(tmp_path: Path) -> None:
    # 輝度は「番号 × 20」なので 12 フレームまで見分けられる。B フレームのある GOP の途中から始める
    video = tmp_path / "twelve.mp4"
    _write_video(video, 12)

    frames = list(iter_video_frames(video, 3, 8))

    assert [index for index, _ in frames] == [3, 4, 5, 6, 7, 8]
    for index, frame in frames:
        assert _mean_luma(frame.rgb) == pytest.approx(index * LUMA_STEP, abs=LUMA_TOLERANCE)
        assert frame.frame_count == 12
