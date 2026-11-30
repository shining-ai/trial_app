// バックエンドの API（GET /api/node-types・GET /api/videos・POST /api/pipeline/run）の形を写す型。
// ノード種別・dataType・エラー code の値はバックエンドが決める（ADR-0001）。画面はこの型で受け取るだけ。

// --- 定義（GET /api/node-types） ---

// 値の名前（"image" など）はバックエンドの定義が持つ。ここでは特定の値を列挙しない。
export type DataType = string

export type InputPortDefinition = {
  id: string
  dataType: DataType
  maxConnections: number
}

export type OutputPortDefinition = {
  id: string
  dataType: DataType
}

export type ParamDefinition =
  | { id: string; kind: 'video' }
  | { id: string; kind: 'number'; min: number; max: number; step: number; default: number }

export type NodeTypeDefinition = {
  type: string
  label: string
  // null は上限なし
  maxInstances: number | null
  inputs: InputPortDefinition[]
  outputs: OutputPortDefinition[]
  params: ParamDefinition[]
}

// --- 動画一覧（GET /api/videos） ---

export type VideoListResponse = {
  videos: { name: string }[]
}

// --- グラフと実行（POST /api/pipeline/run） ---

export type ParamValue = string | number | null

export type GraphNode = {
  id: string
  type: string
  params: Record<string, ParamValue>
}

export type GraphEdge = {
  source: string
  sourcePort: string
  target: string
  targetPort: string
}

export type PipelineGraph = {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export type RunRequest = {
  frameIndex: number
  graph: PipelineGraph
}

export type NodeStatus = 'ok' | 'error' | 'upstream_error' | 'unconnected'

// ノードの error.code と、400 の応答で返るグラフの意味の不正の code。値の一覧はバックエンドが持つ（ADR-0001）。
// 画面は文言の対応表（errorMessages）で引き、知らない code は「不明なエラー」として扱う
export type NodeErrorCode = string
export type GraphErrorCode = string

export type ImageOutput = {
  jpegBase64: string
  width: number
  height: number
}

export type VideoInputOutput = {
  image: ImageOutput
  source: { width: number; height: number; frameCount: number; fps: number }
}

// box は元動画の座標 [x1, y1, x2, y2]
export type Detection = {
  box: [number, number, number, number]
  confidence: number
}

export type PersonDetectorOutput = {
  detections: Detection[]
}

// box と confidence は追跡に対応づいた検出の値（box は元動画の座標）。trackId は 1 以上
export type Track = {
  box: [number, number, number, number]
  trackId: number
  confidence: number
}

// tracks は trackId の昇順
export type TrackerOutput = {
  tracks: Track[]
}

export type NodeRunState = {
  status: NodeStatus
  error?: { code: NodeErrorCode }
  output?: VideoInputOutput | PersonDetectorOutput | TrackerOutput
}

export type RunResponse = {
  runId: string
  nodes: Record<string, NodeRunState>
}

export type GraphValidationError = {
  errors: { code: GraphErrorCode; nodeId?: string }[]
}
