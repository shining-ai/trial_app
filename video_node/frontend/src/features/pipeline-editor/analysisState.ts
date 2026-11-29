// 解析の状態から、エディタが使う値を作る純粋関数（React に依存しない）
import type { AnalysisStatus, RunningAnalysis } from './analysis.types'

// 表示し直しに影響する変化（保存済みの範囲・走っている解析の動画・失敗）だけを並べた文字列。
// 走っている間の処理済みの数は含めない（取り直しのたびに表示し直さないため）。
// 状態が未取得（null）と「何も無い」状態は同じ値になる
export function analysisRevision(status: AnalysisStatus | null): string {
  return JSON.stringify({
    saved: status?.saved ?? null,
    running: status?.running?.video ?? null,
    failure: status?.failure ?? null,
  })
}

// 今のフレームが、その動画の走っている解析で処理済みか（処理済みになったら 1 回だけ表示し直す。FR-005）
export function isFrameProcessed(status: AnalysisStatus | null, video: string | undefined, frameIndex: number) {
  const running = status?.running
  if (!running || running.video !== video) {
    return false
  }
  return frameIndex >= running.start && frameIndex < running.start + running.processed
}

// 進捗の文言「n / N フレーム（p%）」。百分率は切り捨て
export function progressText(running: RunningAnalysis): string {
  const percent = running.total === 0 ? 0 : Math.floor((running.processed * 100) / running.total)
  return `${running.processed} / ${running.total} フレーム（${percent}%）`
}
