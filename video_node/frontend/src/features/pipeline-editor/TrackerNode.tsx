// 追跡ノード。追跡数・追跡 ID を重ねた画像・状態の表示だけを受け持つ（パラメータは持たない）
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { DetectionOverlay } from './DetectionOverlay'
import { inputMissingMessage, nodeStateMessage } from './errorMessages'
import type { ImageOutput, NodeRunState, NodeTypeDefinition, ParamValue } from './pipeline.types'
import { isTrackerOutput } from './pipelineGraph'
import type { Size } from './scaleBox'

export type TrackerNodeData = {
  definition: NodeTypeDefinition
  params: Record<string, ParamValue>
  state: NodeRunState | undefined
  processing: boolean
  // 実行していないときに入力が未接続であることを知らせるか
  inputMissing: boolean
  // 上流をたどった動画入力ノードの画像と元動画のサイズ。まだ無ければ null
  preview: { image: ImageOutput; source: Size } | null
  onParamChange: (nodeId: string, paramId: string, value: ParamValue) => void
}

export function TrackerNode({ data }: NodeProps<Node<TrackerNodeData>>) {
  const { definition, state, processing, inputMissing, preview } = data

  let message: string | null = null
  if (processing) {
    message = '処理中'
  } else if (state) {
    message = nodeStateMessage(state)
  } else if (inputMissing) {
    message = inputMissingMessage()
  }

  const tracks = !message && state?.status === 'ok' && isTrackerOutput(state.output) ? state.output.tracks : null

  return (
    <div data-testid={`node-${definition.type}`} className="pipeline-node">
      <div className="pipeline-node-title">{definition.label}</div>
      {definition.inputs.map((port) => (
        <Handle
          key={port.id}
          type="target"
          position={Position.Left}
          id={port.id}
          data-testid={`port-in-${port.id}`}
        />
      ))}
      {definition.outputs.map((port) => (
        <Handle
          key={port.id}
          type="source"
          position={Position.Right}
          id={port.id}
          data-testid={`port-out-${port.id}`}
        />
      ))}
      {message && (
        <div data-testid="node-status" className="pipeline-node-status">
          {message}
        </div>
      )}
      {tracks && (
        <>
          <div data-testid="track-count">追跡数 {tracks.length}</div>
          {preview && (
            <DetectionOverlay
              image={preview.image}
              source={preview.source}
              boxes={tracks}
              labels={tracks.map((track) => `ID ${track.trackId}`)}
              imageTestId="track-image"
              boxTestId="track-box"
              labelTestId="track-label"
              alt="追跡結果"
            />
          )}
        </>
      )}
    </div>
  )
}
