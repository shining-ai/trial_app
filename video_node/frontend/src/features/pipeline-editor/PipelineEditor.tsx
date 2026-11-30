// ノードエディタ本体。キャンバス・パレット・フレーム指定・解析のパネルを持ち、グラフ・フレーム・しきい値・動画・
// 解析の状態の変化で全ノードを「処理中」にしてから実行する。表示する結果は「今の指定」に対するものだけ。
// 解析の状態は動画を選んだとき・解析を始めた／中断したときに取り、走っている間は一定間隔で取り直す。
// 再生中は、今の指定の結果が出るたびに次のフレームへ進め、待つ間は前のフレームの結果を表示したままにする（playback.md）。
import {
  ReactFlow,
  useEdgesState,
  useNodesState,
  type Connection,
  type Edge,
  type Node,
  type NodeTypes,
  type OnNodesChange,
} from '@xyflow/react'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { ApiError } from '../../lib/api'
import { logError } from '../../lib/logger'
import { cancelAnalysis, fetchAnalysisStatus, startAnalysis } from './analysis.api'
import type { AnalysisStatus } from './analysis.types'
import { analysisRevision, isFrameProcessed } from './analysisState'
import { AnalysisPanel } from './AnalysisPanel'
import { canConnect, canPlaceNode } from './connection'
import { analysisRequestFailureMessage, requestFailureMessage } from './errorMessages'
import { FrameControl } from './FrameControl'
import { fetchNodeTypes, fetchVideoNames, graphErrorCodes, runPipeline } from './pipeline.api'
import type {
  GraphEdge,
  NodeRunState,
  NodeTypeDefinition,
  ParamValue,
  PipelineGraph,
  RunResponse,
} from './pipeline.types'
import { PersonDetectorNode, type PersonDetectorNodeData } from './PersonDetectorNode'
import { TrackerNode, type TrackerNodeData } from './TrackerNode'
import {
  collectFrameCounts,
  defaultParams,
  nodeView,
  placeNode,
  selectedVideos,
  videoParamChanged,
} from './pipelineGraph'
import { heldResults, playbackOutcome, type HeldResults } from './playback'
import { createRunScheduler, type RunOutcome } from './runScheduler'
import { usePlayback } from './usePlayback'
import { VideoInputNode, type VideoInputNodeData } from './VideoInputNode'

// 解析が走っている間に状態を取り直す間隔（ミリ秒）
const ANALYSIS_POLL_MS = 500

// ノード種別 → 表示コンポーネント。種別の増減に合わせてここだけを直す
const nodeTypes = {
  video_input: VideoInputNode,
  person_detector: PersonDetectorNode,
  tracker: TrackerNode,
} as unknown as NodeTypes

// 保存するノードの中身は params だけ。結果などの表示用の値は描画のたびに作る
type StoredData = { params: Record<string, ParamValue> }
type StoredNode = Node<StoredData>

export type InitialGraph = {
  nodes: { id: string; type: string; position: { x: number; y: number }; params: Record<string, ParamValue> }[]
  edges: GraphEdge[]
}

type Props = {
  // 最初から置いておくグラフ（画面の再読み込みで消える運用なので、通常は空）
  initialGraph?: InitialGraph
}

type RunSpec = {
  key: string
  frameIndex: number
  graph: PipelineGraph
  // ノード ID → 選択中の動画名（総フレーム数の記録に使う）
  videoNames: Record<string, string>
}

type Outcome = { key: string; ok: true; response: RunResponse } | { key: string; ok: false; error: unknown }

// E2E がデータ属性で数えられるよう、接続の <g> に testid を付ける
// （型定義は data-* を許さないため、型を経由して渡す）
const edgeDomAttributes = { 'data-testid': 'edge' } as unknown as Edge['domAttributes']

function makeEdge(edge: GraphEdge): Edge {
  return {
    id: `${edge.source}:${edge.sourcePort}->${edge.target}:${edge.targetPort}`,
    source: edge.source,
    sourceHandle: edge.sourcePort,
    target: edge.target,
    targetHandle: edge.targetPort,
    domAttributes: edgeDomAttributes,
  }
}

function toGraphEdge(edge: Edge): GraphEdge {
  return {
    source: edge.source,
    sourcePort: edge.sourceHandle ?? '',
    target: edge.target,
    targetPort: edge.targetHandle ?? '',
  }
}

