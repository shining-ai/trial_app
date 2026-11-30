import { describe, expect, it } from 'vitest'
import { parseRangeInput } from '../../../../src/features/pipeline-editor/rangeInput'

// プラン 02 の 5 章 F3（FR-001: 範囲の値が不正なら欄にエラー）
describe('parseRangeInput', () => {
  it('総数 30 で 0〜29 の範囲は通り、整数でない・負数・総数以上は欄のエラー、開始 > 終了は start_after_end', () => {
    expect(parseRangeInput('0', '29', 30)).toEqual({ ok: true, start: 0, end: 29 })
    expect(parseRangeInput('29', '29', 30)).toEqual({ ok: true, start: 29, end: 29 })
    expect(parseRangeInput('abc', '29', 30)).toEqual({ ok: false, start: 'invalid_format' })
    expect(parseRangeInput('-1', '29', 30)).toEqual({ ok: false, start: 'invalid_format' })
    expect(parseRangeInput('0', '30', 30)).toEqual({ ok: false, end: 'out_of_range' })
    expect(parseRangeInput('5', '4', 30)).toEqual({ ok: false, range: 'start_after_end' })
  })
})
