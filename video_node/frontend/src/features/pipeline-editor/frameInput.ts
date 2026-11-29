// フレーム番号の入力欄の文字列を検証する純粋関数。
// 符号・空白・小数・指数・16 進を拒否するため、正規表現で数字だけに限る。

export type FrameInputResult =
  | { ok: true; value: number }
  | { ok: false; reason: 'invalid_format' | 'out_of_range' }

export function parseFrameInput(input: string, frameCount: number): FrameInputResult {
  if (!/^[0-9]+$/.test(input)) {
    return { ok: false, reason: 'invalid_format' }
  }

  const value = Number(input)
  if (value > frameCount - 1) {
    return { ok: false, reason: 'out_of_range' }
  }
  return { ok: true, value }
}
