import { fireEvent, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import {
  VideoInputNode,
  type VideoInputNodeData,
} from '../../../../src/features/pipeline-editor/VideoInputNode'
import { videoInputDefinition } from '../../../helpers/definitions'
import { renderNode } from '../../../helpers/renderNode'

function makeData(overrides: Partial<VideoInputNodeData> = {}): VideoInputNodeData {
  return {
    definition: videoInputDefinition,
    params: { video: 'a.mp4' },
    videos: ['a.mp4', 'b.mov'],
    state: undefined,
    processing: false,
    frameCountKnown: true,
    onParamChange: vi.fn(),
    ...overrides,
  }
}

describe('VideoInputNode', () => {
  it('動画一覧が空なら「動画がありません」と表示する', () => {
    renderNode(VideoInputNode, makeData({ videos: [], params: { video: null } }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('動画がありません')
  })

  it('動画が未選択なら「動画を選んでください」と表示する', () => {
    renderNode(VideoInputNode, makeData({ params: { video: null } }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('動画を選んでください')
  })

  it('総数をまだ知らない動画の実行中は「読み込み中」と表示する', () => {
    renderNode(VideoInputNode, makeData({ processing: true, frameCountKnown: false }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('読み込み中')
  })

  it('総数を取得済みの動画の実行中は「処理中」と表示する', () => {
    renderNode(VideoInputNode, makeData({ processing: true, frameCountKnown: true }))
    expect(screen.getByTestId('node-status')).toHaveTextContent('処理中')
  })

  it('選択肢は動画一覧の名前で、選択中の動画が選ばれている', () => {
    renderNode(VideoInputNode, makeData({ params: { video: 'b.mov' } }))
    const select = screen.getByTestId('video-select') as HTMLSelectElement
    const options = Array.from(select.options).map((o) => o.value)
    expect(options).toEqual(['', 'a.mp4', 'b.mov'])
    expect(select.value).toBe('b.mov')
  })

  it('動画を選ぶと名前を通知し、空の選択肢は null として通知する', () => {
    const onParamChange = vi.fn()
    renderNode(VideoInputNode, makeData({ onParamChange }))
    const select = screen.getByTestId('video-select')
    fireEvent.change(select, { target: { value: 'b.mov' } })
    expect(onParamChange).toHaveBeenLastCalledWith('n1', 'video', 'b.mov')
    fireEvent.change(select, { target: { value: '' } })
    expect(onParamChange).toHaveBeenLastCalledWith('n1', 'video', null)
  })

  it('成功したらフレーム画像を JPEG の data URL で表示する', () => {
    renderNode(
      VideoInputNode,
      makeData({
        state: {
          status: 'ok',
          output: {
            image: { jpegBase64: 'AAAA', width: 640, height: 360 },
            source: { width: 1280, height: 720, frameCount: 300, fps: 30 },
          },
        },
      }),
    )
    expect(screen.getByTestId('frame-image')).toHaveAttribute('src', 'data:image/jpeg;base64,AAAA')
    expect(screen.queryByTestId('node-status')).not.toBeInTheDocument()
  })

  it('エラーはその内容を表示し、画像は出さない', () => {
    renderNode(
      VideoInputNode,
      makeData({ state: { status: 'error', error: { code: 'video_unreadable' } } }),
    )
    expect(screen.getByTestId('node-status')).toHaveTextContent('動画を読み込めません')
    expect(screen.queryByTestId('frame-image')).not.toBeInTheDocument()
  })

  it('出力ポートを持つ', () => {
    renderNode(VideoInputNode, makeData())
    expect(screen.getByTestId('node-video_input')).toContainElement(screen.getByTestId('port-out-image'))
  })
})
