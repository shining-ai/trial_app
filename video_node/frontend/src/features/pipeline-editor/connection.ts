// 接続とノード配置の可否を判定する純粋関数。判定に使うのは定義の dataType・maxConnections・maxInstances だけで、
// 種別名（video_input など）は直書きしない（ADR-0001）。
import type { NodeTypeDefinition, PipelineGraph } from './pipeline.types'

export type ConnectionCandidate = {
  source: string
  sourcePort: string
  target: string
  targetPort: string
}

// 接続が可能か。自己接続・dataType の不一致・入力の接続数の上限到達を拒否する
export function canConnect(
  definitions: NodeTypeDefinition[],
  graph: PipelineGraph,
  connection: ConnectionCandidate,
): boolean {
  if (connection.source === connection.target) {
    return false
  }

  const sourceNode = graph.nodes.find((node) => node.id === connection.source)
  const targetNode = graph.nodes.find((node) => node.id === connection.target)
  if (!sourceNode || !targetNode) {
    return false
  }

  const sourceDefinition = definitions.find((definition) => definition.type === sourceNode.type)
  const targetDefinition = definitions.find((definition) => definition.type === targetNode.type)
  if (!sourceDefinition || !targetDefinition) {
    return false
  }

  const outputPort = sourceDefinition.outputs.find((port) => port.id === connection.sourcePort)
  const inputPort = targetDefinition.inputs.find((port) => port.id === connection.targetPort)
  if (!outputPort || !inputPort) {
    return false
  }

  if (outputPort.dataType !== inputPort.dataType) {
    return false
  }

  const existingConnections = graph.edges.filter(
    (edge) => edge.target === connection.target && edge.targetPort === connection.targetPort,
  ).length
  return existingConnections < inputPort.maxConnections
}

// ノードを 1 つ追加できるか。maxInstances が null なら上限なし
export function canPlaceNode(
  definitions: NodeTypeDefinition[],
  graph: PipelineGraph,
  nodeType: string,
): boolean {
  const definition = definitions.find((item) => item.type === nodeType)
  if (!definition) {
    return false
  }
  if (definition.maxInstances === null) {
    return true
  }

  const existingInstances = graph.nodes.filter((node) => node.type === nodeType).length
  return existingInstances < definition.maxInstances
}
