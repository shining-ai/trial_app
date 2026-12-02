// 再生の状態・時刻の取得・タイマーを閉じ込める層（副作用を持つ。判定と計算は playback.ts の純粋関数を呼ぶだけ）。
// 今の指定の結果が表示されたら（shownKey が null でなくなったら）、止めるか、1/fps 秒の下限を守って次のフレームへ進める
import { useCallback, useEffect, useRef, useState } from 'react'
import { nextAdvanceDelayMs, playbackStep, type PlaybackOutcome } from './playback'

type Args = {
  frameIndex: number
  // 総フレーム数。動画が選ばれていない・動画入力ノードが無い・未知なら undefined
  frameCount: number | undefined
  // 再生でフレームを進める（進めたフレーム番号を受け取る）
  advanceTo: (frameIndex: number) => void
  // 結果が表示されている指定のキー（未表示なら null）と、その結果の要約
  shownKey: string | null
  outcome: PlaybackOutcome | null
}

export function usePlayback({ frameIndex, frameCount, advanceTo, shownKey, outcome }: Args) {
  const [playing, setPlaying] = useState(false)
  // 前に進めた時刻（または再生を始めた時刻）。performance.now() の値
  const lastAdvanceAt = useRef(0)

  // 止める判定は描画中に行い、状態だけを合わせる（タイマーは playing を依存に持つ effect の後始末で外れる）。
  // 動画が無くなったとき（FR-005）と、表示された結果が止める条件に当たるとき（FR-003・FR-006）
  const step =
    shownKey !== null && outcome !== null && frameCount !== undefined
      ? playbackStep(frameIndex, frameCount, outcome)
      : null
  if (playing && (frameCount === undefined || step === 'stop')) {
    setPlaying(false)
  }

  const stop = useCallback(() => setPlaying(false), [])
  const toggle = useCallback(() => {
    if (!playing) lastAdvanceAt.current = performance.now()
    setPlaying(!playing)
  }, [playing])

  // 進める。effect の依存はプリミティブにする（無関係な再描画でタイマーを掛け直さない）
  const fps = outcome?.ok ? outcome.fps : undefined
  useEffect(() => {
    if (!playing || step !== 'advance') {
      return
    }
    const timer = setTimeout(
      () => {
        lastAdvanceAt.current = performance.now()
        advanceTo(frameIndex + 1)
      },
      nextAdvanceDelayMs(lastAdvanceAt.current, performance.now(), fps),
    )
    return () => clearTimeout(timer)
  }, [playing, step, shownKey, fps, frameIndex, advanceTo])

  return { playing, toggle, stop }
}
