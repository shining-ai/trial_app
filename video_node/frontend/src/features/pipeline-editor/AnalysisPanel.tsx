// 解析のパネル。範囲の 2 つの欄・「解析」・進捗と「中断」・保存済みの範囲・失敗の表示だけを受け持つ
// （状態の取得と API の呼び出しは PipelineEditor）
import { useState } from 'react'
import type { AnalysisStatus } from './analysis.types'
import { progressText } from './analysisState'
import { analysisFailureMessage, frameInputErrorMessage, rangeOrderErrorMessage } from './errorMessages'
import { parseRangeInput } from './rangeInput'

type Props = {
  video: string
  // undefined はまだ知らない（動画が読めないなど）。そのときは解析を始められない
  frameCount: number | undefined
  status: AnalysisStatus | null
  // 解析を始められなかったときの文言（別の解析が実行中など）
  requestError: string | null
  // 開始の要求の応答待ち（二度押しで 409 を出さないよう、その間は押せない）
  starting: boolean
  onStart: (start: number, end: number) => void
  onCancel: (video: string) => void
}

type Draft = { video: string; frameCount: number | undefined; start: string; end: string }

function defaultDraft(video: string, frameCount: number | undefined): Draft {
  return { video, frameCount, start: '0', end: frameCount === undefined ? '' : String(frameCount - 1) }
}

export function AnalysisPanel({ video, frameCount, status, requestError, starting, onStart, onCancel }: Props) {
  const [draft, setDraft] = useState<Draft>(() => defaultDraft(video, frameCount))
  // 動画を切り替えたら（または総数が分かったら）範囲を既定の 0〜総数 - 1 に戻す
  if (draft.video !== video || draft.frameCount !== frameCount) {
    setDraft(defaultDraft(video, frameCount))
  }

  const running = status?.running ?? null
  const ownRunning = running !== null && running.video === video ? running : null
  // 解析中は走っている範囲を出す
  const startText = ownRunning ? String(ownRunning.start) : draft.start
  const endText = ownRunning ? String(ownRunning.end) : draft.end
  const parsed = frameCount === undefined ? null : parseRangeInput(draft.start, draft.end, frameCount)
  const invalid = parsed !== null && !parsed.ok ? parsed : null
  const canStart = running === null && !starting && parsed !== null && parsed.ok

  return (
    <div className="analysis-panel">
      <label>
        開始
        <input
          type="text"
          inputMode="numeric"
          data-testid="analysis-start"
          aria-label="解析の開始フレーム"
          value={startText}
          disabled={running !== null}
          onChange={(event) => setDraft({ ...draft, start: event.target.value })}
        />
      </label>
      <label>
        終了
        <input
          type="text"
          inputMode="numeric"
          data-testid="analysis-end"
          aria-label="解析の終了フレーム"
          value={endText}
          disabled={running !== null}
          onChange={(event) => setDraft({ ...draft, end: event.target.value })}
        />
      </label>
      <button
        type="button"
        data-testid="analysis-run"
        disabled={!canStart}
        onClick={() => {
          if (parsed?.ok) onStart(parsed.start, parsed.end)
        }}
      >
        解析
      </button>
      {running === null && invalid && frameCount !== undefined && (
        <span data-testid="analysis-range-error" role="alert" className="frame-input-error">
          {invalid.start
            ? `開始: ${frameInputErrorMessage(invalid.start, frameCount)}`
            : invalid.end
              ? `終了: ${frameInputErrorMessage(invalid.end, frameCount)}`
              : rangeOrderErrorMessage()}
        </span>
      )}
      {ownRunning && <span data-testid="analysis-progress">{progressText(ownRunning)}</span>}
      {running && !ownRunning && (
        <span data-testid="analysis-other-progress">
          別の動画（{running.video}）を解析中: {progressText(running)}
        </span>
      )}
      {running && (
        <button type="button" data-testid="analysis-cancel" onClick={() => onCancel(running.video)}>
          中断
        </button>
      )}
      {status?.saved && (
        <span data-testid="analysis-saved">
          解析済み: フレーム {status.saved.start}〜{status.saved.end}
        </span>
      )}
      {status?.failure && (
        <span data-testid="analysis-failure" role="alert" className="pipeline-error">
          {analysisFailureMessage(status.failure.frameIndex, status.failure.code)}
        </span>
      )}
      {requestError && (
        <span data-testid="analysis-request-error" role="alert" className="pipeline-error">
          {requestError}
        </span>
      )}
    </div>
  )
}
