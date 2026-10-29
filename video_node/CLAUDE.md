# 動画AI解析ノードアプリ

動画の解析処理をノードとしてUI上でつなぎ、実行して各ノードの出力を確認できる、1人で使うWebアプリ。
最初の解析は「動画入力 → 物体検出 → トラッキング → 枠描画」の流れ。パラメータを変えたノードとその下流だけを再実行する。

## 技術スタック
- バックエンド: Python 3.12 + FastAPI + Pydantic v2(パッケージ管理は uv)
- 解析: AIはすべてローカルのGPU(CUDA)で動かす。物体検出は Ultralytics YOLO、トラッキングと枠描画は supervision(ByteTrack)、動画の変換は FFmpeg
- フロントエンド: TypeScript + React + Vite、ノードエディタは React Flow、状態管理は Zustand、API取得は TanStack Query、スタイルは Tailwind CSS
- 保存: ワークフローは JSON ファイル、実行履歴は SQLite(SQLAlchemy)、各ノードの出力ファイルはディスク(`data/`)に置く
- 実行環境: Docker Compose(アプリは `backend` と `frontend` の2サービス、E2Eテストは `e2e` サービスで実行する。backend は NVIDIA Container Toolkit 経由でGPUを使う)
- テスト: pytest(バックエンド)、Vitest + Testing Library(フロントエンド)、Playwright(E2E。ブラウザでノードをつないで実行し、出力が表示されるまでを通しで確認する)

## ディレクトリ構成
- `compose.yaml` — サービス定義(E2Eテスト用の `e2e` を含む)、GPU割り当て、`data/` のマウント
- `backend/src/video_node/node_core/` — ノードの基底クラス、ポートの型、ノードの登録
- `backend/src/video_node/nodes/` — ノードの本体(1ノード1ファイル。追加するとカタログに自動で載る)
- `backend/src/video_node/graph/` — ワークフローのデータ型、検証(循環・型の不一致)、実行順の決定
- `backend/src/video_node/execution/` — グラフの実行、結果のキャッシュ、実行キュー、進捗イベント
- `backend/src/video_node/artifacts/` — ノード出力ファイルの保存と配信
- `backend/src/video_node/workflows/` — ワークフローの保存と読み込みのAPI
- `backend/src/video_node/runs/` — 実行の開始・状態取得のAPIと、WebSocketによる進捗配信
- `backend/src/video_node/catalog/` — 利用できるノード一覧のAPI
- `backend/src/video_node/health/` — 稼働確認のAPI(コンテナのヘルスチェックとE2Eの起動待ちに使う)
- `backend/tests/` — バックエンドのテスト(`unit/` と `integration/` に分け、それぞれ `src/video_node/` と同じ構成。短いサンプル動画を含む)
- `frontend/src/features/` — 機能ごとの画面(editor: キャンバス、node-card: ノード表示とパラメータ、node-palette: ノード追加、run: 実行と進捗、output-viewer: 出力の型ごとのビューア、workflows: 保存と読み込み、health: バックエンドとの接続表示)
- `frontend/src/shared/` — API呼び出しの共通処理と、OpenAPIから自動生成した型
- `frontend/tests/unit/` — フロントエンドの単体テスト(`src/` と同じ構成)
- `e2e/` — Playwrightによるアプリ全体の通しテスト
- `data/` — ワークフローJSON、ノード出力、モデルの重み、SQLite(git管理外)
- `.claude/rules/` — 開発ルール
- `docs/product.md` — プロダクトの目的、対象ユーザー、ゴール
- `docs/requirements/` — 機能ごとの要件定義

## 主要コマンド
- `docker compose up --build` — アプリ起動
- `docker compose down` — アプリ停止
- `docker compose run --rm --build backend pytest` — バックエンドのテスト
- `docker compose run --rm --build frontend npx vitest run` — フロントエンドのテスト
- `docker compose run --rm --build e2e` — E2Eテスト(backend と frontend を起動し、起動完了を待ってから実行する)
- `docker compose logs -f backend` — バックエンドのログ確認
- `docker compose logs -f frontend` — フロントエンドのログ確認
- `docker compose logs --no-color --tail=200 backend` — 直近のログを追従せずに取得する(`frontend` も同様。特定の実行は `| grep <run_id>` で絞る)
- `docker compose ps` — コンテナの起動状態とヘルスチェックの結果
- `docker compose exec backend nvidia-smi` — コンテナから見えるGPUとメモリの使用状況
- `python3 -m sqlite3 data/runs.sqlite "<SQL>"` — 実行履歴とノード結果のDBを照会する(アプリを起動していなくても読める)
- `ls -R data/workflows data/artifacts` — 保存したワークフローとノード出力の一覧(中身はファイルを直接読む)
- `curl -s http://localhost:8000/<APIのパス>` — 起動中のAPIの応答を確認する(`/openapi.json` でエンドポイント一覧)
