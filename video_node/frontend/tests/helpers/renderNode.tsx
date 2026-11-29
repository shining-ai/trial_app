// ノードのコンポーネントを React Flow の中に 1 つだけ置いて描画する。
// Handle は React Flow のノードの中でしか描画されないため、ノード単体のテストもこの経由にする。
import { ReactFlow, type Node, type NodeProps } from '@xyflow/react'
import { render } from '@testing-library/react'
import type { ComponentType } from 'react'

export function renderNode<D extends Record<string, unknown>>(
  Component: ComponentType<NodeProps<Node<D>>>,
  data: D,
) {
  const nodes: Node<D>[] = [{ id: 'n1', type: 'target', position: { x: 0, y: 0 }, data }]
  return render(
    <div style={{ width: 800, height: 600 }}>
      <ReactFlow nodes={nodes} edges={[]} nodeTypes={{ target: Component as ComponentType<NodeProps> }} />
    </div>,
  )
}
