# Video Node

映像 AI のパイプラインをブラウザ上でノードをつないで組み、各ノードの途中結果をノード上で確かめる検証ツール。
要件の輪郭は `docs/requirements/product.md`、技術スタックとコマンドは `CLAUDE.md`。

## 動かす

前提: Docker（Compose v2）、NVIDIA GPU と NVIDIA Container Toolkit（`docker info` の Runtimes に `nvidia` が出ること）、ホストでテストを流すなら uv と Node.js 22。

```bash
mkdir -p data/analyses && docker compose up --build   # http://localhost:5173 を開く
docker compose exec backend nvidia-smi   # コンテナから GPU が見えるかの確認

# テスト用の依存（初回だけ）
(cd backend && uv sync)
(cd frontend && npm install)
npm install && npx playwright install chromium   # E2E 用のブラウザを取得する
```

入力動画は `data/videos/`、保存したグラフは `data/graphs/` に置く（どちらも Git 管理外）。`e2e-` で始まる名前は E2E が作り直すので使わない。

画面と API はこのマシンからだけ開ける（`127.0.0.1` に限定）。検出モデルの重み（約 40 MB）は初回の推論時に GitHub から自動で取得され、Docker のボリューム `models` に残る。取得に失敗したり壊れたりしたら `docker compose down && docker volume rm video_node_models` で消してから起動し直す。

## 外部接続

v1 では外部サービス（ログ基盤・課題管理・デプロイ先）に接続しない。必要になったら `.mcp.json`（キーは `${ENV_VAR}` 参照）と、その接続の使い方を書いたスキルを足す。

---

以下は開発ハーネス（claude-harness）の説明。

## claude-harness

Claude Code でアプリを作るための開発ハーネス。
このリポジトリをアプリ名のディレクトリに `git clone` して使う。

## 全体の流れ

開発は 2 段階に分かれる。最初に 1 回だけ「立ち上げ」を行い、その後は「機能を 1 つ作る」を機能の数だけ繰り返す。

機能づくりで人が関わるのは最初と最後だけ。その間は AI が完成まで自律で進め、要件に関わる判断が要るときだけ人に戻ってくる。

- 最初: `/1-kickoff` を打ち、推奨案つきの質問に答えて、要件・受け入れシナリオ・技術方針のまとめを承認する
- 最後: 完成報告（シナリオごとの合否と動作の証拠、人の目で見てほしい箇所、自信のない箇所、AI が自分で決めたこと）を見て、`/3-ship` で push・PR を出す
- コミットは関所ごとに AI が機能ブランチへ行う。push・PR・マージは人が `/3-ship` を打ったときだけ

表の **人間が確認** の行は、人が見て決めないと次に進めない箇所。

### 立ち上げ（最初に 1 回だけ実施。）

| ステップ | 人がやる | AI がやる |
| --- | --- | --- |
| 1 ハーネスを配置 | このリポジトリをアプリ名のディレクトリに `git clone` する | |
| 2 Git の準備 | ハーネスの履歴（`.git/`）を消して `git init` し、初期コミットを作る | |
| 3 アプリの初期設計 | `claude` を起動し `/setup-app` を打つ<br>インタビューに答える（未定は「未定」） | 何を作るか・技術スタック・構成を聞き、AI の設定（`CLAUDE.md`・ルール）にアプリの情報を書き込む<br>要件の輪郭（`product.md`）とテストの土台も作る |
| **人間が確認** | 埋まった `CLAUDE.md`・輪郭・空のテストが走った出力を見て、差分をコミット | |

### 機能を 1 つ作る（機能を追加・修正するごとに繰り返す）

1 つ終わったら、次の機能でまた `/1-kickoff` から始める。

※　最初の機能は、動くものを早く見るために小さくする。自律で走る範囲が大きいほど、最後に「違った」と分かったときの損が大きい。たとえば「書籍をタイトルで検索し、結果を一覧で返す」までを 1 つ目の機能にし、絞り込み・並べ替え・貸出は 2 つ目以降の機能にする。

