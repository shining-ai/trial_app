"""E2E 用の動画を作る。`e2e-` で始まる名前はテスト専用の予約名で、毎回作り直す。

使い方: cd backend && uv run python scripts/make_e2e_videos.py ../data/videos

- e2e-people.mp4: 1280x720・30 フレーム・mpeg4。0〜9 は bus、10〜19 は無地の灰色、20〜29 は zidane
- e2e-broken.mp4: seed 0 の乱数 64 KiB（動画として読めないファイル）
"""

import random
import sys
from pathlib import Path

import av
from PIL import Image
from ultralytics.utils import ASSETS

WIDTH = 1280
HEIGHT = 720
FPS = 30
BROKEN_SIZE = 64 * 1024


def fit_on_black(path: Path) -> Image.Image:
    """画像を縦横比を保って WIDTH x HEIGHT に収め、余白を黒で埋める。"""
    source = Image.open(path).convert("RGB")
    scale = min(WIDTH / source.width, HEIGHT / source.height)
    resized = source.resize((round(source.width * scale), round(source.height * scale)))
    canvas = Image.new("RGB", (WIDTH, HEIGHT), (0, 0, 0))
    canvas.paste(resized, ((WIDTH - resized.width) // 2, (HEIGHT - resized.height) // 2))
    return canvas


def write_people_video(path: Path) -> None:
    bus = fit_on_black(ASSETS / "bus.jpg")
    gray = Image.new("RGB", (WIDTH, HEIGHT), (128, 128, 128))
    zidane = fit_on_black(ASSETS / "zidane.jpg")
    images = [bus] * 10 + [gray] * 10 + [zidane] * 10

    with av.open(str(path), mode="w") as container:
        stream = container.add_stream("mpeg4", rate=FPS)
        stream.width = WIDTH
        stream.height = HEIGHT
        stream.pix_fmt = "yuv420p"
        stream.bit_rate = 8_000_000
        for image in images:
            frame = av.VideoFrame.from_image(image)
            for packet in stream.encode(frame):
                container.mux(packet)
        for packet in stream.encode():
            container.mux(packet)


def write_broken_video(path: Path) -> None:
    path.write_bytes(random.Random(0).randbytes(BROKEN_SIZE))


def main() -> None:
    if len(sys.argv) != 2:
        raise SystemExit("usage: make_e2e_videos.py <output_dir>")
    output_dir = Path(sys.argv[1])
    output_dir.mkdir(parents=True, exist_ok=True)
    write_people_video(output_dir / "e2e-people.mp4")
    write_broken_video(output_dir / "e2e-broken.mp4")


if __name__ == "__main__":
    main()
