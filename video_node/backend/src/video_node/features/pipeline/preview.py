"""プレビュー画像の縮小と JPEG 化（base64 文字列）。

長辺が PREVIEW_LONG_SIDE を超える画像だけを縦横比を保って縮める。拡大はしない。
"""

import base64
import io
from dataclasses import dataclass

import numpy as np
from PIL import Image

PREVIEW_LONG_SIDE = 640
JPEG_QUALITY = 80


@dataclass(frozen=True)
class Preview:
    """縮小した JPEG（base64）と、その画像の幅・高さ。"""

    jpeg_base64: str
    width: int
    height: int


def make_preview(rgb: np.ndarray) -> Preview:
    """(H, W, 3) の uint8 RGB 配列からプレビュー画像を作る。"""
    height, width = rgb.shape[:2]
    new_width, new_height = _fit_long_side(width, height, PREVIEW_LONG_SIDE)

    image = Image.fromarray(rgb, mode="RGB")
    if (new_width, new_height) != (width, height):
        image = image.resize((new_width, new_height), Image.Resampling.LANCZOS)

    buffer = io.BytesIO()
    image.save(buffer, format="JPEG", quality=JPEG_QUALITY)
    return Preview(
        jpeg_base64=base64.b64encode(buffer.getvalue()).decode("ascii"),
        width=new_width,
        height=new_height,
    )


def _fit_long_side(width: int, height: int, long_side: int) -> tuple[int, int]:
    """長辺を long_side に収めた幅・高さを返す。収まっていればそのままの値を返す。

    短辺は四捨五入（半分は切り上げ）の整数演算で求める。極端な縦横比で 0 になる場合は 1 にする。
    """
    current_long = max(width, height)
    if current_long <= long_side:
        return width, height

    def scale(short: int) -> int:
        # round(short * long_side / current_long) を整数演算で行う（半分は切り上げ）
        return max(1, (2 * short * long_side + current_long) // (2 * current_long))

    if width >= height:
        return long_side, scale(height)
    return scale(width), long_side
