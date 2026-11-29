// 動画入力ノード。動画の選択とフレーム画像・状態の表示だけを受け持つ（実行の判断は PipelineEditor）
import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'
import { errorCodeMessage, nodeStateMessage } from './errorMessages'
import type { NodeRunState, NodeTypeDefinition, ParamValue } from './pipeline.types'
import { isVideoOutput } from './pipelineGraph'

export type VideoInputNodeData = {
  definition: NodeTypeDefinition
  params: Record<string, ParamValue>
  // null は一覧の取得前
  videos: string[] | null
  // undefined は結果なし（実行前・古い結果を消した直後）
  state: NodeRunState | undefined
  processing: boolean
  // このページで選択中の動画の総フレーム数をすでに知っているか
  frameCountKnown: boolean
  // 真なら動画を切り替えられない（解析が走っている間）
  locked?: boolean
  onParamChange: (nodeId: string, paramId: string, value: ParamValue) => void
}

export function VideoInputNode({ id, data }: NodeProps<Node<VideoInputNodeData>>) {
  const { definition, params, videos, state, processing, frameCountKnown, locked = false, onParamChange } = data
  const videoParam = definition.params.find((param) => param.kind === 'video')
  const selected = videoParam ? params[videoParam.id] : null
  const selectedName = typeof selected === 'string' ? selected : null

  // 表示する文言。上から優先する
  let message: string | null = null
  if (videos !== null && videos.length === 0) {
    message = '動画がありません'
  } else if (selectedName === null) {
    message = errorCodeMessage('video_not_selected')
  } else if (processing) {
    // 総数をまだ知らない動画は初回の走査があるため「読み込み中」
    message = frameCountKnown ? '処理中' : '読み込み中'
  } else if (state) {
    message = nodeStateMessage(state)
  }

  const output = !message && state?.status === 'ok' && isVideoOutput(state.output) ? state.output : null

  return (
    <div data-testid={`node-${definition.type}`} className="pipeline-node">
      <div className="pipeline-node-title">{definition.label}</div>
      {definition.outputs.map((port) => (
        <Handle
          key={port.id}
          type="source"
          position={Position.Right}
          id={port.id}
          data-testid={`port-out-${port.id}`}
        />
      ))}
      {videoParam && videos !== null && videos.length > 0 && (
        <select
          className="nodrag"
          data-testid="video-select"
          aria-label="動画"
          disabled={locked}
          value={selectedName ?? ''}
          onChange={(event) => onParamChange(id, videoParam.id, event.target.value || null)}
        >
          <option value="">（未選択）</option>
          {videos.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      )}
      {message && (
        <div data-testid="node-status" className="pipeline-node-status">
          {message}
        </div>
      )}
      {output && (
        <img
          data-testid="frame-image"
          src={`data:image/jpeg;base64,${output.image.jpegBase64}`}
          width={output.image.width}
          height={output.image.height}
          alt="フレーム画像"
          style={{ width: '100%', height: 'auto', display: 'block' }}
        />
      )}
    </div>
  )
}
