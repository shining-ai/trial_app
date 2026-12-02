import { describe, expect, it } from 'vitest'
import { frameIntervalMs } from '../../../../src/features/pipeline-editor/playback'

describe('再生の間隔（FR-002）', () => {
  it('1 フレームの時間は 1000 / fps ミリ秒で、fps が 0 以下・不明なら 30 fps とみなす', () => {
    expect(frameIntervalMs(25)).toBe(40)
    expect(frameIntervalMs(0)).toBeCloseTo(1000 / 30)
    expect(frameIntervalMs(undefined)).toBeCloseTo(1000 / 30)
    expect(frameIntervalMs(Number.NaN)).toBeCloseTo(1000 / 30)
  })
})
