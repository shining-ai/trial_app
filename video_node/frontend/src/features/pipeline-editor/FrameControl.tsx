// フレームの指定（スライダー・番号入力・前後 1 フレームの送り）と、再生・停止のボタン。
// 不正な入力は欄にエラーを出すだけで通知しない（直前の結果を残すため）。
import { useState } from 'react'
import { frameInputErrorMessage } from './errorMessages'
import { parseFrameInput } from './frameInput'
import { isLastFrame } from './playback'

type Props = {
  frameCount: number
  value: number
  onChange: (frameIndex: number) => void
  playing: boolean
  onPlayToggle: () => void
  // 再生を止めるだけ（切り替えではない）
  onStop: () => void
}

export function FrameControl({ frameCount, value, onChange, playing, onPlayToggle, onStop }: Props) {
  const [text, setText] = useState(String(value))
  const [error, setError] = useState<string | null>(null)
  const [syncedValue, setSyncedValue] = useState(value)

  // 外から値が変わったら（スライダー・送り・動画の切り替え）入力欄の表示とエラーを合わせる
  if (syncedValue !== value) {
    setSyncedValue(value)
    setText(String(value))
    setError(null)
  }

  const handleInput = (input: string) => {
    // 再生中に欄へ書き始めたら、値が不正（入力の途中）でも先に止める。止めないと次のフレームで入力中の文字が
    // 上書きされ、意図しない番号へ飛ぶ（playback.md FR-005）
    if (playing) onStop()
    setText(input)
    const result = parseFrameInput(input, frameCount)
    if (!result.ok) {
      setError(frameInputErrorMessage(result.reason, frameCount))
      return
    }
    setError(null)
    onChange(result.value)
  }

  return (
    <div className="frame-control">
      <button
        type="button"
        data-testid="playback-toggle"
        disabled={!playing && isLastFrame(value, frameCount)}
        onClick={onPlayToggle}
      >
        {playing ? '停止' : '再生'}
      </button>
      <button type="button" data-testid="frame-prev" disabled={value <= 0} onClick={() => onChange(value - 1)}>
        前へ
      </button>
      <input
        type="range"
        data-testid="frame-slider"
        aria-label="フレーム"
        min={0}
        max={frameCount - 1}
        step={1}
        value={value}
        onChange={(event) => onChange(Number(event.target.value))}
      />
      <button
        type="button"
        data-testid="frame-next"
        disabled={isLastFrame(value, frameCount)}
        onClick={() => onChange(value + 1)}
      >
        次へ
      </button>
      <input
        type="text"
        inputMode="numeric"
        data-testid="frame-input"
        aria-label="フレーム番号"
        value={text}
        onChange={(event) => handleInput(event.target.value)}
      />
      <span>/ {frameCount - 1}</span>
      {error && (
        <span data-testid="frame-input-error" role="alert" className="frame-input-error">
          {error}
        </span>
      )}
    </div>
  )
}
