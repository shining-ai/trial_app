import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { AnalysisPanel } from '../../../../src/features/pipeline-editor/AnalysisPanel'
import type { AnalysisStatus } from '../../../../src/features/pipeline-editor/analysis.types'

// プラン 02 の 5 章 F1・F2・F5
function status(overrides: Partial<AnalysisStatus>): AnalysisStatus {
  return { video: 'a.mp4', saved: null, running: null, failure: null, ...overrides }
}

function renderPanel(props: Partial<Parameters<typeof AnalysisPanel>[0]>) {
  const onStart = vi.fn()
  const onCancel = vi.fn()
  render(
    <AnalysisPanel
      video="a.mp4"
      frameCount={30}
      status={status({})}
      requestError={null}
      onStart={onStart}
      onCancel={onCancel}
      {...props}
    />,
  )
  return { onStart, onCancel }
}

describe('AnalysisPanel', () => {
  it('解析中は進捗と「中断」を出し、範囲の欄と「解析」を無効にし、「中断」で cancel を呼ぶ', () => {
    const { onCancel } = renderPanel({
      status: status({ running: { video: 'a.mp4', start: 0, end: 29, processed: 12, total: 30 } }),
    })

    expect(screen.getByTestId('analysis-progress').textContent).toBe('12 / 30 フレーム（40%）')
    expect(screen.getByTestId('analysis-start')).toBeDisabled()
    expect(screen.getByTestId('analysis-end')).toBeDisabled()
    expect(screen.getByTestId('analysis-run')).toBeDisabled()

    fireEvent.click(screen.getByTestId('analysis-cancel'))

    expect(onCancel).toHaveBeenCalledWith('a.mp4')
  })

  it('解析が失敗したら、失敗したフレーム番号と理由を表示する', () => {
    renderPanel({ status: status({ failure: { frameIndex: 120, code: 'video_unreadable' } }) })

    expect(screen.getByTestId('analysis-failure').textContent).toBe(
      'フレーム 120 で解析に失敗しました: 動画を読み込めません',
    )
  })

  it('総フレーム数をまだ知らない（動画が読めないなど）ときは「解析」を押せない', () => {
    renderPanel({ frameCount: undefined })

    expect(screen.getByTestId('analysis-run')).toBeDisabled()
  })
})
