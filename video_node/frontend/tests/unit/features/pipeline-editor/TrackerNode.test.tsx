// 追跡ノードの表示（tracking.md FR-003・FR-005。プラン 03 の 5 章 F1）
import { screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { TrackerNode, type TrackerNodeData } from '../../../../src/features/pipeline-editor/TrackerNode'
import { trackerDefinition } from '../../../helpers/definitions'
import { renderNode } from '../../../helpers/renderNode'

function makeData(overrides: Partial<TrackerNodeData> = {}): TrackerNodeData {
  return {
    definition: trackerDefinition,
    params: {},
    state: undefined,
    processing: false,
    inputMissing: false,
    preview: {
      image: { jpegBase64: 'AAAA', width: 640, height: 360 },
      source: { width: 1280, height: 720 },
    },
    onParamChange: vi.fn(),
    ...overrides,
  }
}

describe('TrackerNode', () => {
  it('追跡の結果があれば追跡数と各枠の「ID n」を画像に重ね、解析中なら「解析中」だけを出す', () => {
    const { unmount } = renderNode(
      TrackerNode,
      makeData({
        state: {
          status: 'ok',
          output: {
            tracks: [
              { box: [0, 0, 100, 200], trackId: 1, confidence: 0.9 },
              { box: [600, 100, 700, 300], trackId: 2, confidence: 0.8 },
            ],
          },
        },
      }),
    )
    expect(screen.getByTestId('track-count')).toHaveTextContent('追跡数 2')
    expect(screen.getAllByTestId('track-label').map((e) => e.textContent)).toEqual(['ID 1', 'ID 2'])
    expect(screen.getAllByTestId('track-box')).toHaveLength(2)
    expect(screen.getByTestId('track-image')).toBeInTheDocument()
    expect(screen.queryByTestId('node-status')).not.toBeInTheDocument()
    unmount()

    renderNode(TrackerNode, makeData({ state: { status: 'error', error: { code: 'analysis_in_progress' } } }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('解析中')
    expect(screen.queryByTestId('track-count')).not.toBeInTheDocument()
    expect(screen.queryByTestId('track-box')).not.toBeInTheDocument()
  })
})
