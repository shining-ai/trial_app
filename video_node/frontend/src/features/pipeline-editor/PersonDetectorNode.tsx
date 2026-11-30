// 人物検出ノード。しきい値スライダー・検出数・信頼度・枠を重ねた画像・状態の表示だけを受け持つ
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { DetectionOverlay } from './DetectionOverlay'
import { inputMissingMessage, nodeStateMessage } from './errorMessages'
import type { ImageOutput, NodeRunState, NodeTypeDefinition, ParamValue } from './pipeline.types'
import { isDetectorOutput } from './pipelineGraph'
import type { Size } from './scaleBox'

export type PersonDetectorNodeData = {
  definition: NodeTypeDefinition
  params: Record<string, ParamValue>
  state: NodeRunState | undefined
  processing: boolean
  // 実行していないときに入力が未接続であることを知らせるか
  inputMissing: boolean
  // 上流の動画入力ノードの画像と元動画のサイズ。まだ無ければ null
  preview: { image: ImageOutput; source: Size } | null
  onParamChange: (nodeId: string, paramId: string, value: ParamValue) => void
}

export function PersonDetectorNode({ id, data }: NodeProps<Node<PersonDetectorNodeData>>) {
  const { definition, params, state, processing, inputMissing, preview, onParamChange } = data
  const thresholdParam = definition.params.find((param) => param.kind === 'number')
  const rawThreshold = thresholdParam ? params[thresholdParam.id] : null
  const threshold = typeof rawThreshold === 'number' ? rawThreshold : null

  let message: string | null = null
  if (processing) {
    message = '処理中'
  } else if (state) {
    message = nodeStateMessage(state)
  } else if (inputMissing) {
    message = inputMissingMessage()
  }

  const detections =
    !message && state?.status === 'ok' && isDetectorOutput(state.output) ? state.output.detections : null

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
      {thresholdParam?.kind === 'number' && threshold !== null && (
        <label className="pipeline-node-param">
          しきい値 <span data-testid="threshold-value">{threshold.toFixed(2)}</span>
          <input
            type="range"
            className="nodrag"
            data-testid="threshold-slider"
            min={thresholdParam.min}
            max={thresholdParam.max}
            step={thresholdParam.step}
            value={threshold}
            onChange={(event) => onParamChange(id, thresholdParam.id, Number(event.target.value))}
          />
        </label>
      )}
      {message && (
        <div data-testid="node-status" className="pipeline-node-status">
          {message}
        </div>
      )}
      {detections && (
        <>
          <div data-testid="detection-count">検出数 {detections.length}</div>
          <ul className="pipeline-node-confidences">
            {detections.map((detection, index) => (
              <li key={index} data-testid="detection-confidence">
                {detection.confidence.toFixed(2)}
              </li>
            ))}
          </ul>
          {preview && (
            <DetectionOverlay
              image={preview.image}
              source={preview.source}
              boxes={detections}
              imageTestId="detection-image"
              boxTestId="detection-box"
              alt="検出結果"
            />
          )}
        </>
      )}
    </div>
  )
}
