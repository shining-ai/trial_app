import { describe, expect, it } from 'vitest'
import { frameIntervalMs, nextAdvanceDelayMs } from '../../../../src/features/pipeline-editor/playback'

describe('再生の間隔（FR-002）', () => {
  it('1 フレームの時間は 1000 / fps ミリ秒（fps が 0 以下・不明なら 30 fps とみなす）で、前に進めた時刻からその時間がたつまでの残りを待つ', () => {
    expect(frameIntervalMs(25)).toBe(40)
    expect(frameIntervalMs(0)).toBeCloseTo(1000 / 30)
    expect(frameIntervalMs(undefined)).toBeCloseTo(1000 / 30)
    expect(frameIntervalMs(Number.NaN)).toBeCloseTo(1000 / 30)

    expect(nextAdvanceDelayMs(0, 50, 10)).toBe(50)
    // 結果を待つ間に時刻を過ぎていたら待たない
    expect(nextAdvanceDelayMs(0, 150, 10)).toBe(0)
  })
})
