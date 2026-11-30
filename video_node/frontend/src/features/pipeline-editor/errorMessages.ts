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
  not_analyzed: '未解析',
  out_of_analyzed_range: '解析範囲外',
  analysis_in_progress: '解析中',
  analysis_failed: '予期しないエラー',
  save_failed: '解析の結果を保存できませんでした',
}

// 解析を始められなかったときの、解析にだけある code（400 / 409 の errors[0].code）の文言。
// 動画の code（video_not_found など）はノードの error と同じ文言を ERROR_CODE_MESSAGES から引く
const ANALYSIS_ONLY_MESSAGES: Record<string, string> = {
  analysis_running: '別の解析が実行中です',
  invalid_range: '解析の範囲が不正です',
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

// フレームに結び付かない失敗の code（文言にフレーム番号を出さない）
const FRAMELESS_FAILURE_CODES = new Set(['save_failed'])

// 解析が途中で失敗したときの文言（FR-007）。保存の失敗は code の文言だけ
export function analysisFailureMessage(frameIndex: number, code: string): string {
  if (FRAMELESS_FAILURE_CODES.has(code)) {
    return errorCodeMessage(code)
  }
  return `フレーム ${frameIndex} で解析に失敗しました: ${errorCodeMessage(code)}`
}

// 解析の開始・中断の要求が失敗したときの文言。400 / 409 は code の文言、それ以外は接続の失敗
export function analysisRequestFailureMessage(error: unknown): string {
  if (error instanceof ApiError && (error.status === 400 || error.status === 409)) {
    const body = error.body as { errors?: { code?: unknown }[] } | null
    const code = body?.errors?.[0]?.code
    if (typeof code === 'string' && Object.hasOwn(ANALYSIS_ONLY_MESSAGES, code)) {
      return ANALYSIS_ONLY_MESSAGES[code]
    }
    if (typeof code === 'string' && Object.hasOwn(ERROR_CODE_MESSAGES, code)) {
      return ERROR_CODE_MESSAGES[code]
    }
    return 'リクエストが不正です'
  }
  return 'サーバーに接続できません'
}

// 解析の範囲で開始が終了より大きいときの文言
export function rangeOrderErrorMessage(): string {
  return '開始は終了以下にしてください'
}
