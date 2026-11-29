# プラン 02: 動画の範囲を一括で解析して保存し、解析済みの結果をフレームを動かしながら見る

状態: 実装済み（P0 2 件・P1 16 件を修正、P1 の見送り 1 件、実装レビュー 3 往復・プランレビュー 2 往復、動作確認済み: SC-001 最大 44 ms・SC-002 300 フレーム 10.6 秒）
元資料: `docs/requirements/batch-analysis.md`（ストーリー 1〜2、FR-001〜010、SC-001〜002）、`docs/requirements/frame-preview.md`（置き換え元）、プラン 01、ADR-0001（Superseded にする）、ADR-0002

## 1. 概要

ツールバーに解析の範囲（開始・終了フレーム）と「解析」ボタンを置く。押すと、選んでいる動画の範囲の全フレームに対して、サーバーのバックグラウンドで人物検出を走らせる。解析中は進捗と「中断」ボタンを出し、終わると結果を `data/analyses/` にファイルで保存する。人物検出ノードは、保存済みの結果（解析中は処理済みの分）を引いてしきい値で絞って表示する。フレーム・しきい値・接続を変えても GPU は使わない。動画を選び直したり画面を再読み込みしたりしても、保存済みの結果が自動で出る。

## 2. 背景

`batch-analysis.md` のストーリー 1〜2・FR-001〜010・SC-001〜002 に対応する。プラン 01 の作りでは、フレームの指定ごとに推論していた（ADR-0001）。そのため、前のフレームに依存する追跡（次の機能）を載せられず、フレームを前後するたびに推論を待っていた。そこで推論を解析ジョブに切り出し、表示は保存済みの結果から作る形に変える。

## 3. 詳細設計

API（ADR-0001 の `GET /api/node-types`・`POST /api/pipeline/run` の形は保つ。解析の API を足す）:
- `GET /api/analysis?video=<name>` → 200 `{video, saved: {start, end} | null, running: {video, start, end, processed, total} | null, failure: {frameIndex, code} | null}`（保存の失敗 `save_failed` では frameIndex は範囲の最後のフレーム番号。工程 F で code を足した）。`saved` と `failure` は指定した動画の分。`saved` は署名（大きさ・更新日時）が今の動画と一致する保存済みの結果だけを返す。`failure` は、その動画で最後に失敗した解析の情報で、次の解析を始めるまでメモリに持つ（再起動で消える）。`running` は動画に関係なく、今走っている解析（全体で 0 か 1 つ）を返す。画面はこれで、別の動画の解析中でも動画の切り替えを止める（FR-005）。一覧に無い名前は 400 `video_not_found`
- `POST /api/analysis/start` 要求 `{video, start, end}` → 202（応答本文は GET と同じ形）。範囲の検査は 0 ≤ start ≤ end ≤ 総フレーム数 - 1。400 `{errors: [{code}]}`: code は `video_not_found`・`video_unreadable`・`invalid_range`。解析が走っている間は 409 `{errors: [{code: "analysis_running"}]}`。形の不正は 422（StrictInt。0〜2**31-1）
- `POST /api/analysis/cancel` 要求 `{video}` → 200（応答本文は GET と同じ形）。走っている解析がその動画のものならスレッドに止めるよう伝え、止まるまで待つ（ふつうはフレーム 1 枚分。上限は 10 秒）。10 秒で止まらなければ（初回のモデルのダウンロード中など）、止める合図を残したまま `running` の入った今の状態を返し、`analysis.cancel.timeout` を info で記録する（合図はスレッドが次のフレームに進む前に効く）。何も走っていない・別の動画が走っているときは何もせずに今の状態を返す。一覧に無い名前は 400 `video_not_found`。ただし止める合図は名前を照合する前に出す（解析中に動画が一覧から消えても止められる。合図は走っている解析の名前との完全一致でしか効かず、パスも作らない。工程 F で変更）。3 本の controller は同期の `def` にする（待つ間にイベントループを止めない）
- `POST /api/pipeline/run` の人物検出ノードに、新しい error.code を 2 つ足す。`not_analyzed`（未解析）と `out_of_analyzed_range`（解析範囲外）。状態の値（ok / error / upstream_error / unconnected）は増やさない
- 保存ファイル `data/analyses/<動画名>.json`: `{"formatVersion": 1, "video": {"name", "size", "mtimeNs"}, "range": {"start", "end"}, "minConfidence": 0.05, "frames": [[[x1, y1, x2, y2, confidence], ...], ...]}`。`frames` の長さは end - start + 1 で、要素 i がフレーム start + i に当たる。書くときは同じディレクトリの一時ファイルに書いてから `os.replace` で置き換える（途中で止まっても壊れたファイルを残さない）。読めない・形が違う（数値が有限でない・要素が 5 つでない・`frames` の長さが範囲と合わない・`video.name` がファイル名と合わない）・`formatVersion` が違う・シンボリックリンクのファイルは、無いものとして扱い `err` 付きで記録する（同じ（パス・更新日時）の失敗も覚え、記録は 1 回だけにする）。一時ファイルは `.<動画名>.json.tmp-<uuid>`（`.json` で終わらせない）。保存先のフォルダが無ければ作る

フレームの結果を決める規則（FR-002・FR-005。純粋関数 `analysis/frame_lookup.py` 1 箇所に置く）:
1. その動画の解析が走っていて、フレームが走っている範囲に入るとき: 処理済みならその検出、未処理なら `not_analyzed`
2. 1 に当たらず、保存済みの結果があるとき: 範囲内ならその検出、範囲外なら `out_of_analyzed_range`
3. どちらも無いとき: `not_analyzed`

