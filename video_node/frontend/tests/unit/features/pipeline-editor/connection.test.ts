import { describe, expect, it } from 'vitest'
import { canConnect, canPlaceNode } from '../../../../src/features/pipeline-editor/connection'
import type { NodeTypeDefinition, PipelineGraph } from '../../../../src/features/pipeline-editor/pipeline.types'

// テスト用の定義。値はテスト内に直接書く（実装の定数を期待値にしない）
const definitions: NodeTypeDefinition[] = [
  {
    type: 'video_input',
    label: '動画入力',
    maxInstances: 1,
    inputs: [],
    outputs: [{ id: 'image', dataType: 'image' }],
    params: [{ id: 'video', kind: 'video' }],
  },
  {
    type: 'person_detector',
    label: '人物検出',
    maxInstances: null,
    inputs: [{ id: 'image', dataType: 'image', maxConnections: 1 }],
    outputs: [{ id: 'detections', dataType: 'detections' }],
    params: [{ id: 'threshold', kind: 'number', min: 0, max: 1, step: 0.05, default: 0.5 }],
  },
  {
    type: 'image_relay',
    label: '画像中継（テスト用）',
    maxInstances: null,
    inputs: [{ id: 'image', dataType: 'image', maxConnections: 2 }],
    outputs: [{ id: 'image', dataType: 'image' }],
    params: [],
  },
]

const node = (id: string, type: string) => ({ id, type, params: {} })

describe('canConnect（接続の可否）', () => {
  it('同じ dataType の出力と入力は接続できる（image → image）', () => {
    const graph: PipelineGraph = {
      nodes: [node('v1', 'video_input'), node('r1', 'image_relay')],
      edges: [],
    }
    expect(
      canConnect(definitions, graph, { source: 'v1', sourcePort: 'image', target: 'r1', targetPort: 'image' }),
    ).toBe(true)
  })

  it('dataType が違う出力と入力は接続できない（detections → image）', () => {
    const graph: PipelineGraph = {
      nodes: [node('d1', 'person_detector'), node('r1', 'image_relay')],
      edges: [],
    }
    expect(
      canConnect(definitions, graph, { source: 'd1', sourcePort: 'detections', target: 'r1', targetPort: 'image' }),
    ).toBe(false)
  })

  it('同じノードの出力を同じノードの入力へつなぐ自己接続はできない', () => {
    const graph: PipelineGraph = {
      nodes: [node('r1', 'image_relay')],
      edges: [],
    }
    expect(
      canConnect(definitions, graph, { source: 'r1', sourcePort: 'image', target: 'r1', targetPort: 'image' }),
    ).toBe(false)
  })

  it('入力の既存接続数が maxConnections（1）に達していれば、別の出力からも接続できない', () => {
    const graph: PipelineGraph = {
      nodes: [node('v1', 'video_input'), node('r0', 'image_relay'), node('d1', 'person_detector')],
      edges: [{ source: 'v1', sourcePort: 'image', target: 'd1', targetPort: 'image' }],
    }
    expect(
      canConnect(definitions, graph, { source: 'r0', sourcePort: 'image', target: 'd1', targetPort: 'image' }),
    ).toBe(false)
  })

  it('入力の既存接続数が maxConnections（2）未満なら接続できる（1 本あるとき 2 本目は可）', () => {
    const graph: PipelineGraph = {
      nodes: [node('v1', 'video_input'), node('r0', 'image_relay'), node('r1', 'image_relay')],
      edges: [{ source: 'r0', sourcePort: 'image', target: 'r1', targetPort: 'image' }],
    }
    expect(
      canConnect(definitions, graph, { source: 'v1', sourcePort: 'image', target: 'r1', targetPort: 'image' }),
    ).toBe(true)
  })

  it('定義にないポートへの接続はできない', () => {
    const graph: PipelineGraph = {
      nodes: [node('v1', 'video_input'), node('r1', 'image_relay')],
      edges: [],
    }
    expect(
      canConnect(definitions, graph, { source: 'v1', sourcePort: 'image', target: 'r1', targetPort: 'missing' }),
    ).toBe(false)
  })
})

describe('canPlaceNode（ノードを置けるか）', () => {
  it('maxInstances が 1 の種別は、既に 1 つあると置けない', () => {
    const graph: PipelineGraph = { nodes: [node('v1', 'video_input')], edges: [] }
    expect(canPlaceNode(definitions, graph, 'video_input')).toBe(false)
  })

  it('maxInstances が 1 の種別は、1 つもなければ置ける', () => {
    const graph: PipelineGraph = { nodes: [node('d1', 'person_detector')], edges: [] }
    expect(canPlaceNode(definitions, graph, 'video_input')).toBe(true)
  })

  it('maxInstances が null の種別は、既に複数あっても置ける', () => {
    const graph: PipelineGraph = {
      nodes: [node('d1', 'person_detector'), node('d2', 'person_detector'), node('d3', 'person_detector')],
      edges: [],
    }
    expect(canPlaceNode(definitions, graph, 'person_detector')).toBe(true)
  })

  it('定義にない種別は置けない', () => {
    const graph: PipelineGraph = { nodes: [], edges: [] }
    expect(canPlaceNode(definitions, graph, 'unknown_type')).toBe(false)
  })
})
