# Video Node

映像 AI のパイプライン（動画入力 → 人物検出 → 追跡 → 描画など）をブラウザ上でノードをつないで組み、各ノードの途中結果をノード上のプレビューで確かめる、開発者本人向けの検証ツール。
本ファイルは AI コーディングエージェント向けの地図である。詳細は抱え込まず、どこに何があるかを指し示す索引に徹する。

## 技術スタック

- バックエンド: Python 3.12 / FastAPI / uvicorn。依存管理は uv。推論はローカル GPU（RTX 3070, 8 GB）
- フロントエンド: TypeScript / React 19 / Vite / React Flow（`@xyflow/react`）
- 保存: DB なし。グラフは JSON ファイル、入力動画はファイル（`data/`、Git 管理外）
- テスト: 単体は pytest（backend）と Vitest + Testing Library（frontend）。E2E は Playwright（ルート）
- リント: ruff（backend）、oxlint + `tsc -b`（frontend）
- 起動: Docker Compose（`compose.yaml`。backend に GPU を予約し、frontend は `/api` を backend へ中継する）

## ディレクトリ構成

- `backend/src/video_node/` — バックエンド。`main.py` がアプリの組み立て、`features/<機能名>/` に 1 機能 1 フォルダ、`lib/` に機能横断の基盤
- `backend/tests/unit/` — バックエンドの単体テスト。`src/video_node/` のパスを再現する
- `backend/tests/integration/` — ファイル I/O を含む結合テスト（GPU なし。一時ディレクトリに動画を作る）
- `backend/scripts/` — 開発用スクリプト（`make_e2e_videos.py`: E2E 用の動画を `data/videos/` に作る）
- `frontend/src/` — フロントエンド。`features/<機能名>/` に 1 機能 1 フォルダ、`lib/` に機能横断の基盤
- `frontend/tests/unit/` — フロントエンドの単体テスト。`src/` のパスを再現する
- `e2e/` — E2E テスト（シナリオ単位）。設定はルートの `playwright.config.ts`
- `data/` — 入力動画（`videos/`）、解析の結果（`analyses/`）、グラフ JSON（`graphs/`）。Git 管理外。`videos/` はコンテナの `/data/videos` に読み取り専用で、`analyses/` は読み書きできる形でマウントする。`analyses/` のファイルは手で消してよい（動画を消したら結果も消す）。`e2e-` で始まる動画名は E2E 用に予約
- `docs/requirements/` — 要件定義。`product.md` がプロダクトの輪郭、機能ごとに 1 ファイル
- `docs/adr/` — 設計判断の記録（ADR）。覆った決定も消さず Superseded にする
- `docs/pr/` — PR 本文の下書き（`/2-build` が書き、`/3-ship` が投稿する）
- `docs/harness/` — 開発フロー（`workflow.md`）・チェックリスト・人間向けの手引き（`manual.md`）・用語・設計方針。ハーネス自身の説明
- `.claude/rules/` — 開発ルール。対象パスに一致したとき自動で読み込まれる
- `.claude/agents/` — レビュー用サブエージェント（観点ごとに 1 体、読み取り専用。`codex-reviewer` は別系統の Codex を呼ぶ）
- `.claude/scripts/` — スキル・エージェントが使うスクリプト（`codex-review.sh`: 差分を Codex に読み取り専用でレビューさせる）
- `AGENTS.md` — Codex など他ツール向けの入口。本ファイルを指すだけで中身は持たない
- `.claude/skills/` — 手順（開始・自律の作成・出荷の 3 段、TDD、動作確認、リファクタリング）
- `.claude/plans/` — プランドキュメント。1 機能 1 ファイル（`NN-<slug>.md`）

## 主要コマンド

ここに書いたコマンドが `.claude/rules/testing.md` の表の正本になる。
- 起動: `mkdir -p data/analyses && docker compose up --build`（UI は http://localhost:5173、API は http://localhost:8000。`data/analyses` を先に作るのは、Docker に root の持ち物で作らせないため）
- 単体（backend）: `cd backend && uv run pytest`
- 単体（frontend）: `cd frontend && npm test`
- E2E: `npx playwright test`（ルートで実行。未起動なら Docker Compose を立ち上げる）
- リント（backend）: `cd backend && uv run ruff check . && uv run ruff format --check .`
- リント・型（frontend）: `cd frontend && npm run lint && npm run typecheck`

## 開発の進め方

1 機能は `docs/harness/workflow.md` の流れで作る。人間が関わるのは最初と最後だけ。途中で口頭の追加要件を足さない（要件を変えるなら要件定義を直して `/2-build` からやり直す）。

| 段 | スキル |
| --- | --- |
| 最初: 要件・受け入れシナリオ・技術方針を人間と決める（Step 1） | `/1-kickoff` |
| 途中: プラン → レビュー → 受け入れテストの固定 → 実装 → テスト → 実装レビュー → 動作確認 → 完成報告を自律で（Step 2〜8 前半） | `/2-build`（TDD の歩幅は `/tdd`） |
| 最後: 人間が完成報告を確認し、push・PR（Step 8） | `/3-ship` |
| 定期 テスト駆動リファクタリング | `/refactor` |

## 開発ルールの適用

ファイルを読む・変更する・レビューするときは、対象パスに一致するルールを先に読む。複数一致したらすべて適用する。

| 対象 | 必ず読むルール |
| --- | --- |
| 実装コード（`backend/src/**`, `frontend/src/**`） | `.claude/rules/architecture.md`, `.claude/rules/logging.md` |
| テスト（`backend/tests/**`, `frontend/tests/**`, `e2e/**`, テスト設定） | `.claude/rules/testing.md` |
| 要件・プラン・ADR・本ファイル・ルール | `.claude/rules/documents.md` |
| プルリクエスト前・レビュー実行時 | `.claude/rules/review.md` |

ルールと要件定義・プランが矛盾した場合は、推測で進めず作業を止めて矛盾を報告する。

## 守ること

- 要件（振る舞い・受け入れ基準）に関わる不明点は推測で埋めず、止まって質問する。後から戻せる技術判断は推奨案で決め、プランの「判断ログ」に記録する（`/2-build` の 2）
- ライブラリ・API・設定キーの名前は実在する定義（ソース・公式ドキュメント）から引く。不明なら読んでから書く
- テストが通っただけ・ビルドが通っただけで完了と言わない。実行して出力（ログ・応答・画面）を示す（`/verify-run`）
- main では直接作業しない。機能の作業は `/1-kickoff` が切る `feature/<機能名>` で行う
- commit は、機能ブランチで関所を通ったときだけ AI が行ってよい（手順は `docs/harness/workflow.md`「関所のコミット」）。それ以外の commit と、push・マージ・PR 投稿はユーザーの明示的な指示（`/3-ship` を含む）があるときだけ
- `.env`・秘密鍵・本番の接続情報を読まない・書かない・ログやチャットに出さない
- 単体テストは GPU・モデルの重み・実動画なしで走らせる。推論は外側の薄い層に閉じ込め、GPU を使う確認は E2E か `/verify-run` で行う
- モデルの重み・動画は `data/` か Docker のボリュームに置き、コミットしない（`.gitignore` 済み）
- 検出モデルの重み（`yolo11m.pt`）は初回の推論時に名前付きボリューム `models`（`/models`）へ自動ダウンロードされる（ADR-0002）。壊れたら `docker compose down && docker volume rm video_node_models` で消して取り直す
- 回答は日本語。コードのコメントと docstring も日本語。識別子・ログ・UI 以外の文字列は英語
