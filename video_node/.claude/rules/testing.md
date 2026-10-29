# testing

## 種別と実行コマンド

どのテストも、事前にアプリを起動しなくても1コマンドで実行できる。E2Eは backend と frontend を起動し、healthcheck が通るのを待ってから実行する(終了後もアプリは起動したまま残るので、止めるときは `docker compose down`)。

| 種別 | ツール | 置き場所 | 実行 | 何を守るか |
|---|---|---|---|---|
| 単体(backend) | pytest | `backend/tests/unit/`(`src/video_node/` の構造を再現) | `docker compose run --rm --build backend pytest` | グラフの検証、実行順、キャッシュキー、検出結果の変換などの境界値と異常系 |
| 結合(backend) | pytest | `backend/tests/integration/` | `docker compose run --rm --build backend pytest` | 本物のFFmpeg、YOLO、GPUを使ったノードとAPIの動作 |
| 単体(frontend) | Vitest | `frontend/tests/unit/`(`src/` の構造を再現) | `docker compose run --rm --build frontend npx vitest run` | ポートの接続可否、グラフの変換、ビューアの選択、枠の座標変換 |
| E2E | Playwright | `e2e/` | `docker compose run --rm --build e2e` | ノードをつないで実行し、各ノードの出力が表示されるまでの完走 |

- 実行コマンドは `CLAUDE.md` の主要コマンドと同じものを使う。上の表にないコマンドで代用しない
- 単体テストの置き場所は、対象ファイルのパスを再現する
  - 例: `src/video_node/execution/result_cache.py` → `tests/unit/execution/test_result_cache.py`

## 単体・結合・E2Eの使い分け

**E2Eで検証する:**

- ユーザーの操作の流れが最後まで通ること(動画を選ぶ→ノードをつなぐ→実行→出力を確認する)
- パラメータを変えたノードとその下流だけが再実行されること
- 実行中、完了、失敗の表示の切り替わり

**単体で検証する:**

- 外部I/Oのない計算、変換、入力チェック(循環の検出、型の不一致、実行順、キャッシュキー)
- トラッキングのID付与のように、合成した検出枠から期待値を決められるロジック
- E2Eでは網羅しにくい細かい分岐

**結合で検証する:**

- 本物の動画とモデルを通したノードの出力(検出枠の件数やクラス、フレーム数、出力動画の長さ)
- 実行API、成果物の配信、WebSocketによる進捗の通知
- 動画でないファイル、存在しないノード種別、つながっていない必須ポートなどの拒否

## 骨抜き禁止

- 期待値を固定してassertする。`is not None` や `toBeDefined()` だけで終わらせない
- 常に成功を返すモックを書かない。結合テストとE2Eでは、FFmpeg、YOLO、アプリ内部のAPIをモックしない
- GPU、モデルの重み、環境変数、FFmpegの有無を条件にテストをスキップしない。足りなければ失敗させる
- `.only`、`.skip`、`@pytest.mark.skip` を残したままコミットしない
- 新しいテストは、先に失敗(Red)を確認してから実装する

## 推論結果の検証

- モデルの出力はGPUやバージョンでわずかに揺れる。座標は許容誤差つきで比べ、件数やクラスは固定値で比べる
- 使うモデルとバージョンはテストの中で明示する。最新版を暗黙に取得しない

## テストの独立性

- 各テストが自分専用の保存先(ワークフロー、成果物、SQLite)を作り、終了時に片付ける
- 他のテストが作ったデータ、実行順序、前のテストのキャッシュに依存しない
- 物体が映っていなくてよい動画は、テストのたびにFFmpegの `testsrc` などで数秒のものを作る
- 物体の映った動画のように作れないものだけを `backend/tests/fixtures/` に置き、テスト内で書き換えない
- Playwrightでは `waitForTimeout` で待たず、ロケータの自動待機を使う
- セレクタはrole、label、testidを優先し、CSSクラスに依存しない。キャンバス上のノードやポートには testid を付ける
