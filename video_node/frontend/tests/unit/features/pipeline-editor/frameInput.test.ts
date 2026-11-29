import { describe, expect, it } from 'vitest'
import { parseFrameInput } from '../../../../src/features/pipeline-editor/frameInput'

// フレーム総数 300（0〜299 が有効）
const FRAME_COUNT = 300

describe('parseFrameInput（フレーム番号の入力）', () => {
  it.each([
    ['0', 0],
    ['100', 100],
    ['299', 299],
  ])('"%s" は有効なフレーム番号 %d として受け付ける', (input, expected) => {
    expect(parseFrameInput(input, FRAME_COUNT)).toEqual({ ok: true, value: expected })
  })

  it('総数ちょうどの "300" は範囲外として拒否する', () => {
    expect(parseFrameInput('300', FRAME_COUNT)).toEqual({ ok: false, reason: 'out_of_range' })
  })

  it.each(['-1', 'abc', '1.5', '', ' 100', '1e2', '0x10', '+5'])(
    '"%s" は形式が不正なので拒否する',
    (input) => {
      expect(parseFrameInput(input, FRAME_COUNT)).toEqual({ ok: false, reason: 'invalid_format' })
    },
  )

  it('総数が 0 の動画では "0" も範囲外として拒否する', () => {
    expect(parseFrameInput('0', 0)).toEqual({ ok: false, reason: 'out_of_range' })
  })
})
