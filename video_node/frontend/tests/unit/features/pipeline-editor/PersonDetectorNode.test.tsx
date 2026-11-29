import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import {
  PersonDetectorNode,
  type PersonDetectorNodeData,
} from '../../../../src/features/pipeline-editor/PersonDetectorNode'
import { personDetectorDefinition } from '../../../helpers/definitions'
import { renderNode } from '../../../helpers/renderNode'

function makeData(overrides: Partial<PersonDetectorNodeData> = {}): PersonDetectorNodeData {
  return {
    definition: personDetectorDefinition,
    params: { threshold: 0.5 },
    state: undefined,
    processing: false,
    inputMissing: false,
    preview: null,
    onParamChange: vi.fn(),
    ...overrides,
  }
}

const preview = {
  image: { jpegBase64: 'AAAA', width: 640, height: 360 },
  source: { width: 1280, height: 720 },
}

describe('PersonDetectorNode', () => {
  it('検出 2 件の検出数と信頼度を小数第 2 位で表示する', () => {
    renderNode(
      PersonDetectorNode,
      makeData({
        preview,
        state: {
          status: 'ok',
          output: {
            detections: [
              { box: [0, 0, 100, 100], confidence: 0.6667 },
              { box: [200, 200, 300, 300], confidence: 0.91 },
            ],
          },
        },
      }),
    )
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 2')
    const confidences = screen.getAllByTestId('detection-confidence').map((e) => e.textContent)
    expect(confidences).toEqual(['0.67', '0.91'])
    expect(screen.getAllByTestId('detection-box')).toHaveLength(2)
  })

  it('検出が空なら検出数 0・枠なしで画像を表示する（エラーにしない）', () => {
    renderNode(
      PersonDetectorNode,
      makeData({ preview, state: { status: 'ok', output: { detections: [] } } }),
    )
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 0')
    expect(screen.queryAllByTestId('detection-box')).toHaveLength(0)
    expect(screen.getByTestId('detection-image')).toBeInTheDocument()
    expect(screen.queryByTestId('node-status')).not.toBeInTheDocument()
  })

  it('しきい値を小数第 2 位で表示する（0.5 → 0.50、1 → 1.00）', () => {
    const { unmount } = renderNode(PersonDetectorNode, makeData({ params: { threshold: 0.5 } }))
    expect(screen.getByTestId('threshold-value')).toHaveTextContent('0.50')
    unmount()
    renderNode(PersonDetectorNode, makeData({ params: { threshold: 1 } }))
    expect(screen.getByTestId('threshold-value')).toHaveTextContent('1.00')
  })

  it('スライダーは定義の min・max・step を使い、操作で新しい値を通知する', () => {
    const onParamChange = vi.fn()
    renderNode(PersonDetectorNode, makeData({ onParamChange }))
    const slider = screen.getByTestId('threshold-slider')
    expect(slider).toHaveAttribute('min', '0.05')
    expect(slider).toHaveAttribute('max', '1')
    expect(slider).toHaveAttribute('step', '0.05')
    expect(slider).toHaveValue('0.5')
    fireEvent.change(slider, { target: { value: '0.7' } })
    expect(onParamChange).toHaveBeenCalledWith('n1', 'threshold', 0.7)
  })

  it('入力ポートと出力ポートを持つ', () => {
    renderNode(PersonDetectorNode, makeData())
    const node = screen.getByTestId('node-person_detector')
    expect(node).toContainElement(screen.getByTestId('port-in-image'))
    expect(node).toContainElement(screen.getByTestId('port-out-detections'))
  })

  it.each([
    ['上流でエラー', { status: 'upstream_error' as const }],
    ['入力が未接続', { status: 'unconnected' as const }],
    ['GPU が使えません', { status: 'error' as const, error: { code: 'gpu_unavailable' as const } }],
  ])('状態の文言「%s」を表示し、検出結果は出さない', (message, state) => {
    renderNode(PersonDetectorNode, makeData({ state }))
    expect(screen.getByTestId('node-status')).toHaveTextContent(message)
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })

  it('未知のエラー code は「不明なエラー」と表示する', () => {
    renderNode(
      PersonDetectorNode,
      makeData({ state: { status: 'error', error: { code: 'brand_new' as never } } }),
    )
    expect(screen.getByTestId('node-status')).toHaveTextContent('不明なエラー')
  })

  it('処理中は「処理中」を表示し、検出結果は出さない', () => {
    renderNode(PersonDetectorNode, makeData({ processing: true }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('処理中')
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })

  it('実行していないときに入力が未接続なら「入力が未接続」と表示する。処理中の表示が優先する', () => {
    renderNode(PersonDetectorNode, makeData({ inputMissing: true }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('入力が未接続')
  })
})