バックエンド（`backend/src/video_node/`。テストは `tests/unit/`・`tests/integration/` に同じパスで置く）:
- `features/analysis/`（新規の機能。GPU を使う推論の持ち主）
  - `detector.py`・`detections.py` — `features/pipeline/` から移す。振る舞いは変えない。使われなくなる `get_detector` と、意味の変わるコメント（「検出ノードの失敗にとどめる」→「解析の失敗にする」）、import 文を直す。推論は解析だけが使うようになり、pipeline は検出を呼ばない
  - `constants.py`（新規）— `MIN_SAVED_CONFIDENCE = 0.05`。pipeline の node_types のしきい値の下限もこれを参照する（SSoT）
  - `frame_lookup.py`（新規・純粋）— 上の規則。入力は保存済みの結果（範囲と frames）、走っている解析の写し（範囲と処理済みの frames）、フレーム番号。返り値は検出のリストか code。署名の一致の判定 `signature_matches(saved, current)` もここ（FR-008 の業務判断を I/O 層に置かない）
  - `analysis_job.py`（新規。I/O は引数の関数で受け取る）— 型 `Detect = Callable[[np.ndarray, float], list[Detection]]` をここに置く。`run_job(start, frames: Iterator[(index, rgb)], detect, on_frame, should_stop)`。1 フレームずつ `detect(rgb, MIN_SAVED_CONFIDENCE)` を呼び、`filter_by_threshold(…, MIN_SAVED_CONFIDENCE)` で絞って `on_frame` に渡す。`should_stop()` が真なら中断で返す。`DomainError` が出たら、失敗したフレーム番号（次に処理するはずだった番号）と code と例外を返す。結果は `completed` / `cancelled` / `failed(frameIndex, code, error)`。各フレームの前に `frame_index` をログの相関 ID に入れる
  - `analysis_store.py`（新規・I/O）— 上の形式での保存と読み込み。保存先は `get_data_dir() / "analyses"`（videos の `_videos_dir()` と同じ決め方。新しい環境変数は作らない）。受け取る名前は service で照合済みのものだけだが、念のため `/`・`\`・`..`・NUL を含む名前と、組み立てたパスの親が保存先でない名前を拒む。読み込みは（ファイルのパス、ファイルの更新日時）をキーに最大 4 件まで LRU でメモリに持ち、毎回ファイルの stat を見る（手で消したら次の要求で「未解析」に戻る）
  - `runner.py`（新規・I/O。スレッドの持ち主）— アプリに 1 つの解析の管理。`threading.Lock` で守る状態: 走っている解析（動画名・範囲・署名・処理済みの frames・止める合図）と、動画ごとの最後の失敗。開始はデーモンスレッドで `run_job` を走らせる。スレッドの本体は `try / except Exception / finally` で包む: `completed` なら store に保存する。`cancelled` なら保存しない。`failed` なら保存せず失敗を記録する。予期しない例外は `err` 付きで記録し、失敗（frameIndex は次に処理するはずだった番号、code `analysis_failed`）にする。範囲を解析し終えた後の保存の失敗は `save_failed`（frameIndex は範囲の最後。画面はフレーム番号を出さずに「解析の結果を保存できませんでした」）にする（工程 F で変更）。どの場合も `finally` で走っている状態を必ず消す（「解析中」のまま固まらない）。スレッドの冒頭で解析の ID（uuid）を `run_id` としてログの相関 ID に入れる（スレッドは contextvars を引き継がないため）。ログの名前は `analysis.run.start`（video・start・end）／`analysis.run.end`（`ms`・`frameCount`）／`analysis.run.cancel`／`analysis.run.fail`（`code`・`frameIndex`。`DomainError` は I/O 層と detector で `err` 付きで記録済みなので重ねない。予期しない例外だけ `err` を付ける）。件数だけを記録し、検出の配列は渡さない。依存（フレームの列、検出、store、動画の説明）はコンストラクタで受け取り、テストで差し替える。組み立ては工場関数 `create_runner()`（本物の依存を配線する）
  - `service.py`（新規）— 公開関数 `get_status(runner, video)`、`start(runner, video, start, end)`、`cancel(runner, video)`、`lookup(runner, video, frame_index)`。runner（とその store）を引数で受け取る。4 つとも最初に `videos.service.describe_video(name)`（中で一覧との完全一致を確かめる）を呼び、照合済みの名前と署名だけを runner・store に渡す。範囲の検査は純粋関数 `validate_range`
  - `dependencies.py`（新規。FastAPI の依存の置き場所）— `get_runner(request)`（`request.app.state.analysis_runner` を返す）と `get_lookup(runner)`（`service.lookup` に runner を束ねた `LookupDetections` を返す）。analysis の controller と pipeline の controller はここから依存を取る（受け口どうしの import を避ける）
  - `request_models.py`・`controller.py`（新規）— 上の 3 本の API。controller は service を呼ぶだけ
- `features/videos/service.py` — 公開関数を 2 つ足す。`describe_video(name) -> VideoDescription(name, frame_count, size, mtime_ns)`（一覧と照合してから走査のキャッシュを使う）と `iter_frames(name, start, end) -> Iterator[(index, VideoFrame)]`（同じく照合してからパスを作る）。docstring の「pipeline はこの 2 つだけを使う」を「pipeline と analysis が使う」に直す
- `features/videos/video_reader.py` — `iter_video_frames(path, start, end)` を足す。start のフレームまでは既存の `_decode_at` と同じ方法で着地し、そこからは続けて順にデコードし、PTS の表でフレーム番号を引いて start〜end を順に返す。番号が飛んだら `VideoUnreadableError`。`av.error.FFmpegError`・`OSError` は既存の `read_video_frame` と同じく `err`・path・index 付きで記録し、`VideoUnreadableError` として投げ直す（logging.md ルール 3。素通りすると解析が失敗として扱えない）。`sequential` の動画（AVI など）は先頭から数える。フレームごとにシークし直すと GOP の分だけデコードが重なり、SC-002（毎秒 10 フレーム）に届かないため
- `features/pipeline/execution.py` — `Detect` の引数と 1 run 1 回推論の仕組み（`_Inference`・`_min_threshold_of_detectors_on_video`）を外す。代わりに analysis の `frame_lookup.py`（純粋。工程 F で `dependencies.py` から移した）に置いた型 `LookupDetections = Callable[[str, int], list[Detection] | str]` の関数を受け取る（型を analysis 側に置き、機能どうしの import を pipeline → analysis の片方向に保つ）。引く関数が `DomainError`（動画が一覧から消えたなど）を投げたら、今の `_infer` と同じくそのノードの error にする（run 全体を 500 にしない）。人物検出ノードは、上流の動画入力の動画名とフレーム番号で引き、code が返ればそのノードを `error`、検出が返ればしきい値で絞って `ok` にする。上流が失敗したときの `upstream_error` と、未接続の判定は今のまま。docstring の「推論（I/O）は引数の関数で受け取り」を「保存済みの検出の引き出しは引数の関数で受け取り」に直す。pipeline が analysis から使うのは、`dependencies.get_lookup`・`frame_lookup.LookupDetections`・`detections.Detection`・`detections.filter_by_threshold`・`constants.MIN_SAVED_CONFIDENCE` の 5 つだけ
- `features/pipeline/service.py`・`controller.py` — 検出器の依存を外し、`lookup` を依存として注入する（`analysis/dependencies.py` の `get_lookup`）
- `features/pipeline/node_types.py` — 人物検出のしきい値を `min=MIN_SAVED_CONFIDENCE`（0.05）にする
- `main.py` — 解析のルーターを登録し、`app.state.analysis_runner = create_runner()` を 1 行で載せる（配線は analysis 側の工場関数。テストでは依存 `get_runner` を差し替える）
- `compose.yaml` — backend に `./data/analyses:/data/analyses` を読み書きできる形でマウントする（動画フォルダは読み取り専用のまま）
- `CLAUDE.md` の主要コマンドの起動と、その写しの `README.md` の起動、`playwright.config.ts` の `webServer.command` — `mkdir -p data/analyses && docker compose up --build` にする（Docker にフォルダを root で作らせると、要件の前提の「手で消す」ができなくなるため）
- `backend/scripts/make_e2e_videos.py` — 変えない

フロントエンド（`frontend/src/features/pipeline-editor/`。同じ画面の一部なので機能のフォルダは分けない）:
- `analysis.types.ts`・`analysis.api.ts`（新規）— 解析の 3 本の API
- `analysisState.ts`（新規・純粋）— 応答から表示の状態を作る（`idle` / `running` / `completed` / `failed`）。表示に影響する変化（保存済みの範囲・走っているか・失敗）だけを並べた文字列 `analysisRevision` を作る
- `rangeInput.ts`（新規・純粋）— 開始・終了の 2 つの欄を `parseFrameInput` で検査し、開始が終了より大きければ `start_after_end` を返す
- `AnalysisPanel.tsx`（新規）— 範囲の 2 つの欄（既定は 0〜総数 - 1。動画の切り替えで既定に戻す。解析中は走っている範囲を出す）、「解析」ボタン、進捗「n / N フレーム（p%）」と「中断」ボタン、「解析済み: フレーム a〜b」、失敗の文言。欄の値が検査に通らないときは欄の下にエラーを出し、「解析」を押せない。解析中は欄とボタンを無効にする。別の動画の解析中は「別の動画（名前）を解析中: n / N フレーム」と「中断」を出す。「中断」は `running.video` の名前で cancel を呼ぶ（どの画面からでも、走っている解析を止められる）。総フレーム数をまだ知らない（動画が読めないなど）ときは「解析」を押せない
- `PipelineEditor.tsx` — 選んでいる動画の解析の状態を取得する（動画を選んだとき・解析を始めたとき・中断したとき）。`running` が null でない間は 500 ms ごとに取り直す。取り直しが失敗したら logger で記録し、前の状態のまま取り直しを続ける（バックエンドの再起動から戻って `running: null` が来たら無効化を解く）。実行のキーに `analysisRevision` と「今のフレームが走っている解析で処理済みか」を足す（解析が終わったとき・今のフレームの処理が済んだときに 1 回だけ表示し直す。FR-005）。`running` が null でない間は（どの動画の解析でも）すべての動画入力ノードの選択を無効にする（置き直したノードにも同じ値が渡る）
- `VideoInputNode.tsx` — `locked` を受け取り、真なら動画の選択を無効にする
- `errorMessages.ts` — `not_analyzed: '未解析'`・`out_of_analyzed_range: '解析範囲外'`、解析を始められないときの文言（`analysis_running: '別の解析が実行中です'`・`invalid_range`）、`analysisFailureMessage(frameIndex, code)` → `フレーム ${frameIndex} で解析に失敗しました: ${errorCodeMessage(code)}`、`analysis_failed: '予期しないエラー'`、範囲の欄のエラーの文言

文書:
- `docs/adr/0003-batch-analysis-in-background.md`（新規）— 推論はバックグラウンドの解析ジョブに閉じ、表示はリクエストごとに保存済みの結果から作る。ADR-0001 は全体を「Superseded by ADR-0003」にし、ADR-0003 の決定に、ADR-0001 から引き継ぐもの（ノード種別の定義をバックエンドに 1 箇所だけ置く・状態の判定はサーバーの実行関数 1 箇所・サーバーはグラフを保持しない）を明記する。決定に、解析スレッドの境界では予期しない例外を再送出せず（受け取る先が無い）、`err` 付きで記録して失敗として画面に出す（logging.md ルール 3 の「実行の境界でエラー状態に変える」の一種）ことを書く。影響に、uvicorn の `--reload` でソースを保存すると走っている解析が消えること、中断が効かないときの復旧（`docker compose restart backend`）を書く
- `CLAUDE.md` — `data/` の説明に `analyses/`（解析の結果。読み書き可。手で消してよい。動画を消したら結果も消す）を足す

判断済みの論点:
- 「その場で解析」を廃止し、一括解析に置き換える。解析は GPU を使う人物検出だけを範囲の全フレームにかけて保存し、フレームの表示・しきい値・ノード・接続の変更は保存済みの検出結果から計算する（GPU を使わない）／採らなかった案: その場の解析と一括解析を両方残す（実行の経路が 2 つになる）（開始時に人間と決定）
- ADR-0001 の「実行はリクエストごとに完結」は、長時間の解析をサーバーのバックグラウンドで走らせ進捗を返す形に変わるため Superseded にし、新しい ADR を書く（ノード種別の定義をバックエンドに 1 箇所だけ置く部分は引き継ぐ）（開始時に人間と決定）
- 解析の結果は動画ごとに 1 つ、ファイルに保存する（サーバー再起動後も残る）。保存場所は動画フォルダとは別の書き込める場所（`data/` 配下）。最後まで終わったときだけ置き換え、中断・失敗では保存しない／採らなかった案: メモリだけ（再起動で失う）、範囲ごとに複数保存、範囲の継ぎ足し（開始時に人間と決定）
- 保存する候補は信頼度 0.05 以上。しきい値の範囲を 0.05〜1.00 に変える／採らなかった案: すべて保存（量が数十倍）、0.10 以上（開始時に人間と決定）
- 解析中は処理済みのフレームを見られる。解析中は動画の切り替え・範囲の変更・別の解析の開始を止める。同時に走る解析は 1 つ（開始時に人間と決定）
- 新しく入れる依存パッケージ・外部サービスは無し（開始時に人間と決定）
- テストの入力はプラン 01 の `e2e-people.mp4`・`e2e-broken.mp4` を使う。300 フレームの動画・途中の 1 フレームだけ読めない動画・中断のタイミングは、単体・結合テストで読み込みと検出器を差し替えて確かめ、E2E 用の動画は増やさない（開始時に人間と決定）

【要確認】: なし

## 4. テスト影響範囲

- `backend/tests/unit/features/pipeline/test_detector.py`・`test_detections.py` → ファイルの移動に合わせて `tests/unit/features/analysis/` へ移す（中身は import だけ直す）
- `test_execution.py` → 検出器の差し替えを、引く関数（lookup）の差し替えに書き換える。1 run 1 回推論のテストは振る舞いが無くなるので消す
- `test_pipeline_api.py` → `get_detector` の差し替えを `get_lookup` に書き換える
- `test_node_types.py`・`test_graph_validation.py` → しきい値の下限 0.0 を前提にした値を 0.05 に直す
- `frontend/tests/unit/.../PipelineEditor.test.tsx` → 解析の状態の取得（`fetch` の差し替え）を足す。`VideoInputNode.test.tsx` → `locked` の既定値で通る
- `e2e/global-setup.ts` → 暖機を「`e2e-people.mp4` の範囲 0〜0 を解析し、終わるまで待ち、終わったら `data/analyses/e2e-people.mp4.json` を消す」に変える（暖機の結果を他のテストに残さない）。待つ上限（今の `WARMUP_TIMEOUT_MS`）と、`failure.code` が `gpu_unavailable`・`model_unavailable` のときに例外で止めること（スキップしない）は引き継ぐ。`data/analyses/` を先に作る
- `e2e/frame-preview.spec.ts`（8 本）→ フレーム 5 の検出の表示・フレーム 15 の検出数 0・しきい値 0.80 で検出数が減る、の 3 本は一括解析の E2E（シナリオ 1-1・1-4・1-3）に置き換わるので消す。フレーム番号の不正の 1 本は、画像（`frame-image` の src）が変わらないことで確かめる形に直す。接続を削除すると「入力が未接続」になる 1 本は、前提を「人物検出ノードに『未解析』が出ている状態」に直す。接続の 2 本と壊れた動画の 1 本はそのまま（人物検出ノードの検出の表示には触れないので、暖機で残る結果の有無に左右されない）
- `playwright.config.ts` → `workers: 1`（解析は全体で 1 つだけで、`e2e-people.mp4` の保存結果を各テストが共有するため。順に流す）

## 5. 新規テストケース

本数と層の選び方は `.claude/rules/testing.md`「テストの量」に従う（1 つの振る舞いは 1 つの層で 1 回）。

上限は 16 本（シナリオ 6 + FR 10）。このプランは 23 本で、7 本超える（工程 F で 2 本足した）。超える分とその理由:
- B4: 範囲の検査が、画面（欄にエラーを出す。FR-001 の振る舞い）とサーバー（不正な要求を拒む）の 2 箇所にある。プラン 01 のフレーム番号の検査と同じ形
- B11: FR-007 の失敗の理由は 3 種類（読めない・GPU/モデル・推論）で、B2 は読めない場合だけを確かめる。検出の側の失敗は経路が違う（読み込みでなく検出器から出る）
- B12: 順の読み出しは、フレームごとのシークを置き換える新しい I/O で、番号が 1 つずれても E2E（フレーム 5・15 の中ほど）では捕まらない。`testing.md` の表でシークの正確さは結合テストの受け持ち
- F4: 解析中の動画の切り替えの禁止（FR-005）と、選び直したときの進捗の表示（FR-009）は、パネルではなくエディタ全体の振る舞いで、F1 では守れない
- F5: 開けない動画で解析を始められないこと（FR-010）は、パネルのボタンの無効化で守る新しい振る舞い
- B13（工程 F）: 中断の API が走っている解析に止める合図を出すこと（FR-006）。固定した B1 はテスト自身が合図を出すため、service の合図を守れていなかった（`test_analysis_service.py`）
- F6（工程 F）: 範囲の欄が不正なとき、欄にエラーを出し「解析」を押せないこと（FR-001 の画面の配線）。F3 は純粋関数の返り値だけを見ていた（`AnalysisPanel.test.tsx`）

単体（backend。GPU・ネットワークなし。読み込みと検出器は引数の関数で差し替える）:
- B1【受け入れ】（`threading.Event` で同期し、時間で待たない。終わりにスレッドを止めて join する）解析中は処理済みのフレームの検出が引け、未処理のフレームは `not_analyzed` になり、中断すると保存済みの範囲（0〜29）に戻って、走っていた範囲のフレームは `out_of_analyzed_range` になり、新しい結果は保存されない ／ 保存済み 0〜29 の 300 フレームの動画で 0〜299 を解析。差し替えた検出器はフレーム 100 を処理した後に止まる → `lookup(50)` は差し替えた検出器がフレーム 50 に返した値と同じ、`lookup(200)` は `not_analyzed`、`cancel` の後 `get_status` は `saved {0,29}`・`running null`、`lookup(200)` は `out_of_analyzed_range`、store の書き込みは 0 回 ／ シナリオ 2-1（通常）。`tests/unit/features/analysis/test_runner.py`
- B2【受け入れ】途中のフレームが読めなければその場で止まり、フレーム番号と理由を返し、保存せず、前の結果を残す ／ 300 フレーム中フレーム 120 で `VideoUnreadableError` → `get_status` の `failure {frameIndex: 120, code: "video_unreadable"}`・`running null`・`saved` は前の 0〜29 のまま、store の書き込みは 0 回 ／ シナリオ 2-2（高）。同ファイル
- B3 保存するのは信頼度 0.05 以上の候補だけ ／ 検出器が信頼度 0.0499・0.05・0.9 を返す → 保存される frames は 0.05 と 0.9 の 2 件 ／ FR-001。`test_analysis_job.py`
- B4 範囲の検査の境界 ／ 総数 30 で (0, 29)・(29, 29) は通り、(0, 30)・(5, 4) は `invalid_range` ／ FR-001。`test_analysis_service.py`
- B5 フレームの結果を決める規則のうち、走っている解析が保存済みの結果より優先されること ／ 保存 0〜29（検出 A）、走っている 0〜299（処理済み 0〜9、検出 B）で、5 → 検出 B、20 → `not_analyzed`（保存済みに戻らない）。保存 0〜29、走っている 100〜199 で、20 → 検出 A、250 → `out_of_analyzed_range` ／ FR-002・FR-005。`test_frame_lookup.py`（保存だけ・結果なしの場合は E1・E4 が守る）
- B6 人物検出ノードは引いた検出をノードのしきい値で絞って返し、code が返ればそのノードを error にする ／ 引く関数が 0.42・0.67・0.91 を返し、しきい値 0.50 と 0.70 の 2 ノード → それぞれ 2 件と 1 件。`not_analyzed` が返る → status error・code `not_analyzed` ／ FR-003。`test_execution.py`
- B7 しきい値の範囲は 0.05〜1.00 ／ しきい値 0.0 → 400 `param_out_of_range`、0.05 → 検証を通る ／ FR-004。`test_graph_validation.py`
- B8 解析が走っている間に始めると 409 `analysis_running` ／ 走っている状態で `POST /api/analysis/start` → 409 ／ FR-009。`test_analysis_api.py`

結合（backend。一時ディレクトリにファイルを作る）:
- B9 保存した結果を、別の store（再起動の代わり）で読め、新しい保存で置き換わる ／ 範囲 0〜29 を保存 → 10〜19 を保存 → 新しい store で読むと 10〜19 だけ・同じ検出 ／ シナリオ 1-2 の再起動の部分・FR-008。`tests/integration/features/analysis/test_analysis_store.py`
- B10 動画の大きさか更新日時が変わった保存結果は使わない ／ 実ファイルの動画で保存した後、(a) 動画にバイトを足す (b) `os.utime` で更新日時だけ変える → どちらも `get_status` の `saved` が null ／ FR-008。同ファイル（service と実ファイルの store・videos を通す）
- B11 検出器が途中で失敗したらそのフレームで止まり、code を返す ／ 範囲 0〜9 で検出器がフレーム 3 で `inference_failed` を投げる → `failed(3, "inference_failed")`、`on_frame` は 0〜2 の 3 回だけ ／ FR-007。`test_analysis_job.py`
- B12 順の読み出しは範囲のフレームを番号どおりに 1 枚ずつ返す ／ フレームごとに色の違う 30 フレームの動画（既存の結合テストの作り方）で `iter_video_frames(path, 10, 19)` → 番号 10〜19 を順に 10 枚、各フレームの色が番号と一致 ／ FR-001。`tests/integration/features/videos/test_video_reader.py`

単体（frontend）:
- F1 解析中は進捗「12 / 30 フレーム（40%）」と「中断」を出し、範囲の欄と「解析」ボタンを無効にし、「中断」で cancel を呼ぶ ／ FR-005・FR-006。`AnalysisPanel.test.tsx`
- F2 解析が失敗したら「フレーム 120 で解析に失敗しました: 動画を読み込めません」を出す ／ シナリオ 2-2 の表示・FR-007。同ファイル
- F3 範囲の欄の検査 ／ 総数 30 で "0"・"29" は通り、"abc"・"-1"・"30" は欄のエラー、開始 "5"・終了 "4" は `start_after_end` ／ FR-001。`rangeInput.test.ts`
- F4 動画を選んだときに解析が走っていれば、進捗を出し、動画の選択を無効にする ／ `GET /api/analysis` が `running {video: "a.mp4", start: 0, end: 29, processed: 12, total: 30}` を返す → 「12 / 30 フレーム（40%）」、動画の選択欄が disabled ／ FR-005・FR-009。`PipelineEditor.test.tsx`
- F5 総フレーム数をまだ知らないときは「解析」を押せない ／ frameCount 未定 → 「解析」ボタンが disabled ／ FR-010。`AnalysisPanel.test.tsx`

E2E（`e2e/batch-analysis.spec.ts`。各テストは自分で解析してから確かめ、他のテストの結果に頼らない。前後に `POST /api/analysis/cancel {video: "e2e-people.mp4"}` → `data/analyses/e2e-people.mp4.json` の削除、の順で片付ける）:
- E1【受け入れ】Given 動画入力 → 人物検出（0.50）、`e2e-people.mp4` が未解析、When フレーム 5 → 人物検出ノードに「未解析」、動画入力ノードに画像。範囲 0〜29 のまま「解析」→ 進捗の表示 → 「解析済み: フレーム 0〜29」、Then 検出数 3 以上・同数の枠・0.50 以上の信頼度 ／ シナリオ 1-1（高）
- E2【受け入れ】Given 画面で 0〜29 を解析し終えている、When 画面を再読み込みして同じグラフを組み、動画を選んでフレーム 5、Then 「解析」を押さずに「解析済み: フレーム 0〜29」と、再読み込み前と同じ検出数・信頼度 ／ シナリオ 1-2（高）
- E3【受け入れ】Given 画面で 0〜29 を解析し終え、フレーム 5 の検出数 n、When しきい値を 0.95 にする、Then 「解析済み: フレーム 0〜29」のまま（解析し直さない）、表示される信頼度はすべて 0.95 以上・検出数は n 以下。0.50 に戻すと n ／ シナリオ 1-3（通常）
- E4【受け入れ】Given 未解析、When 範囲 10〜19 で解析、Then フレーム 15 は検出数 0・枠 0 個、フレーム 5 は「解析範囲外」 ／ シナリオ 1-4（通常）

各ケースに対応するシナリオ番号と重みを添え、受け入れテスト（工程 C で固定する分）には【受け入れ】の印を付ける。
受け入れテストの固定: 60b60c7（`e2e/batch-analysis.spec.ts`・`backend/tests/unit/features/analysis/test_runner.py`。40686f6 は git add の失敗で移動だけが入ったコミット）

成功基準の確かめ方（テストは足さず、工程 G の `/verify-run` で計測して完成報告に数値を載せる）:
- SC-002: 1280x720・300 フレームの mp4 を一時的に `data/videos/verify-sc-300.mp4`（`e2e-` 以外の名前。計測後に動画と結果のファイルを消す）として作り、範囲 0〜299 を解析する。`analysis.run.end` のログの `ms` と `frameCount` から毎秒のフレーム数を出し、30 秒以内（毎秒 10 フレーム以上）を確かめる。モデルの読み込みは先に済ませる
- SC-001: 同じ動画を解析した後、ブラウザでフレームとしきい値を変えてから全ノードの表示が出るまでの時間を、Playwright で 10 回計測（`POST /api/pipeline/run` の要求から表示の更新まで）し、最大値が 1 秒以内を確かめる

## 6. 実装順

担当はすべて実装セッションの上位モデル（このプランを書いたセッション）。部品の境界が既存コードの移動と密に絡み、委任の受け渡しの説明のほうが重いため。レビュー（工程 B・F）だけは別のコンテキストのサブエージェントと Codex で行う。
0. 工程 C: 受け入れテスト（B1・B2・E1〜E4）を書き、Red を確かめて固定する
1. `detector.py`・`detections.py` とそのテストを `features/analysis/` へ移す（振る舞いは変えない。既存テストが通ることを確かめる）
2. `constants.py`・`frame_lookup.py` — B5 → 最小実装
3. `analysis_job.py` — B3・B11 → 最小実装
4. `analysis_store.py` — B9・B10 → 最小実装
5. `videos` の `describe_video`・`iter_frames`・`iter_video_frames` — B12 → 最小実装
6. `runner.py`・`service.py`（`validate_range`）・`request_models.py`・`controller.py`・`main.py` — B4・B8・B1・B2 → 最小実装
7. `pipeline` の `execution.py`・`service.py`・`controller.py`・`node_types.py` — B6・B7 → 書き換え。既存のテストを §4 のとおり直す
8. フロント: `rangeInput.ts`（F3）→ `analysisState.ts`・`analysis.api.ts` → `AnalysisPanel.tsx`（F1・F2・F5）→ `PipelineEditor.tsx`（F4）・`VideoInputNode.tsx`・`errorMessages.ts`
9. `compose.yaml`・`CLAUDE.md` の起動コマンド・`global-setup.ts`・`playwright.config.ts`・`frame-preview.spec.ts` を §4 のとおり直し、E1〜E4 を Green にする
10. ADR-0003・ADR-0001 の Superseded・`CLAUDE.md` の `data/analyses/`
（最後は工程 F の観点別レビューで P0 / P1 を修正）

## 7. コミット前テスト実行

- `cd backend && uv run pytest`
- `cd backend && uv run ruff check . && uv run ruff format --check .`
- `cd frontend && npm test`
- `cd frontend && npm run lint && npm run typecheck`
- `npx playwright test`（ルート。全 E2E。`batch-analysis.spec.ts` と、直した `frame-preview.spec.ts`・`app-shell.spec.ts`）

## 8. スコープ外

- `batch-analysis.md` のスコープ外のすべて（追跡ノード、描画ノード、再生、範囲ごとの複数保存、範囲の継ぎ足し、読めないフレームを飛ばすこと、一時停止と再開、待ち行列、画面からの削除、書き出し、グラフの保存と読み込み）
- 解析の進捗のサーバーからの押し出し（WebSocket・SSE）: 500 ms ごとの取り直しで足りる。1 人用で、取り直しは走っている間だけ

## 判断ログ

- [A] 推論（`detector.py`・`detections.py`）を `features/analysis/` へ移し、pipeline は analysis の `lookup` だけを使う ／ pipeline に残して analysis から呼ぶ ／ analysis → pipeline → analysis の循環 import になる。推論の持ち主は解析 ／ ファイルを戻し、analysis から pipeline の detector を呼ぶ ／ 高
- [A] 「未解析」「解析範囲外」は status を増やさず、error の code（`not_analyzed`・`out_of_analyzed_range`）で返す ／ status に `not_analyzed` を足す ／ 画面は status error を code の文言表で出すだけで済み、状態の判定の分岐（ADR-0001 の 1 箇所）を増やさない。次の追跡ノードは上流が error なら upstream_error で揃う ／ status を足して画面の分岐を増やす ／ 高
- [A] 走っている解析の範囲内のフレームは、保存済みの結果より走っている解析を優先する（処理済みなら検出、未処理なら未解析） ／ 未処理のフレームは保存済みの結果にフォールバックする ／ FR-005「未処理のフレームは未解析」とシナリオ 2-1 に一致し、「どちらの結果か」の取り違えを防ぐ ／ `frame_lookup.py` の規則 1 を変える ／ 高
- [A] 解析の API は `/api/analysis`（GET はクエリの `video`）・`/api/analysis/start`・`/api/analysis/cancel` ／ `/api/analyses/{video}` の REST 形 ／ 動画名をパスに入れると、`.` や `%` のエンコードの扱いが要る。既存の 400 `{errors: [{code}]}` の形をそのまま使う ／ ルートを書き換える ／ 高
- [A] 解析中のフレームは、フレームごとにシークせず、開始フレームに着地した後は順にデコードする（`iter_video_frames`） ／ 既存の `read_frame` をフレームごとに呼ぶ ／ フレームごとにキーフレームから GOP の分をデコードし直すことになり、SC-002 に届かない ／ job に渡すフレームの列を `read_frame` の繰り返しに替える ／ 高
- [A] 保存の書き込みは一時ファイル + `os.replace`、読み込みは（パス・ファイルの更新日時）キーの LRU 4 件 ／ 毎回 JSON を読む ／ 30 分の動画で数 MB の JSON を、フレームを動かすたびに読むと SC-001（1 秒）を食う ／ キャッシュを外す ／ 高
- [A] 画面は解析の状態を 500 ms ごとに取り直す（走っている間だけ。工程 F で、取得が通信の失敗・5xx のときも取り直すよう足した。4xx では止める）。終了・中断・失敗と、今のフレームの処理が済んだときに表示し直す ／ SSE・WebSocket ／ 1 人用で十分。ADR-0001 で棄却した常時接続を持ち込まない ／ 間隔の定数を変える・押し出しに替える ／ 高
- [A] 画面の解析まわりは `pipeline-editor` のフォルダに置く（`AnalysisPanel.tsx` など） ／ `frontend/src/features/analysis/` を分ける ／ 同じ 1 画面の部品で、別の機能フォルダにすると PipelineEditor から機能をまたいだ import になる ／ フォルダを分ける ／ 高
- [A] E2E は `workers: 1` で順に流し、`data/analyses/e2e-people.mp4.json` を各テストの前後に消す ／ テストごとに動画の複製を作る ／ 「E2E 用の動画は増やさない」（開始時に人間と決定）を守る。解析は全体で 1 つで、並列だと 409 と動画の選択の無効化がテストどうしで干渉する ／ `workers` を戻し、テストごとの動画に替える（人間の確認が要る） ／ 高
- [A] runner は `create_app` ごとに 1 つ作り、FastAPI の依存（`get_runner`）で渡す ／ モジュールのグローバル ／ テストごとに独立したアプリを作れる今の作り（`create_app`）に合わせる ／ グローバルに寄せる ／ 高
- [B] 予期しない例外は失敗の code `analysis_failed`（画面は「予期しないエラー」）にまとめ、保存の失敗も同じに扱う ／ `save_failed` などの code を分ける ／ 利用者がとる行動（ログを見て解析し直す）は同じで、詳細は `err` 付きのログにある ／ code を足す ／ 高 → 工程 F で覆した: 保存の失敗だけ `save_failed`（frameIndex は範囲の最後）に分けた。`analysis_failed` のままだと、失敗したフレーム番号に存在しない番号（範囲の終わり + 1）が出るため（edge-case レビュー P1）
- [B] 壊れた保存ファイルは「無いもの」（未解析）として扱い、`err` 付きで 1 回だけ記録する ／ `analysis_corrupt` の code で画面に出す ／ 解析し直せば上書きで直り、作るのはこのアプリ自身なので壊れるのは手で書き換えたときか形式の版を上げたときだけ。ノードに出す状態を増やさない ／ code を足して画面に出す ／ 低
- [B] 一時ファイルの後始末はしない（`.json` で終わらない隠しファイルとして残る） ／ 起動時に消す ／ 書き込み中にプロセスが止まったときだけ残り、読み込みの対象にならない。1 人用で手で消せる ／ 起動時の掃除を足す ／ 高
- [C] 受け入れテストが import で落ちず振る舞いで Red になるよう、`analysis_store.py`・`runner.py`・`service.py` を NotImplementedError の仮置きで足し、`detections.py` の移動（実装順 1 の一部）を固定のコミットに含めた ／ 固定の後に作る ／ testing.md「import エラーは Red ではない」 ／ — ／ 高
- [C] 中断を「止める合図（`runner.request_stop`）」と「止まるまで待つ（`service.cancel` が `runner.wait_idle` を使う）」の 2 つに分けた。B1 は合図を出してから止まっていたフレームの列を進め、時間に頼らず順序を決める ／ cancel 1 つで合図と待ちを行う ／ テストで合図の前にフレームが進むと、解析が完了して保存されてしまう競合を避ける ／ runner の API を 1 つにまとめる ／ 高
- [C] 画面の testid を決めた: `analysis-start`・`analysis-end`・`analysis-run`・`analysis-progress`・`analysis-cancel`・`analysis-saved`・`analysis-failure`。E2E の画面操作の共通部分は `e2e/pipeline-page.ts` に置き、`frame-preview.spec.ts` も工程 D でこれを使う形に直す ／ spec ごとに書く ／ 同じ操作を 2 つの spec に重複させない ／ 各 spec に戻す ／ 高
- [D] runner は `main.py` で作らず、`analysis/dependencies.py` の `get_runner` が最初に使われたときに作って `app.state` に載せる ／ プラン §3 のとおり `create_app` で `create_runner()` を呼ぶ ／ `create_runner` は `VIDEO_NODE_DATA_DIR` を読むため、設定なしで `create_app()` を呼ぶ既存の単体テスト（`test_main.py` など）が落ちる。`main.py` はルーターの登録だけになり architecture.md にも沿う ／ `create_app` で作る形に戻し、テストで環境変数を入れる ／ 高
- [D] 開けない動画の `GET /api/analysis` は 400 にせず、保存済みの結果なし（`saved: null`）として 200 を返す（名前の照合は済ませる） ／ 400 `video_unreadable` ／ 開けない動画を選んだ画面でも、全体の `running` を受け取って動画の切り替えを止められる（FR-005） ／ service の `get_status` の except を外す ／ 高
- [D] B12 は「12 フレームの動画で範囲 3〜8」にした ／ プランの「30 フレームで 10〜19」 ／ 既存の結合テストの動画は輝度を番号 × 20 で塗るため、見分けられるのは 12 フレームまで。B フレームのある GOP の途中から始める点は同じ ／ 輝度の刻みを変えた別の作り方にする ／ 高
- [D] 固定した受け入れテストの `test_runner.py` の 1 本の関数名を短くし、docstring の 1 行を折り返した（ruff の E501。期待値・手順・assert は変えていない） ／ 名前を変えない（リント違反のまま） ／ 仕組みの修正に当たる（phase-implement.md） ／ — ／ 高
- [D] pipeline の API テストの「GPU が使えないと検出ノードが gpu_unavailable」は、run の時点では推論しなくなったため「未解析なら not_analyzed」に置き換えた。GPU が使えないことは解析の失敗（B11 の経路と同じ `Failed`）として扱われる ／ テストを消す ／ 同じ場所（API の応答の検出ノード）で、新しい error の code の受け渡しを確かめる ／ — ／ 高
- [E] E2E の 1 回目は 3 本が落ちた。原因は Playwright の `reuseExistingServer` が `data/analyses` のマウントの無い古いコンテナを再利用し、結果がコンテナの中に書かれてテストの片付けが効かなかったこと。`docker compose up -d --build --force-recreate` で作り直して全通過。テスト・実装は直していない ／ — ／ compose.yaml を変えた後は、起動中のコンテナを作り直す必要がある（完成報告に書く） ／ — ／ 高
- [D] 画面の testid を足した: `analysis-other-progress`（別の動画の解析中）・`analysis-range-error`（範囲の欄のエラー）・`analysis-request-error`（解析を始められない・中断できない） ／ — ／ 表示の分岐をテストで指せるようにする ／ — ／ 高
- [D] 解析の開始・中断の要求が 400 / 409 のときは、code の文言（「別の解析が実行中です」など）をパネルに出す ／ 「リクエストが不正です」に揃える ／ 別のタブ・画面で解析が始まった直後に押すと 409 は通常の操作でも起きる ／ `requestFailureMessage` に揃える ／ 高
- [D] `analysisState.ts` は状態の列挙（idle / running / completed / failed）を作らず、表示し直しの判定（`analysisRevision`・`isFrameProcessed`）と進捗の文言（`progressText`）の 3 関数にした ／ プラン §3 の列挙 ／ パネルは応答の saved・running・failure を直接見れば分岐でき、列挙は使う場所が無かった ／ 列挙を足す ／ 高
- [D] service は `videos.service.describe_video` を直接呼ばず、runner に注入した `describe_video` 経由で呼ぶ（本番の配線は同じ関数） ／ service から直接呼ぶ ／ B1・B2 で動画の説明を差し替えるため（受け入れテストが runner のコンストラクタで渡す形） ／ service に依存の束を渡す形に替える ／ 高
- [D] 保存の読み込みのキャッシュのキーは（パス・大きさ・更新日時） ／ プランの（パス・更新日時） ／ 同じ更新日時で中身だけ替わった場合も読み直す ／ 大きさを外す ／ 高
- [D] `videos/video_reader.py` に `describe_video_file`（走査のキャッシュを使って総数と署名を返す）を足した ／ プランは `iter_video_frames` だけ ／ プランの `describe_video` の「走査のキャッシュを使う」には、キャッシュを持つ video_reader 側の関数が要る ／ — ／ 高
- [D] しきい値の下限の変更に合わせ、フロントのテスト用の定義（`tests/helpers/definitions.ts`）と `PersonDetectorNode.test.tsx` の min の期待値を 0.05 に直した（§4 の漏れ） ／ — ／ 要件 FR-004 から当然出る修正 ／ — ／ 高
- [F] 「レビューで確定した判断」（工程 B）の「`main.py` は `create_runner()` を呼ぶだけ」を、判断ログ [D] で「`dependencies.py` が最初に使われたときに作る」に覆した ／ 確定した文面のまま `main.py` で作る ／ 意図（配線は analysis 側の工場関数）は保ち、設定なしで `create_app()` を呼ぶ既存テストを壊さない。人間が決めた事項ではない ／ `AnalysisStore` に保存先を遅延で解決させ、`main.py` で作る形に戻す ／ 高
- [F] 開けない動画の状態を 200（`saved: null`）で返すのは、logging.md ルール 3 の「捕まえて正常系を返す」の形だが、記録は I/O 層で済み、全体の `running` を返して FR-005 のロックを効かせるための境界の扱いとする（ADR-0003 の「スレッドの境界」と同じ種類） ／ 400 を返す ／ 上の [D] と同じ ／ — ／ 高
- [A] 中断の API は、スレッドが止まるまで最大 10 秒待ってから応答する ／ すぐ応答し、状態を「中断中」にする ／ 止まるのはフレーム 1 枚分（約 0.1 秒）で、「中断中」の状態を画面に足さずに済む ／ 待たずに返し、状態に cancelling を足す ／ 高

## レビューで確定した判断

（`/2-build` の工程 B・F で決めたこと。P1 の見送り理由もここ）

工程 B 1 往復目（2026-11-30。plan-reviewer × 4・test-coverage-reviewer・codex-reviewer。P0 0 件、P1 21 件はすべて反映、見送り 0 件）:
- 両系統の一致（Codex P1・ビジネス整合の要確認・設計整合の要確認）: GET の `running` は動画に関係なく全体の解析を返し、画面は別の動画の解析中でも動画の切り替えを止める
- ビジネス整合: 今のフレームの処理が済んだら 1 回だけ表示し直す（スコープ外にしていた項目を取り消し、FR-005 どおりにした）。SC-001・SC-002 の計測方法を §5 に書いた
- セキュリティ: analysis の service の 4 関数は、最初に videos の `describe_video` で名前を照合する。GET・cancel の不明な名前は 400。store でも名前とパスを二重に確かめる。保存ファイルの中身（有限の数値・要素数・長さ・名前）を確かめ、シンボリックリンクは読まない。ログは件数だけ（`frameCount`）
- 運用: スレッドの本体を try/finally で包み、予期しない例外は `analysis_failed` で記録・表示し、走っている状態を必ず消す。順の読み出しのライブラリ例外は `VideoUnreadableError` に包む。失敗は例外を持ち `err` 付きで記録する。スレッドの冒頭で `run_id`、フレームごとに `frame_index` を相関 ID に入れる。取り直しの失敗では取り直しを続ける。`data/analyses` を起動コマンドで先に作る。中断が 10 秒で効かないときの応答・記録・復旧を書いた。ログの名前を決めた。壊れたファイルの記録は 1 回だけ。暖機の失敗で止める決まりを引き継ぐ
- 設計整合: service は runner を引数で受け取り、FastAPI の依存は `analysis/dependencies.py` に置く（pipeline は analysis の受け口を import しない）。`main.py` は工場関数 `create_runner()` を呼ぶだけ。署名の一致の判定は純粋関数（`frame_lookup.py`）。pipeline が analysis から使うものを 5 つと明記。古くなる docstring・コメント・`get_detector` を直す。保存先は `get_data_dir() / "analyses"`。ADR-0001 は全体を Superseded にし、引き継ぐ決定を ADR-0003 に明記する
- テスト網羅: B5 を「走っている解析の優先」に差し替え、B9 に置き換え、B10 に大きさの変化、B11（検出器の失敗）・B12（順の読み出し）・F4（解析中のロックと進捗）・F5（開けない動画）を足した（21 本。超える理由は §5）。E2E は各テストが自分で解析し、cancel → 削除で片付ける。`frame-preview.spec.ts` の残り 2 本の扱いを §4 に書いた

工程 B 2 往復目（2026-11-30。plan-reviewer（設計整合・ビジネス整合）・codex-reviewer。Codex は P0〜P2 なしで前回の指摘の解消を確認。Claude 系は新しい P1 2 件・P2 4 件。すべて反映。往復の上限 2 回に達したが P0 はゼロのため承認）:
- P1: 別の動画の解析中も「中断」を出し、`running.video` で cancel を呼ぶ（再読み込み後に別の動画を選ぶと中断できなくなる矛盾を解消）
- P1: 暖機の終わりに `e2e-people.mp4` の保存ファイルを消す（frame-preview の E2E が実行順に左右されないように）
- P2: 引く関数の `DomainError` はノードの error にする。`LookupDetections` 型は analysis 側に置く。`README.md` の起動コマンドも直す。`analysis.run.fail` は `DomainError` では `err` を重ねない。解析スレッドの境界の例外の扱いを ADR-0003 に書く

工程 F 1 往復目（2026-11-30。design・edge-case・security・convention・test-coverage・codex の 6 体。P0 0 件、P1 14 件（重複を除く）はすべて反映）:
- 両系統の一致（Codex P1・edge-case P1）: runner の finally で、走っている状態を後始末（`source.close()`）より先に消し、close の失敗は記録して握る
- edge-case: 中断の止める合図は名前を照合する前に出す（解析中に動画が一覧から消えても止められる。応答は計画どおり一覧に無い名前で 400）。保存の失敗は `save_failed`（frameIndex は範囲の最後、画面はフレーム番号を出さず「解析の結果を保存できませんでした」）。保存先が書けるかの事前の確認は見送る（理由: 起動コマンドで `data/analyses` を作り、ディスクの空きなど事前に確かめきれない失敗も残る。失敗は解析の後に正しい文言で出るようになった）
- convention: `LookupDetections` を純粋な `frame_lookup.py` に移した（execution が受け口のモジュールに依存しない）
- test-coverage: B3 に検出器へ渡す下限 0.05 の確認を足した。B13（中断の合図）・F6（範囲の欄のエラー）を足した。E3 は表示の更新を待ってから読むよう待ち方だけを直した（固定した受け入れテスト。期待値・assert は不変）。B3・B5・B10・F4・B13 は実装を壊して Red を確認
- design: test_execution の書き換えで消えていた assert（upstream_error・unconnected の output が None、しきい値 0.70 の絞り込み、結果が d だけ、例外の match）と「未接続の検出しか無ければ引かない」テストを戻した。判断ログの漏れ 5 件を足した
- P2 で直したもの: 状態の組み立てで走っている解析を先に読む、始める前の照合の DomainError を理由の code で残す、スレッドを作れなかったときに状態を消す、保存先に置けない名前を未解析にする（500 にしない）、「解析」の二度押しを止める、状態の取得の失敗で取り直す、文言の重複をなくす、移動したテストの docstring と差し替えの名前、ADR-0001 の Superseded をリンクにした、videos/service.py の docstring
- P2 で見送ったもの（TODO）: video_reader の I/O の前後処理の共通化、`signature_matches` の置き場所、PipelineEditor の取得処理のフック化、プランの 200 行超え、保存ファイルの大きさの上限・FIFO・CSRF（ローカル 1 人用の前提）、E3 の「解析し直さない」を要求の回数で数える形、一時ファイルの掃除

工程 F 2 往復目（2026-11-30。codex・convention・test-coverage・edge-case・design の 5 体。Codex は P0〜P2 なし）:
- design（P0 2 件。API の外から見える形がプランから外れた）: 1 往復目の修正で frameIndex を null 可にし、中断と状態の取得で一覧に無い名前を 200 にしていた。止まる条件（外から見える形の変更）に当たるため、プランの形に戻した: frameIndex は常に整数（保存の失敗は範囲の最後）、一覧に無い名前は 400。修正の狙い（存在しないフレーム番号を出さない・動画が消えても中断できる）は、新しい code の値 `save_failed` と、照合の前に止める合図を出す順序で保った
- design（P1）: 取得の失敗の取り直しは通信の失敗・5xx だけにし、判断ログ [A] に追記した
- convention（P1）: プラン §3・判断ログ [B]・ADR-0003 を実装に合わせた。P2: 保存の失敗のログで `err` を重ねない、保存の失敗の文言を code で引く、空行
- edge-case（P2）: 開始の応答待ちの間も動画の選択を止める。test-coverage（P2）: F6 のテスト名を直した
- 見送り（P2）: B13 の待つ上限 1 秒（通る場合は合図で即座に進むため実害なし）、E3 の 0 件での信頼度の確認（値は要件が決める）、`save_failed` を確かめるテスト（FR-007 が挙げる失敗の理由に保存は含まれず、`testing.md` の量の規則で足さない）

工程 F 3 往復目（2026-11-30。design のみ。P0 2 件・P1 1 件の解消を確認。新しい P0・P1 なし）:
- P2: 保存の失敗のうち、store が記録しない予期しない例外には `err` を付けて記録するようにした
- 要確認（完成報告で人間に示す）: 失敗の code に値 `save_failed` を足したこと（応答の形はプランどおり）

工程 G（2026-11-30。`/verify-run`。1280x720・300 フレームの mpeg4 を一時的に作って計測し、計測後に動画と結果のファイルを消した）:
- SC-002: 300 フレームの解析が 10,566 ms（`analysis.run.end` の ms。毎秒約 28 フレーム）。基準の 30 秒以内を満たす
- SC-001: 解析済みの範囲で、フレームの変更 10 回の最大 44 ms、しきい値の変更 10 回の最大 41 ms。基準の 1 秒以内を満たす
- 解析中の画面: 進捗「38 / 100 フレーム（38%）」と「中断」が出て、動画の選択と範囲の欄は無効、未処理のフレームの検出ノードは「未解析」。中断すると前の結果（0〜299）に戻った

