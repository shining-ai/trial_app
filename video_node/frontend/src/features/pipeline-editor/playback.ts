// 再生の判定と計算（純粋。React にも時刻の取得にも依存しない。時刻は引数で受け取る）
import type { NodeRunState, RunResponse } from './pipeline.types'
import { isVideoOutput } from './pipelineGraph'

// fps が分からない・0 以下の動画で使う fps（FR-002）
const FALLBACK_FPS = 30

// 1 フレームの時間（ミリ秒）
export function frameIntervalMs(fps: number | undefined): number {
  const usable = fps !== undefined && Number.isFinite(fps) && fps > 0 ? fps : FALLBACK_FPS
  return 1000 / usable
}

// 次のフレームへ進めるまでに待つ時間。前に進めた時刻（または再生を始めた時刻）から 1/fps 秒より早くは進めない
export function nextAdvanceDelayMs(lastAdvanceAt: number, now: number, fps: number | undefined): number {
  return Math.max(0, lastAdvanceAt + frameIntervalMs(fps) - now)
}

export function isLastFrame(frameIndex: number, frameCount: number): boolean {
  return frameIndex >= frameCount - 1
}

// 表示している結果を、再生の判定に要る値だけに要約したもの
export type PlaybackOutcome = { ok: false } | { ok: true; videoInputFailed: boolean; fps: number | undefined }

type ShownResult = { ok: true; response: RunResponse } | { ok: false }

// 今の指定の結果（無ければ null）を要約する。動画入力ノードは 1 つまでなので、最初の 1 つを見る
export function playbackOutcome(videoNodeIds: string[], current: ShownResult | null): PlaybackOutcome | null {
  if (current === null) return null
  if (!current.ok) return { ok: false }
  const state: NodeRunState | undefined =
    videoNodeIds.length > 0 ? current.response.nodes[videoNodeIds[0]] : undefined
  const output = state?.status === 'ok' ? state.output : undefined
  return {
    ok: true,
    videoInputFailed: state?.status === 'error',
    fps: isVideoOutput(output) ? output.source.fps : undefined,
  }
}

// 結果が表示されたときに、次へ進むか止めるか（FR-003・FR-006）。
// 止めるのは問い合わせの失敗・動画入力の失敗・最後のフレームだけで、他のノードのエラーでは進む
export function playbackStep(frameIndex: number, frameCount: number, outcome: PlaybackOutcome): 'advance' | 'stop' {
  if (!outcome.ok || outcome.videoInputFailed || isLastFrame(frameIndex, frameCount)) {
    return 'stop'
  }
  return 'advance'
}

// 再生で進めたときに残す、前のフレームの結果（FR-007）
export type HeldResults = {
  graphKey: string
  results: Record<string, NodeRunState>
}

// 前の結果を表示に使うか。今のフレームの結果がまだ無く、グラフ（しきい値・ノード・接続）が残したときと
// 同じときだけ使う。使わないときは null。残した結果は、進めた先の結果が出たとき・グラフが変わったとき・
// 手でフレームを指定したとき・動画を切り替えたときに呼び出し側が消すので、ここでフレーム番号は比べない
export function heldResults(
  hasCurrent: boolean,
  held: HeldResults | null,
  graphKey: string,
): Record<string, NodeRunState> | null {
  if (hasCurrent || held === null || held.graphKey !== graphKey) return null
  return held.results
}