| 段 | 人がやる | AI がやる |
| --- | --- | --- |
| 最初（Step 1） | `/1-kickoff` を打つ<br>推奨案つきの質問に答える | 機能を切り出し、要件・実際の値つきの受け入れシナリオと重み・スコープ外・技術方針をまとめる。機能ブランチを切る |
| **人間が確認** | まとめを承認する（ここで決めきるほど、途中で止まらない） | |
| 途中（Step 2〜8 前半） | （待つ） | `/2-build` が続けて自律で進む: プラン → プランの AI レビュー（Codex を含む）→ 受け入れテストを先に書いて固定 → 実装 → テスト全通過 → 実装の AI レビュー 6 体 → 動作確認 → PR 本文の下書き → 完成報告。技術判断は判断ログに残す |
| **人間が確認**（AI が止まったときだけ） | 要件に関わる判断を、選択肢と推奨案から選ぶ | |
| **人間が確認** | 完成報告を見る。見た目など AI が判定しきれない箇所は実物を見る | |
| 最後（Step 8） | `/3-ship` を打つ（マージまでなら `/3-ship merge`） | push し、PR を作る |

仕様を変えたいときは要件（`docs/requirements/<機能>.md`）を直して `/2-build` から。`/refactor` は週次・月次。

## 使い方

前提: Claude Code。起動方式に Docker を使うなら Docker。

### 立ち上げ（アプリごとに 1 回）

シェルで打つのが 1〜2、Claude Code の中で打つのが 3。`myapp` はアプリ名で、好きな名前に置き換える。リポジトリは Private なので、clone には `shining-ai/claude-code-harness` を読める GitHub アカウント（SSH 鍵か `gh auth login`）が要る。

```bash
# 1. ハーネスを配置: アプリ名のディレクトリに clone し、そこへ移動する（.claude/ と .gitignore も一緒に入る）
git clone git@github.com:shining-ai/claude-code-harness.git myapp
#    HTTPS なら: git clone https://github.com/shining-ai/claude-code-harness.git myapp
cd myapp

# 2. Git の準備: ハーネスの履歴を切り離し、clone した状態をアプリの最初のコミットにする
#    .git を消さないと、アプリのコミットがハーネスのリポジトリに push されてしまう
rm -rf .git
git init -b main && git add -A && git commit -m "harness: 初期コミット"

# Claude Code を起動する。以降の「>」で始まる行は Claude Code の中で打つ
claude
```

```text
# 3. アプリの初期設定
#    引数: アプリ名、何を作るかの 1 行
#    AI がインタビューしてくるので答える。分からないことは「未定」でよい
> /setup-app myapp "社内の蔵書を検索・貸出できるようにする"
```

### 最初の機能を作る

機能名 `book-search` は例。

```text
# 最初: 要件・受け入れシナリオ・技術方針を決める
#    引数: 機能名、何をする機能かの 1 行
#    推奨案つきの質問に答え（「推奨で」でよい）、最後のまとめを承認する
#    承認すると、そのまま /2-build が完成まで進む
> /1-kickoff book-search "書籍をタイトルで検索して一覧で返す"

# 途中で止まった・セッションが切れたとき: プランのファイルを渡すと状態行から再開する
#    1 工程だけやり直すときは 2 つ目の引数に工程（plan | review | accept | impl | test | review-impl | verify | report）
> /2-build .claude/plans/01-book-search.md

# 最後: 完成報告を見て問題なければ出す（マージまでなら merge を付ける）
> /3-ship
```

## 読むもの

| いつ | 読む |
| --- | --- |
| 始める前・立ち上げ中（導入、聞かれることと答え方） | `docs/harness/manual.md` 1〜2 |
| 各 Step で自分が何をするか | `docs/harness/manual.md` 3、終了条件と目安は `docs/harness/workflow.md` |
| 止まった・困った（仕様変更、再開、ループ、権限） | `docs/harness/manual.md` 4 |
| 週次・月次の点検 | `docs/harness/manual.md` 5 |
| 用語（FR / SC / P0 / 関所 / Red・Green など） | `docs/harness/glossary.md` |
| ハーネスの中身・設計方針・カスタマイズ・出典 | `docs/harness/design.md` |

`CLAUDE.md` は AI が毎回読む設定ファイル（アプリの概要・構成・コマンド・ルールの場所）。人が読む必要はない。
