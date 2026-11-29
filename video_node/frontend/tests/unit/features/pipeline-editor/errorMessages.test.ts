import { describe, expect, it } from 'vitest'
import { ApiError } from '../../../../src/lib/api'
import {
  errorCodeMessage,
  frameInputErrorMessage,
  nodeStateMessage,
  requestFailureMessage,
} from '../../../../src/features/pipeline-editor/errorMessages'

describe('errorCodeMessage', () => {
  it.each([
    ['video_not_selected', '動画を選んでください'],
    ['video_not_found', '動画が見つかりません'],
    ['video_unreadable', '動画を読み込めません'],
    ['frame_out_of_range', 'フレーム番号が範囲外です'],
    ['gpu_unavailable', 'GPU が使えません'],
    ['model_unavailable', '検出モデルを読み込めません'],
    ['inference_failed', '検出に失敗しました'],
  ])('%s は「%s」と表示する', (code, message) => {
    expect(errorCodeMessage(code)).toBe(message)
  })

  it('未知の code は「不明なエラー」にする', () => {
    expect(errorCodeMessage('something_new')).toBe('不明なエラー')
  })
})

describe('nodeStateMessage', () => {
  it('上流のエラーは「上流でエラー」にする', () => {
    expect(nodeStateMessage({ status: 'upstream_error' })).toBe('上流でエラー')
  })

  it('未接続は「入力が未接続」にする', () => {
    expect(nodeStateMessage({ status: 'unconnected' })).toBe('入力が未接続')
  })

  it('エラーは code の文言にする', () => {
    expect(nodeStateMessage({ status: 'error', error: { code: 'gpu_unavailable' } })).toBe('GPU が使えません')
  })

  it('code の無いエラーは「不明なエラー」にする', () => {
    expect(nodeStateMessage({ status: 'error' })).toBe('不明なエラー')
  })

  it('成功のときは文言を出さない', () => {
    expect(nodeStateMessage({ status: 'ok' })).toBeNull()
  })
})

describe('requestFailureMessage', () => {
  it.each([400, 422])('HTTP %i は「リクエストが不正です」にする', (status) => {
    expect(requestFailureMessage(new ApiError(status, null))).toBe('リクエストが不正です')
  })

  it('HTTP 500 は「サーバーに接続できません」にする', () => {
    expect(requestFailureMessage(new ApiError(500, null))).toBe('サーバーに接続できません')
  })

  it('通信の失敗（fetch の例外）は「サーバーに接続できません」にする', () => {
    expect(requestFailureMessage(new TypeError('Failed to fetch'))).toBe('サーバーに接続できません')
  })
})

describe('frameInputErrorMessage', () => {
  it('整数以外は整数を求める文言にする', () => {
    expect(frameInputErrorMessage('invalid_format', 300)).toBe('0 以上の整数を入力してください')
  })

  it('範囲外は範囲を示す文言にする', () => {
    expect(frameInputErrorMessage('out_of_range', 300)).toBe('0〜299 の範囲で入力してください')
  })
})
