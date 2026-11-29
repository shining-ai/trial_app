"""プレビュー画像の縮小と JPEG 化（features/pipeline/preview.py）の単体テスト。"""

import base64
import io

import numpy as np
from PIL import Image

from video_node.features.pipeline.preview import make_preview


def _decoded_size(jpeg_base64: str) -> tuple[int, int]:
    image = Image.open(io.BytesIO(base64.b64decode(jpeg_base64)))
    assert image.format == "JPEG"
    return image.size


def _rgb(height: int, width: int) -> np.ndarray:
    return np.zeros((height, width, 3), dtype=np.uint8)


def test_4K横長は長辺640に縮め縦横比を保つ() -> None:
    preview = make_preview(_rgb(2160, 3840))

    assert (preview.width, preview.height) == (640, 360)
    assert _decoded_size(preview.jpeg_base64) == (640, 360)


def test_長辺がちょうど640なら縮めない() -> None:
    preview = make_preview(_rgb(360, 640))

    assert (preview.width, preview.height) == (640, 360)
    assert _decoded_size(preview.jpeg_base64) == (640, 360)


def test_短辺の計算結果は四捨五入する() -> None:
    preview = make_preview(_rgb(362, 642))

    assert (preview.width, preview.height) == (640, 361)
    assert _decoded_size(preview.jpeg_base64) == (640, 361)


def test_長辺が640以下の小さい画像は拡大しない() -> None:
    preview = make_preview(_rgb(240, 320))

    assert (preview.width, preview.height) == (320, 240)
    assert _decoded_size(preview.jpeg_base64) == (320, 240)


def test_縦長の画像は高さを長辺として640に縮める() -> None:
    preview = make_preview(_rgb(1920, 1080))

    assert (preview.width, preview.height) == (360, 640)
    assert _decoded_size(preview.jpeg_base64) == (360, 640)
