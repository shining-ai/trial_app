// グラフ・定義・実行結果から、エディタが使う値を作る純粋関数（React に依存しない）。
// ノード種別名は直書きせず、定義（params の kind・inputs）だけを見る（ADR-0001）。
import type {
  GraphEdge,
  GraphNode,
  ImageOutput,
  NodeRunState,
  NodeTypeDefinition,
  ParamValue,
  PersonDetectorOutput,
  TrackerOutput,
  VideoInputOutput,
} from './pipeline.types'
import type { Size } from './scaleBox'

// 新しいノードの params。数値は定義の default、動画は未選択（null）
export function defaultParams(definition: NodeTypeDefinition): Record<string, ParamValue> {
  const params: Record<string, ParamValue> = {}
  for (const param of definition.params) {
    params[param.id] = param.kind === 'number' ? param.default : null
  }
  return params
}

export function isVideoOutput(output: NodeRunState['output']): output is VideoInputOutput {
  return output !== undefined && 'image' in output && 'source' in output
}

export function isDetectorOutput(output: NodeRunState['output']): output is PersonDetectorOutput {
  return output !== undefined && 'detections' in output
}

export function isTrackerOutput(output: NodeRunState['output']): output is TrackerOutput {
  return output !== undefined && 'tracks' in output
}

function videoParamId(definition: NodeTypeDefinition | undefined): string | undefined {
  return definition?.params.find((param) => param.kind === 'video')?.id
}

// 選択中の動画（ノード ID → 動画名）。定義の取得前は空
export function selectedVideos(
  definitions: NodeTypeDefinition[] | null,
  nodes: GraphNode[],
): Record<string, string> {
  const result: Record<string, string> = {}
  for (const node of nodes) {
    const paramId = videoParamId(definitions?.find((definition) => definition.type === node.type))
    const value = paramId === undefined ? null : node.params[paramId]
    if (typeof value === 'string') {
      result[node.id] = value
    }
  }
  return result
}

// 実行結果から、成功した動画ノードの総フレーム数を動画名ごとに集める
export function collectFrameCounts(
  videoNames: Record<string, string>,
  results: Record<string, NodeRunState>,
): Record<string, number> {
  const counts: Record<string, number> = {}
  for (const [nodeId, videoName] of Object.entries(videoNames)) {
    const state = results[nodeId]
    if (state?.status === 'ok' && isVideoOutput(state.output)) {
      counts[videoName] = state.output.source.frameCount
    }
  }
  return counts
}

const NODE_COLUMNS = 3
const NODE_ORIGIN = 40
const NODE_STEP_X = 340
const NODE_STEP_Y = 360

// 新しいノードの ID（使われていない最小の「種別-番号」）と位置（3 列で折り返す）
export function placeNode(
  type: string,
  existingIds: ReadonlySet<string>,
  nextNumber: number,
  nodeCount: number,
): { id: string; nextNumber: number; position: { x: number; y: number } } {
  let number = nextNumber
  while (existingIds.has(`${type}-${number}`)) {
    number += 1
  }
  return {
    id: `${type}-${number}`,
    nextNumber: number + 1,
    position: {
      x: NODE_ORIGIN + (nodeCount % NODE_COLUMNS) * NODE_STEP_X,
      y: NODE_ORIGIN + Math.floor(nodeCount / NODE_COLUMNS) * NODE_STEP_Y,
    },
  }
}

// 動画を切り替える変更か（切り替えたらフレームを 0 に戻す。FR-005）
export function videoParamChanged(
  definition: NodeTypeDefinition | undefined,
  params: Record<string, ParamValue>,
  paramId: string,
  value: ParamValue,
): boolean {
  return videoParamId(definition) === paramId && params[paramId] !== value
}

export type NodeView = {
  // undefined は結果なし（実行前・古い結果を消した直後）
  state: NodeRunState | undefined
  processing: boolean
  // 実行していない（結果も処理中も無い）ときに、入力が未接続であることを知らせるか
  inputMissing: boolean
  // 入力につながった上流の動画の画像と元動画のサイズ。無ければ null
  preview: { image: ImageOutput; source: Size } | null
}

// ノードに渡す表示用の状態。
// 状態（unconnected など）の判定はサーバーの実行 1 箇所にあり（ADR-0001）、ここでは作らない。
// ただし動画が未選択などで実行しないときは状態が届かないので、入力に接続が無いことを
// 表示用の印（inputMissing）として渡し、「入力が未接続」を出せるようにする（FR-010）
export function nodeView(
  definition: NodeTypeDefinition,
  nodeId: string,
  edges: GraphEdge[],
  results: Record<string, NodeRunState>,
  processing: boolean,
): NodeView {
  const incoming = edges.filter((edge) => edge.target === nodeId)
  const state = results[nodeId]
  const notRun = !processing && state === undefined
  const upstream = upstreamVideoOutput(nodeId, edges, results)
  return {
    state,
    processing,
    inputMissing:
      notRun && definition.inputs.some((input) => !incoming.some((edge) => edge.targetPort === input.id)),
    preview: upstream ? { image: upstream.image, source: upstream.source } : null,
  }
}

// 上流をたどって最初に見つかった動画入力の出力（追跡ノードの上流は人物検出なので、2 段以上さかのぼる）
function upstreamVideoOutput(
  nodeId: string,
  edges: GraphEdge[],
  results: Record<string, NodeRunState>,
): VideoInputOutput | undefined {
  const visited = new Set([nodeId])
  let frontier = [nodeId]
  while (frontier.length > 0) {
    const next: string[] = []
    for (const edge of edges) {
      if (!frontier.includes(edge.target) || visited.has(edge.source)) continue
      const output = results[edge.source]?.output
      if (isVideoOutput(output)) return output
      visited.add(edge.source)
      next.push(edge.source)
    }
    frontier = next
  }
  return undefined
}
