import { BackendStatus } from "./features/health/BackendStatus";

/** 画面全体のレイアウトを組む。 */
export function App() {
  return (
    <main>
      <h1>動画AI解析ノードアプリ</h1>
      <BackendStatus />
    </main>
  );
}
