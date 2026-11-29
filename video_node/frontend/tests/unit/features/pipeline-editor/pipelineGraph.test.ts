import { describe, expect, it } from 'vitest'
import {
  collectFrameCounts,
  defaultParams,
  isDetectorOutput,
  isVideoOutput,
  nodeView,
  placeNode,
  selectedVideos,
  videoParamChanged,
} from '../../../../src/features/pipeline-editor/pipelineGraph'
import type { GraphEdge, GraphNode, NodeRunState } from '../../../../src/features/pipeline-editor/pipeline.types'
import { personDetectorDefinition, videoInputDefinition } from '../../../helpers/definitions'

const definitions = [videoInputDefinition, personDetectorDefinition]
const edge: GraphEdge = { source: 'v', sourcePort: 'image', target: 'd', targetPort: 'image' }
const videoOutput = {
  image: { jpegBase64: 'AAAA', width: 640, height: 360 },
  source: { width: 1280, height: 720, frameCount: 30, fps: 30 },
}

describe('defaultParams（新しいノードの params）', () => {
  it('数値は定義の default、動画は null にする', () => {
    expect(defaultParams(personDetectorDefinition)).toEqual({ threshold: 0.5 })
    expect(defaultParams(videoInputDefinition)).toEqual({ video: null })
  })
})

describe('selectedVideos（選択中の動画）', () => {
  it('kind が video の param に文字列が入ったノードだけを、ノード ID → 動画名で返す', () => {
    const nodes: GraphNode[] = [
      { id: 'v', type: 'video_input', params: { video: 'a.mp4' } },
      { id: 'd', type: 'person_detector', params: { threshold: 0.5 } },
    ]
    expect(selectedVideos(definitions, nodes)).toEqual({ v: 'a.mp4' })
  })

  it('未選択（null）や定義の取得前は空にする', () => {
    const nodes = [{ id: 'v', type: 'video_input', params: { video: null } }]
    expect(selectedVideos(definitions, nodes)).toEqual({})
    expect(selectedVideos(null, [{ id: 'v', type: 'video_input', params: { video: 'a.mp4' } }])).toEqual({})
  })
})

describe('isVideoOutput / isDetectorOutput（出力の見分け）', () => {
  it('画像と元動画の情報を持つ出力だけを動画入力の出力とみなす', () => {
    expect(isVideoOutput(videoOutput)).toBe(true)
    expect(isVideoOutput({ detections: [] })).toBe(false)
    expect(isVideoOutput(undefined)).toBe(false)
  })

  it('detections を持つ出力だけを人物検出の出力とみなす', () => {
    expect(isDetectorOutput({ detections: [] })).toBe(true)
    expect(isDetectorOutput(videoOutput)).toBe(false)
    expect(isDetectorOutput(undefined)).toBe(false)
  })
})

describe('collectFrameCounts（応答から総フレーム数を集める）', () => {
  it('成功した動画ノードの総数を動画名ごとに返し、失敗したノードは含めない', () => {
    const nodes: Record<string, NodeRunState> = {
      v: { status: 'ok', output: videoOutput },
      w: { status: 'error', error: { code: 'video_unreadable' } },
    }
    expect(collectFrameCounts({ v: 'a.mp4', w: 'b.mp4' }, nodes)).toEqual({ 'a.mp4': 30 })
  })

  it('応答にノードが無くても例外にせず空を返す', () => {
    expect(collectFrameCounts({ v: 'a.mp4' }, {})).toEqual({})
  })
})

describe('placeNode（新しいノードの ID と位置）', () => {
  it('使われていない最小の番号で「種別-番号」の ID を作り、次の番号を返す', () => {
    const placed = placeNode('person_detector', new Set(['person_detector-1', 'person_detector-2']), 1, 2)
    expect(placed.id).toBe('person_detector-3')
    expect(placed.nextNumber).toBe(4)
  })

  it('3 列で折り返して並べる（4 つ目は 1 つ目の真下）', () => {
    const at = (count: number) => placeNode('video_input', new Set(), 1, count).position
    expect(at(1).y).toBe(at(0).y)
    expect(at(1).x).toBeGreaterThan(at(0).x)
    expect(at(2).x).toBeGreaterThan(at(1).x)
    expect(at(3).x).toBe(at(0).x)
    expect(at(3).y).toBeGreaterThan(at(0).y)
  })
})

describe('videoParamChanged（動画の切り替えか）', () => {
  it('kind が video の param の値が変わったときだけ真', () => {
    expect(videoParamChanged(videoInputDefinition, { video: 'a.mp4' }, 'video', 'b.mp4')).toBe(true)
    expect(videoParamChanged(videoInputDefinition, { video: 'a.mp4' }, 'video', 'a.mp4')).toBe(false)
    expect(videoParamChanged(personDetectorDefinition, { threshold: 0.5 }, 'threshold', 0.7)).toBe(false)
    expect(videoParamChanged(undefined, { video: 'a.mp4' }, 'video', 'b.mp4')).toBe(false)
  })
})

describe('nodeView（ノードに渡す表示用の状態）', () => {
  const okResults: Record<string, NodeRunState> = {
    v: { status: 'ok', output: videoOutput },
    d: { status: 'ok', output: { detections: [] } },
  }

  it('実行していない（結果も処理中も無い）ときに入力が未接続なら inputMissing を立て、状態は作らない', () => {
    expect(nodeView(personDetectorDefinition, 'd', [], {}, false)).toEqual({
      state: undefined,
      processing: false,
      inputMissing: true,
      preview: null,
    })
  })

  it('処理中や結果があるときは inputMissing を立てず、サーバーの状態をそのまま渡す', () => {
    expect(nodeView(personDetectorDefinition, 'd', [], {}, true).inputMissing).toBe(false)
    const unconnected: Record<string, NodeRunState> = { d: { status: 'unconnected' } }
    expect(nodeView(personDetectorDefinition, 'd', [], unconnected, false)).toEqual({
      state: { status: 'unconnected' },
      processing: false,
      inputMissing: false,
      preview: null,
    })
  })

  it('接続されたノードは結果と処理中をそのまま渡し、上流の動画の画像を preview にする', () => {
    expect(nodeView(personDetectorDefinition, 'd', [edge], okResults, false)).toEqual({
      state: okResults.d,
      processing: false,
      inputMissing: false,
      preview: { image: videoOutput.image, source: videoOutput.source },
    })
  })

  it('上流の結果がまだ無ければ preview は null', () => {
    expect(nodeView(personDetectorDefinition, 'd', [edge], {}, true).preview).toBeNull()
  })

  it('入力を持たないノードは inputMissing にならない', () => {
    expect(nodeView(videoInputDefinition, 'v', [], {}, false).inputMissing).toBe(false)
  })
})
