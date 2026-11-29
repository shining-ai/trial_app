// アプリのルート。見出しとノードエディタを置く
import '@xyflow/react/dist/style.css'
import { PipelineEditor } from './features/pipeline-editor/PipelineEditor'

export default function App() {
  return (
    <main>
      <h1>Video Node</h1>
      <PipelineEditor />
    </main>
  )
}
