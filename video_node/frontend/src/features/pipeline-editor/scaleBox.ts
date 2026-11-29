// 元動画の座標の枠 [x1, y1, x2, y2] を、プレビュー上の位置とサイズへ変換する純粋関数。
// 掛けてから割る順にして、整数の比のときに浮動小数点の誤差を出さない。

export type Size = { width: number; height: number }

export type Rect = { x: number; y: number; width: number; height: number }

export function scaleBox(
  box: [number, number, number, number],
  source: Size,
  preview: Size,
): Rect {
  const [x1, y1, x2, y2] = box
  return {
    x: (x1 * preview.width) / source.width,
    y: (y1 * preview.height) / source.height,
    width: ((x2 - x1) * preview.width) / source.width,
    height: ((y2 - y1) * preview.height) / source.height,
  }
}
