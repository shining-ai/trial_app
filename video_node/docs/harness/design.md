# ハーネスの中身と設計方針

ハーネスを使うだけなら読まなくてよい。中身を知りたい・直したいときの参照。入口は `README.md`、人の手引きは `manual.md`。

## 中身

| パス | 役割 | 読み込まれ方 |
| --- | --- | --- |
| `CLAUDE.md` | AI が毎回読む設定ファイル（技術スタック・構成・コマンド・ルールへの誘導）。索引に徹する | 常時 |
| `.claude/settings.json` | 権限。git の読み取りと関所のコミット（`git switch -c feature/*`・`git add`・`git commit`）を allow（アプリの主要コマンドは `/setup-app` が足す）、`.env` / `secrets` の読み取りと破壊的コマンドを deny | 常時 |
| `.claude/rules/architecture.md` | 機能で区切る・1 ファイル 1 責務・境界・副作用の分離・SSoT | 実装コードを触るとき |
| `.claude/rules/testing.md` | 単体 / E2E の切り分け・実行コマンド・骨抜き禁止・独立性 | テストを触るとき |
| `.claude/rules/review.md` | AI 相互レビューの観点・P0/P1/P2・往復の上限 | 常時 |
| `.claude/rules/documents.md` | 要件・プラン・ADR の置き場所と鮮度・SSoT | 文書を触るとき |
| `.claude/rules/logging.md` | 構造化ログ・秘密値禁止・AI が読めるエラー | 実装コードを触るとき |
| `.claude/agents/*.md` | 観点別レビューアー 7 体（読み取り専用）: plan / test-coverage / design / edge-case / security / convention と、別系統の Codex を呼ぶ codex-reviewer | スキルから並列起動 |
| `.claude/scripts/codex-review.sh` | 差分・文書を OpenAI Codex CLI に読み取り専用でレビューさせる（`codex exec`。差分と基準文書だけを渡す） | codex-reviewer が実行 |
| `AGENTS.md` | Codex など AGENTS.md を読むツール向けの入口。`CLAUDE.md` を指すだけ | Codex が常時 |
| `.claude/skills/*/SKILL.md` | 機能づくりの 3 段（1-kickoff: 人間と決める、2-build: 完成まで自律。工程ごとの手順はフォルダ内の phase-*.md、3-ship: 人間の承認後に出す）、定期の refactor、道具（setup-app, tdd, verify-run） | `/名前` で呼ぶ。`description` に該当するタスクでは自動 |
| `.claude/plans/TEMPLATE.md` | プランドキュメント（8 項目） | `/1-kickoff` が骨組みを作り、`/2-build` が埋める |
| `docs/requirements/TEMPLATE.md` | 要件定義（spec-kit 型: ストーリー → シナリオ → FR → SC → スコープ外） | `/setup-app`（輪郭）・`/1-kickoff`（機能ごと）がコピーして埋める |
| `docs/adr/TEMPLATE.md` | 設計判断の記録 | 横断的な決定のとき |
| `docs/harness/manual.md` | 人間向けの手引き（前提・用語・役割分担・立ち上げで聞かれること・1 周で起きること・困ったとき・日々の運用） | 人間が読む |
| `docs/harness/workflow.md` | 最初と最後だけ人間が関わる流れの表（工程・終了条件・人がすること・目安）、関所のコミット、実装の編成、並列の足場 | 人間と AI の手引き |
| `docs/harness/glossary.md` | 用語 | 人間が読む |
| `docs/harness/design.md` | 本ファイル。中身の一覧・設計方針・カスタマイズ・出典 | 人間が読む |

## 前提ツール

- Claude Code（本体）
- OpenAI Codex CLI（任意。別系統のレビューアーに使う）: `npm install -g @openai/codex` → `codex login`。社内プロキシ下では `https_proxy` が通っていれば動く。無ければ `codex-reviewer` は失敗を報告し、Claude 系のレビューだけで進む
- `gh`（`/3-ship` で PR を作るとき）
- Docker（起動方式に使うとき）

## 設計方針

- **常時読み込みは索引に徹する。** `CLAUDE.md` は参照先と重大な落とし穴だけ。中身はルール・スキルに置き、該当するときだけ読まれる
- **ルールは機械的に判定できる文で書き、やってはいけないことを名指しで塞ぐ。** 「適切に」は書かない
- **薄く始める。** 全部を厚くせず、レビューで同じ指摘が繰り返された箇所からルールを厚くする。1 ファイル 1 トピック、200 行未満
- **正本は 1 箇所。** 実行コマンドは `CLAUDE.md` が正本で、`testing.md`・スキルはそれと同じ文言にする。要件は `docs/requirements/`、判断はプランと ADR
- **レビューアーは読み取り専用で 1 体 1 観点。** 実装の履歴を持たないサブエージェントに、差分と基準文書だけを渡す。1 体は別系統（Codex）にして、同系統が共有する見落としを拾う
- **人間は最初と最後だけ。** 最初に要件・受け入れシナリオと重み・技術方針を承認し、最後に完成報告を見て出す。途中の品質は、先に固定する受け入れテスト・別系統を含むレビュー・判断ログで守る。AI は技術判断を自分で決め、要件に関わる判断でだけ止まる。push・マージ・PR 投稿と認証情報の管理は人間が握る

## カスタマイズの作法

- アプリ固有の値（パス・コマンド・ロガーの場所）は `/setup-app` が触る箇所に限る。原則の節は変えず、変えたくなったら ADR に理由を書く
- ルールを足すときは `.claude/rules/<topic>.md` を 1 本足し、`CLAUDE.md` の「開発ルールの適用」の表に 1 行足す。足す基準は「この行が無いと AI が間違えるか」
- レビュー観点を足すときは `.claude/agents/` に 1 枚足し、`2-build/phase-implement.md` または `2-build/phase-review-plan.md` の起動一覧に 1 行足す
- 特定のフレームワーク固有の知識を足すなら、ルール（`.claude/rules/<fw>.md`）・API 実在を見るレビューアー（`.claude/agents/`）・環境準備のスキル（`.claude/skills/`）を 1 組で足し、`CLAUDE.md` の「開発ルールの適用」と各レビュースキルの起動一覧に 1 行ずつ足す
- レビューアーのモデルは各定義の `model:` で変える（`opus` / `sonnet` / `haiku` / `fable` / `inherit`）。定型の差分は中位ティアで安く回し、中核の回だけ上げる
- 権限を緩める・厳しくするときは `.claude/settings.json`。個人の追加設定は `.claude/settings.local.json`（Git 管理外）
- 本番 DB・決済・デプロイなど「見せてはいけない X」は、ルールで禁じる前に接続自体を持たせない（開発用の接続先だけを向ける）

## 出典

- 松本淳太郎・サカモト・金剛洙『プロフェッショナルAI駆動開発 〜確率論から決定論へ AIの揺らぎを制御する開発フレームワーク〜』技術評論社、2026
- Anthropic, Claude Code Docs: memory（CLAUDE.md・rules）、skills、sub-agents、permissions
- GitHub spec-kit `templates/spec-template.md`（要件定義の型）
