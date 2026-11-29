// 解析の範囲（開始・終了フレーム）の 2 つの欄を検証する純粋関数（FR-001）。
// 各欄はフレーム番号の入力と同じ規則（parseFrameInput）で、さらに開始 ≤ 終了を求める
import { parseFrameInput, type FrameInputResult } from './frameInput'

type FieldReason = Extract<FrameInputResult, { ok: false }>['reason']

export type RangeInputResult =
  | { ok: true; start: number; end: number }
  | { ok: false; start?: FieldReason; end?: FieldReason; range?: 'start_after_end' }

export function parseRangeInput(start: string, end: string, frameCount: number): RangeInputResult {
  const startResult = parseFrameInput(start, frameCount)
  const endResult = parseFrameInput(end, frameCount)
  if (!startResult.ok || !endResult.ok) {
    return {
      ok: false,
      ...(startResult.ok ? {} : { start: startResult.reason }),
      ...(endResult.ok ? {} : { end: endResult.reason }),
    }
  }
  if (startResult.value > endResult.value) {
    return { ok: false, range: 'start_after_end' }
  }
  return { ok: true, start: startResult.value, end: endResult.value }
}