export function PipelineEditor({ initialGraph }: Props) {
  const [definitions, setDefinitions] = useState<NodeTypeDefinition[] | null>(null)
  const [videos, setVideos] = useState<string[] | null>(null)
  const [loadError, setLoadError] = useState<string | null>(null)
  // ノードと接続の変更（移動・選択・削除）は React Flow の変更通知を専用のフックで反映する
  const [nodes, setNodes, onNodesChange] = useNodesState<StoredNode>(
    (initialGraph?.nodes ?? []).map((node) => ({
      id: node.id,
      type: node.type,
      position: node.position,
      data: { params: node.params },
    })),
  )
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>((initialGraph?.edges ?? []).map(makeEdge))
  const [frameIndex, setFrameIndex] = useState(0)
  // このページで総フレーム数を知っている動画（動画名 → 総数）
  const [frameCounts, setFrameCounts] = useState<Record<string, number>>({})
  const [outcome, setOutcome] = useState<Outcome | null>(null)
  const [nextNodeNumber, setNextNodeNumber] = useState(1)
  // 選んでいる動画の解析の状態（running は動画に関係なく全体）。未取得は null
  const [analysis, setAnalysis] = useState<AnalysisStatus | null>(null)
  const [analysisRequestError, setAnalysisRequestError] = useState<string | null>(null)
  const [analysisStarting, setAnalysisStarting] = useState(false)
  // 再生で進めたときに残す、前のフレームの結果（FR-007）
  const [held, setHeld] = useState<HeldResults | null>(null)

  const [scheduler] = useState(() =>
    createRunScheduler<RunSpec, RunResponse>({
      execute: (spec) => runPipeline({ frameIndex: spec.frameIndex, graph: spec.graph }),
      onOutcome: (result: RunOutcome<RunSpec, RunResponse>) => {
        if (result.ok) {
          setOutcome({ key: result.spec.key, ok: true, response: result.value })
          const counts = collectFrameCounts(result.spec.videoNames, result.value.nodes ?? {})
          setFrameCounts((previous) => ({ ...previous, ...counts }))
          return
        }
        setOutcome({ key: result.spec.key, ok: false, error: result.error })
        logError('pipeline.run', {
          frameIndex: result.spec.frameIndex,
          status: result.error instanceof ApiError ? result.error.status : undefined,
          codes: graphErrorCodes(result.error),
          err: result.error,
        })
      },
    }),
  )

  useEffect(() => {
    let cancelled = false
    fetchNodeTypes().then(
      (loaded) => {
        if (!cancelled) setDefinitions(loaded)
      },
      (error: unknown) => {
        logError('pipeline.fetchNodeTypes', { err: error })
        if (!cancelled) setLoadError(requestFailureMessage(error))
      },
    )
    fetchVideoNames().then(
      (loaded) => {
        if (!cancelled) setVideos(loaded)
      },
      (error: unknown) => {
        logError('pipeline.fetchVideos', { err: error })
        if (!cancelled) setLoadError(requestFailureMessage(error))
      },
    )
    return () => {
      cancelled = true
    }
  }, [])

  const graph = useMemo<PipelineGraph>(
    () => ({
      nodes: nodes.map((node) => ({ id: node.id, type: node.type ?? '', params: node.data.params })),
      edges: edges.map(toGraphEdge),
    }),
    [nodes, edges],
  )
  const videoNames = useMemo(() => selectedVideos(definitions, graph.nodes), [definitions, graph])
  const hasVideo = Object.keys(videoNames).length > 0
  const selectedVideo = Object.values(videoNames)[0]
  // 今の動画の状態だけを使う（取得中に動画を切り替えたときの古い応答を出さない）
  const currentAnalysis = analysis !== null && analysis.video === selectedVideo ? analysis : null
  const analysisRunning = currentAnalysis?.running ?? null
  // 結果に影響するグラフ（ノード・パラメータ・接続）。位置や選択は含めない
  const graphKey = useMemo(() => JSON.stringify(graph), [graph])
  // 実行の結果に影響する指定（解析の状態の変化と、今のフレームが処理済みかを含む）だけをキーにする
  const key = JSON.stringify({
    frameIndex,
    graph: graphKey,
    analysis: analysisRevision(currentAnalysis),
    processed: isFrameProcessed(currentAnalysis, selectedVideo, frameIndex),
  })

  // 動画を選んだら解析の状態を取る。走っている間と、取得に失敗したときは一定間隔で取り直す
  // （失敗しても前の状態のまま続ける）
  const pollRunning = analysisRunning !== null
  useEffect(() => {
    if (selectedVideo === undefined) {
      return
    }
    let cancelled = false
    let timer: ReturnType<typeof setTimeout> | undefined
    const load = () => {
      fetchAnalysisStatus(selectedVideo).then(
        (loaded) => {
          if (cancelled) return
          setAnalysis(loaded)
          if (loaded.running !== null) timer = setTimeout(load, ANALYSIS_POLL_MS)
        },
        (error: unknown) => {
          logError('analysis.fetchStatus', {
            status: error instanceof ApiError ? error.status : undefined,
            err: error,
          })
          // 通信の失敗・5xx（バックエンドの再起動中など）は、走っていないときも取れるまで取り直す。
          // 4xx は取り直しても同じ結果になるので止める
          const retryable = !(error instanceof ApiError) || error.status >= 500
          if (!cancelled && retryable) timer = setTimeout(load, ANALYSIS_POLL_MS)
        },
      )
    }
    load()
    return () => {
      cancelled = true
      if (timer !== undefined) clearTimeout(timer)
    }
  }, [selectedVideo, pollRunning])

  // 指定が変わったら実行を依頼する。動画が未選択なら実行しない。
  // 同じ指定を続けて依頼しない（描画のたびに graph が作り直されるため、キーで判定する）
  const requestedKey = useRef<string | null>(null)
  useEffect(() => {
    if (!hasVideo) {
      requestedKey.current = null
      return
    }
    if (requestedKey.current === key) {
      return
    }
    requestedKey.current = key
    scheduler.request({ key, frameIndex, graph, videoNames })
  }, [key, hasVideo, frameIndex, graph, videoNames, scheduler])

  // 表示する結果は今の指定（key）に対するものだけ。違えば「処理中」（古い結果を消す。FR-010）。
  // ただし再生で進めた直後は、次の結果が出るまで前のフレームの結果を表示する（playback.md FR-007）
  const current = outcome?.key === key ? outcome : null
  // 今のフレームの結果が出たら、残した結果は役目を終える（後で解析の状態の変化などで key が変わっても前のフレームへ戻さない）。
  // グラフが変わったときも捨てる（変えて元に戻しても、前のフレームの結果をまた出さない。FR-007 の但し書き）
  if (held !== null && (current !== null || held.graphKey !== graphKey)) {
    setHeld(null)
  }
  const heldView = heldResults(current !== null, held, graphKey)
  const processing = hasVideo && current === null && heldView === null
  const results: Record<string, NodeRunState> = current?.ok ? current.response.nodes : (heldView ?? {})
  const failureMessage = current && !current.ok ? requestFailureMessage(current.error) : null
  const message = loadError ?? failureMessage

  const frameCount = selectedVideo === undefined ? undefined : frameCounts[selectedVideo]

  // 再生で次のフレームへ進めるときに、いま表示している結果を残す。タイマーから呼ばれるので、最新の値は ref で読む
  const latestShown = useRef<HeldResults | null>(null)
  useEffect(() => {
    latestShown.current = current?.ok ? { graphKey, results: current.response.nodes } : null
  })
  const advanceTo = useCallback((next: number) => {
    setHeld(latestShown.current)
    setFrameIndex(next)
  }, [])
  const playback = usePlayback({
    frameIndex,
    frameCount,
    advanceTo,
    shownKey: current?.key ?? null,
    outcome: playbackOutcome(Object.keys(videoNames), current),
  })
  // 手でフレームを指定したら再生を止め、前の結果も残さない（FR-005）
  const handleManualFrame = (next: number) => {
    playback.stop()
    setHeld(null)
    setFrameIndex(next)
  }

  const handleStartAnalysis = (start: number, end: number) => {
    if (selectedVideo === undefined) return
    setAnalysisRequestError(null)
    setAnalysisStarting(true)
    startAnalysis({ video: selectedVideo, start, end })
      .then(setAnalysis, (error: unknown) => {
        logError('analysis.start', { status: error instanceof ApiError ? error.status : undefined, err: error })
        setAnalysisRequestError(analysisRequestFailureMessage(error))
      })
      .finally(() => setAnalysisStarting(false))
  }

  const handleCancelAnalysis = (video: string) => {
    setAnalysisRequestError(null)
    cancelAnalysis(video)
      .then((cancelled) =>
        // 別の動画の解析を止めたときは、今の動画の状態を取り直す
        cancelled.video === selectedVideo || selectedVideo === undefined
          ? cancelled
          : fetchAnalysisStatus(selectedVideo),
      )
      .then(setAnalysis, (error: unknown) => {
        logError('analysis.cancel', { status: error instanceof ApiError ? error.status : undefined, err: error })
        setAnalysisRequestError(analysisRequestFailureMessage(error))
      })
  }

  const addNode = (type: string) => {
    const definition = definitions?.find((item) => item.type === type)
    if (!definitions || !definition || !canPlaceNode(definitions, graph, type)) {
      return
    }
    const placed = placeNode(type, new Set(nodes.map((node) => node.id)), nextNodeNumber, nodes.length)
    setNextNodeNumber(placed.nextNumber)
    setNodes((previous) => [
      ...previous,
      { id: placed.id, type, position: placed.position, data: { params: defaultParams(definition) } },
    ])
  }

  const handleParamChange = (nodeId: string, paramId: string, value: ParamValue) => {
    const node = nodes.find((item) => item.id === nodeId)
    const definition = definitions?.find((item) => item.type === node?.type)
    setNodes((previous) =>
      previous.map((item) =>
        item.id === nodeId ? { ...item, data: { params: { ...item.data.params, [paramId]: value } } } : item,
      ),
    )
    // 動画を切り替えたらフレームは 0 に戻し、再生を止める（frame-preview.md FR-005・playback.md FR-005）
    if (node && videoParamChanged(definition, node.data.params, paramId, value)) {
      playback.stop()
      setHeld(null)
      setFrameIndex(0)
    }
  }

  const toCandidate = (connection: Connection | Edge) => ({
    source: connection.source,
    sourcePort: connection.sourceHandle ?? '',
    target: connection.target,
    targetPort: connection.targetHandle ?? '',
  })

  const isValidConnection = (connection: Connection | Edge) =>
    definitions !== null && canConnect(definitions, graph, toCandidate(connection))

  const handleConnect = (connection: Connection) => {
    const candidate = toCandidate(connection)
    if (definitions === null || !canConnect(definitions, graph, candidate)) {
      return
    }
    setEdges((previous) => [...previous, makeEdge(candidate)])
  }

  const viewNodes: Node[] = (definitions === null ? [] : nodes).map((node) => {
    const definition = definitions?.find((item) => item.type === node.type)
    if (!definition) {
      return node
    }
    // どの種別にも同じ形のデータを渡し、各コンポーネントが必要な項目だけを使う（種別名で分岐しない）
    const selectedName = videoNames[node.id]
    const data: VideoInputNodeData & PersonDetectorNodeData & TrackerNodeData = {
      definition,
      params: node.data.params,
      ...nodeView(definition, node.id, graph.edges, results, processing),
      videos,
      frameCountKnown: selectedName !== undefined && frameCounts[selectedName] !== undefined,
      // 解析が走っている間は（どの動画の解析でも）動画を切り替えられない（FR-005）
      // 開始の応答待ちの間も止める（応答前に切り替えると、走り始めた解析のロックが外れる）
      locked: analysisRunning !== null || analysisStarting,
      onParamChange: handleParamChange,
    }
    return { ...node, data }
  })

  return (
    <div className="pipeline-editor">
      <div className="pipeline-toolbar">
        <fieldset aria-label="ノードの一覧" disabled={definitions === null}>
          {definitions === null && !loadError && <span>読み込み中</span>}
          {definitions?.map((definition) => (
            <button
              key={definition.type}
              type="button"
              data-testid={`palette-${definition.type}`}
              disabled={!canPlaceNode(definitions, graph, definition.type)}
              onClick={() => addNode(definition.type)}
            >
              {definition.label}
            </button>
          ))}
        </fieldset>
        {frameCount !== undefined && (
          <FrameControl
            frameCount={frameCount}
            value={frameIndex}
            onChange={handleManualFrame}
            playing={playback.playing}
            onPlayToggle={playback.toggle}
            onStop={playback.stop}
          />
        )}
        {selectedVideo !== undefined && (
          <AnalysisPanel
            video={selectedVideo}
            frameCount={frameCount}
            status={currentAnalysis}
            requestError={analysisRequestError}
            starting={analysisStarting}
            onStart={handleStartAnalysis}
            onCancel={handleCancelAnalysis}
          />
        )}
        {message && (
          <div role="alert" className="pipeline-error">
            {message}
          </div>
        )}
      </div>
      <div className="pipeline-canvas">
        <ReactFlow
          nodes={viewNodes}
          edges={edges}
          nodeTypes={nodeTypes}
          onNodesChange={onNodesChange as OnNodesChange}
          onEdgesChange={onEdgesChange}
          onConnect={handleConnect}
          isValidConnection={isValidConnection}
          deleteKeyCode="Delete"
        />
      </div>
    </div>
  )
}
