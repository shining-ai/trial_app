// error.code・ノードの状態・通信の失敗・フレーム入力のエラー → 画面の日本語の文言。文言の置き場所はここ 1 箇所
import { ApiError } from '../../lib/api'
import type { FrameInputResult } from './frameInput'
import type { NodeRunState } from './pipeline.types'

const UNKNOWN_ERROR = '不明なエラー'
const INPUT_MISSING = '入力が未接続'

// 実行していないときに、入力に接続が無いことを知らせる文言（サーバーの unconnected と同じ文言）
export function inputMissingMessage(): string {
  return INPUT_MISSING
}

const ERROR_CODE_MESSAGES: Record<string, string> = {
  video_not_selected: '動画を選んでください',
  video_not_found: '動画が見つかりません',
  video_unreadable: '動画を読み込めません',
  frame_out_of_range: 'フレーム番号が範囲外です',
  gpu_unavailable: 'GPU が使えません',
  model_unavailable: '検出モデルを読み込めません',
  inference_failed: '検出に失敗しました',
}

export function errorCodeMessage(code: string): string {
  // Object のプロトタイプのキー（toString など）を拾わないよう自前のキーだけを見る
  return Object.hasOwn(ERROR_CODE_MESSAGES, code) ? ERROR_CODE_MESSAGES[code] : UNKNOWN_ERROR
}

// 成功のときは null（文言を出さず結果を表示する）
export function nodeStateMessage(state: Pick<NodeRunState, 'status' | 'error'>): string | null {
  switch (state.status) {
    case 'ok':
      return null
    case 'upstream_error':
      return '上流でエラー'
    case 'unconnected':
      return INPUT_MISSING
    case 'error':
      return state.error ? errorCodeMessage(state.error.code) : UNKNOWN_ERROR
    default:
      return UNKNOWN_ERROR
  }
}

// 400 / 422 は正常な操作では起きない要求の不正。それ以外（通信失敗・5xx）は接続の失敗として扱う
export function requestFailureMessage(error: unknown): string {
  if (error instanceof ApiError && (error.status === 400 || error.status === 422)) {
    return 'リクエストが不正です'
  }
  return 'サーバーに接続できません'
}

export function frameInputErrorMessage(
  reason: Extract<FrameInputResult, { ok: false }>['reason'],
  frameCount: number,
): string {
  if (reason === 'out_of_range') {
    return `0〜${frameCount - 1} の範囲で入力してください`
  }
  return '0 以上の整数を入力してください'
}
