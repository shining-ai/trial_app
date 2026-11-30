// プラン 3 章の GET /api/node-types の値をそのまま写したテスト用の定義。
// 実装側の定数は import せず、期待値の出典をプランにする。
import type { NodeTypeDefinition } from '../../src/features/pipeline-editor/pipeline.types'

export const videoInputDefinition: NodeTypeDefinition = {
  type: 'video_input',
  label: '動画入力',
  maxInstances: 1,
  inputs: [],
  outputs: [{ id: 'image', dataType: 'image' }],
  params: [{ id: 'video', kind: 'video' }],
}

export const personDetectorDefinition: NodeTypeDefinition = {
  type: 'person_detector',
  label: '人物検出',
  maxInstances: null,
  inputs: [{ id: 'image', dataType: 'image', maxConnections: 1 }],
  outputs: [{ id: 'detections', dataType: 'detections' }],
  params: [{ id: 'threshold', kind: 'number', min: 0.05, max: 1, step: 0.05, default: 0.5 }],
}

export const trackerDefinition: NodeTypeDefinition = {
  type: 'tracker',
  label: '追跡',
  maxInstances: null,
  inputs: [{ id: 'detections', dataType: 'detections', maxConnections: 1 }],
  outputs: [{ id: 'tracks', dataType: 'tracks' }],
  params: [],
}
