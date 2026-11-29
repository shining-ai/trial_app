# プラン 01: 動画入力と人物検出をつなぎ、指定フレームの結果をノード上に表示する

状態: 実装済み・Step 7 レビュー反映（P0 2 件修正・P1 14 件修正・2 件見送り、往復 3 回。残りは P2 の TODO のみ）（2026-11-29 承認・実装順 1〜8 完了・Step 6 全通過。Step 3・4 は 1 往復で P0 ゼロ。手順 9 の `/verify-run` による SC-001 の計測は未実施）
元資料: `docs/requirements/frame-preview.md`（ストーリー 1〜3、FR-001〜010、SC-001）、`docs/requirements/product.md` FR-006、ADR-0001、ADR-0002、`.claude/rules/logging.md` ルール 3

## 1. 概要

空のキャンバスに「動画入力」「人物検出」を置いてつなぎ、`data/videos/` の動画とフレームを選ぶと、動画入力ノードにフレーム画像、人物検出ノードに枠を重ねた画像・検出数・各枠の信頼度が出る。フレーム・しきい値・接続を変えると自動で再実行し、最後の指定の結果だけを表示する。

## 2. 背景

`product.md` のストーリー 1・2 を 2 ノードに絞って端から端まで通す最初の機能。立ち上げ時点のコードはヘルスチェックと見出しだけ。

## 3. 詳細設計

API（ADR-0001。サーバーはグラフを保持しない）:
- `GET /api/node-types` → `[{type, label, maxInstances, inputs: [{id, dataType, maxConnections}], outputs: [{id, dataType}], params: [...]}]`。param は `{id, kind: "video"}` か `{id, kind: "number", min, max, step, default}`。`video_input`: maxInstances 1、出力 `image`、param `video`。`person_detector`: maxInstances null（無制限）、入力 `image`（maxConnections 1）、出力 `detections`、param `threshold`（0.00 / 1.00 / 0.05 / 0.50）
- `GET /api/videos` → `{videos: [{name}]}`（FR-004。大文字小文字を無視した名前順）
- `POST /api/pipeline/run` 要求 `{frameIndex, graph: {nodes: [{id, type, params}], edges: [{source, sourcePort, target, targetPort}]}}` → 200 `{runId, nodes: {<id>: {status, error?: {code}, output?}}}`。status は `ok` / `error` / `upstream_error` / `unconnected`。`video_input` の output は `{image: {jpegBase64, width, height}, source: {width, height, frameCount, fps}}`、`person_detector` は `{detections: [{box: [x1, y1, x2, y2], confidence}]}`（box は元動画の座標）
- 要求の形の不正は FastAPI 標準の 422（Pydantic: `frameIndex` は StrictInt かつ 0 以上 2**31-1 以下、threshold は有限の数値で NaN・Infinity を拒否、`video` は文字列か null）。グラフの意味の不正は 400 `{errors: [{code, nodeId?}]}`（code: `unknown_node_type` / `unknown_node` / `unknown_port` / `duplicate_node_id` / `too_many_instances` / `type_mismatch` / `too_many_connections` / `param_out_of_range` / `param_step_mismatch` / `graph_too_large`（ノード 100・接続 200 超））。画面はどちらも「リクエストが不正です」と出し、ロガーに記録する（正常操作では起きない）
- ノードの error.code: `video_not_selected` / `video_not_found` / `video_unreadable` / `frame_out_of_range` / `gpu_unavailable` / `model_unavailable` / `inference_failed`。日本語の文言は画面の対応表 1 箇所。未知の code は「不明なエラー」

バックエンド（`backend/src/video_node/`。テストは `tests/unit/` に同じパスで置く）:
- `lib/config.py`（新規）— 環境変数 `VIDEO_NODE_DATA_DIR`・`VIDEO_NODE_MODEL_PATH` を読むだけ。機能固有の定数は持たない
- `lib/logging.py`（新規）— JSON 1 行を stdout へ。キー `name`・`runId`・`nodeId`・`frameIndex`・`ms`・`err{name,message,stack}`。`runId`・`nodeId`・`frameIndex` は contextvars で I/O 層まで届ける。マスク対象キー（`jpegBase64`・`image`・`graph`）の一覧をここに 1 箇所で持ち、値を `[masked]` に置き換える
- `features/videos/video_files.py`（新規・純粋）— 対象拡張子（mp4・mov・avi・mkv）をここに持つ。名前の一覧から対象だけを大文字小文字無視の名前順で返す。要求名が一覧に完全一致しなければ `VideoNotFoundError`
- `features/videos/frame_index.py`（新規・純粋）— pts 列（`None` を除き、重複は 1 つにまとめる）を昇順の表にする。範囲外は `FrameOutOfRangeError`
- `features/videos/video_reader.py`（新規・I/O）— 照合済みのパスだけを受け取る。`with av.open(path)` で毎回閉じる。初回は `demux(stream)` で pts を集め、(パス, サイズ, 更新時刻) をキーに最大 32 件の LRU でメモリに持つ（同じキーの走査はキー単位のロックで 1 回だけ）。フレームは `container.seek(pts, stream=stream, backward=True)` → 目的の pts までデコード → `to_ndarray(format="rgb24")`。PyAV の例外は `err` 付きで記録し `VideoUnreadableError` として投げ直す。走査が 1 秒を超えたら `info`
- `features/videos/service.py`（新規）— videos の公開関数 `list_videos()`（`VIDEO_NODE_DATA_DIR/videos` 直下の通常ファイルだけ。ディレクトリ・シンボリックリンクは除く）と `read_frame(name, index)`（`list_videos` と `video_files` で照合してからパスを作り、`video_reader` を呼ぶ）。pipeline はこの 2 つだけを使う
- `features/videos/controller.py`（新規）— `GET /api/videos`。service を呼ぶだけ
- `features/pipeline/node_types.py`（新規）— ノード種別の定義（ADR-0001 の唯一の置き場所）
- `features/pipeline/request_models.py`（新規）— 要求・応答の Pydantic モデル
- `features/pipeline/graph_validation.py`（新規・純粋）— 定義の値だけを見て 400 の各 code を返す。刻みは `abs(v/step - round(v/step)) < 1e-9`
- `features/pipeline/detections.py`（新規・純粋）— `confidence >= threshold - 1e-6` だけを残す（float32 の 0.70 = 0.6999999 を残すための許容差）
- `features/pipeline/execution.py`（新規。I/O は引数の関数で受け取る）— トポロジカル順に実行し、状態を決める。`video` が null → `video_not_selected`。推論は 1 run で 1 回だけ、「動画入力につながった検出ノード」のしきい値の最小値で呼ぶ（つながった検出が無ければ呼ばない）。ドメイン例外 → そのノードの `error`、下流は `upstream_error`。この 1 回推論は「画像の入力元が動画入力 1 つ」（FR-002）を前提とし、その旨をコメントに残す
- `features/pipeline/preview.py`（新規・純粋）— 長辺 640px・JPEG 品質 80 をここに持つ。長辺 640 以下はそのまま、超えたら縦横比を保ち四捨五入で縮める
- `features/pipeline/detector.py`（新規・I/O）— `ultralytics`・`torch` の import は読み込み関数の中で行う（単体テストで torch を読まない）。順序: `torch.cuda.is_available()` が偽、または torch を読み込めない → `GpuUnavailableError`（重みは取りに行かない）。`VIDEO_NODE_MODEL_PATH` が未設定 → `ModelUnavailableError`→ `ultralytics.utils.SETTINGS.update({"sync": False})` → `YOLO(VIDEO_NODE_MODEL_PATH)`（無ければ ultralytics がそのパスへ自動ダウンロード。ADR-0002）。読み込み失敗は `ModelUnavailableError` で、失敗は覚えず次の run で再試行。読み込みは `threading.Lock` で 1 回だけ、`info` で記録。推論 `model.predict(frame, conf=max(0.0, 最小しきい値 - 0.001), classes=[0], device=0, verbose=False)`（NMS が `> conf` で絞るため、ちょうどの値を落とさないよう少し下げる。8.4.220 の `utils/nms.py` で確認）。`boxes.xyxy`・`boxes.conf` を `[{box, confidence}]` にする。推論の例外は記録して `InferenceFailedError`。GPU の呼び出しはロックで直列化
- `features/pipeline/service.py`・`controller.py`（新規）— runId（uuid4）を作り contextvars に入れ、検証 → 実行 → プレビュー化。開始と終了を `info`（`ms` 付き）。`read_frame` と検出器は FastAPI の依存として注入
- `main.py` — 2 つのルーターを登録。CORS は設定しない（同一オリジンの中継だけを使う）
- `pyproject.toml` — `ultralytics>=8.4.220`（2024-12 に汚染された 8.3.41〜46 を含まない）・`av`・`pillow` を `uv add` で追加し `uv.lock` を更新
- `Dockerfile` — `libgl1`・`libglib2.0-0` を追加（opencv-python 用）。`compose.yaml` — ポートを `127.0.0.1:` に限定、`./data/videos` を `/data/videos` に読み取り専用でマウント、名前付きボリューム `models` を `/models` に、`VIDEO_NODE_MODEL_PATH=/models/yolo11m.pt`・`YOLO_AUTOINSTALL=False`
- `backend/scripts/make_e2e_videos.py`（新規）— ホストで実行。`ultralytics/assets` の `bus.jpg`・`zidane.jpg` から 1280x720・30 フレーム・mpeg4（PyAV）の `e2e-people.mp4`（0〜9: bus、10〜19: 無地の灰色、20〜29: zidane）と、seed 0 の乱数 64 KiB の `e2e-broken.mp4` を作る。`e2e-` で始まる名前はテスト専用として予約し、残しておく（読み取り専用の共有データなので後始末しない）

フロントエンド（`frontend/src/`。テストは `tests/unit/` に同じパスで置く）:
- `lib/api.ts`（新規）— `fetch` の共通部分。`lib/logger.ts`（新規）— ブラウザのコンソールだけに出す（外部に送らない）。記録は要約（runId・status・code）だけで、応答本体は渡さない
- `features/pipeline-editor/pipeline.types.ts`・`pipeline.api.ts`（新規）
- `connection.ts`（新規・純粋）— 定義の `dataType`・`maxConnections`・`maxInstances` だけを使って、接続とノード配置の可否を返す。自己接続は拒否
- `frameInput.ts`（新規・純粋）— `^[0-9]+$` に一致し 0〜総数-1 の値だけを受け付ける（空白・符号・指数・16 進は拒否）
- `runScheduler.ts`（新規・純粋）— 実行中は 1 本だけ。保留は最新の 1 つ。完了した結果（成功・失敗とも）が最新の指定でなければ表示せず保留分を送る
- `scaleBox.ts`（新規・純粋）、`errorMessages.ts`（新規）、`pipelineGraph.ts`（新規・純粋。Step 7 で PipelineEditor から切り出し: 新しいノードの params・選択中の動画・総数の集約・ノードの採番と配置・動画の切り替え判定・ノードに渡す表示用の状態）
- `PipelineEditor.tsx`（新規）— 定義を取得するまでパレットを無効にし「読み込み中」、取得失敗は「サーバーに接続できません」。新しいノードの params は定義の default。グラフ・フレーム・しきい値・動画の変化で、動画が選ばれていれば全ノードを即「処理中」にして（古い結果を消す。FR-010）runScheduler へ。未選択なら実行しない。動画を切り替えたらフレームを 0 に戻す
- `VideoInputNode.tsx`（動画一覧・「動画を選んでください」「動画がありません」。このページでまだ総数を知らない動画の実行中は「読み込み中」、それ以外は「処理中」）・`PersonDetectorNode.tsx`（定義から作るしきい値スライダー、検出数、信頼度は `toFixed(2)`）・`DetectionOverlay.tsx`（上流の動画入力ノードの画像に SVG の枠。枠は testid `detection-box`）・`FrameControl.tsx`（スライダー 0〜総数-1、番号入力、前へ・次へ）
- `App.tsx` — `PipelineEditor` を置く（見出しは残す）

判断済みの論点:
- PyAV で正確にシーク（OpenCV は形式によってずれるため不採用）。初回の走査は SC-001 の対象外
- プレビューは 640px の縮小 JPEG + 枠は画面で描く（本人の判断で 640px のまま。2026-11-29）
- 推論は run ごとに 1 回。推論結果のキャッシュは作らない
- GPU が無いときは CPU で動かさず `gpu_unavailable`。ポートは 127.0.0.1 に限定（本人の判断）
- 重みは初回実行時に自動ダウンロード（本人の判断。ハッシュ照合はしない。`.pt` の読み込みでコードが実行されうる危険は、公式リリース・ローカル利用・ボリュームに本人以外が書けない前提で受け入れる）
- 単体テストで差し替えるのは `read_frame`・検出器の 2 つの依存と、detector のテストでの `torch.cuda.is_available`・`YOLO`（外部ライブラリの境界）だけ

【要確認】: なし

## 4. テスト影響範囲

- `backend/tests/unit/test_main.py`・`e2e/app-shell.spec.ts` は影響なし。`frontend/tests/unit/App.test.tsx` は見出しを残すので通る（jsdom に `ResizeObserver` が無ければ `tests/setup.ts` に最小の代替を足す）
- `playwright.config.ts` に globalSetup とタイムアウト（expect 15 秒）を足す

## 5. 新規テストケース

単体（backend、GPU・ネットワークなし）:
- video_files: `["e.avi","a.mp4","D.MKV","b.MOV","x.mp4.txt",".mp4","mp4","f.webm"]` → `["a.mp4","b.MOV","D.MKV","e.avi"]`（`.mp4` は拡張子だけの名前なので除外）。`[]` → `[]`。要求名 `"../a.mp4"`・`"/data/videos/a.mp4"`・`"sub/a.mp4"`・`"a.mp4/"`・`"a.mp4\u0000"`・`"A.mp4"`（一覧は `a.mp4`）→ `VideoNotFoundError`
- frame_index: `[0,3000,1000,2000,None]` → 総数 4、0→0、3→3000。4・-1 → 範囲外。`[0,1000,1000]` → 総数 2。`[]` → 総数 0 で 0 も範囲外
- detections: `[0.42,0.67,0.91]` で 0.50 → `[0.67,0.91]`、0.70 → `[0.91]`、0.67 → `[0.67,0.91]`、0.00 → 3 件、1.00 → `[]`、空 → 空。`np.float32(0.70)` としきい値 0.70 → 残る。0.69 としきい値 0.70 → 落ちる
- graph_validation: 正しい 2 ノード → なし。`video_input` 2 つ → `too_many_instances`。`detections`→`image` → `type_mismatch`。同じ入力に 2 本 → `too_many_connections`。未知の種別・存在しないノード・定義に無いポート・ID 重複 → 各 code。ノード 101 → `graph_too_large`。threshold 1.05・-0.05 → `param_out_of_range`、0.00・1.00・0.30・0.70・0.15000000000000002 → OK、0.30+1e-6・0.33 → `param_step_mismatch`
- execution: 2 ノード接続 → 両方 ok。`read_frame` が `VideoUnreadableError` → 動画 error、検出 upstream_error、推論 0 回。検出 A（接続・0.70）+ B（未接続・0.10）→ A ok・B unconnected、推論 1 回で最小しきい値 0.70。未接続の検出だけ → 推論 0 回。しきい値 0.50 と 0.70 の接続 2 つ → 推論 1 回で 2 件と 1 件。推論が `GpuUnavailableError` → 接続された検出すべて error（gpu_unavailable）、動画 ok。人物 0 → ok で `[]`。`video` null → `video_not_selected`
- preview: 3840x2160 → 640x360、640x360 → 640x360、642x362 → 640x361、320x240 → 320x240、1080x1920 → 360x640。JPEG としてデコードできる
- detector（`torch.cuda.is_available` と `YOLO` を差し替え）: CUDA 偽 → `GpuUnavailableError` で YOLO は作られない。YOLO の生成が例外 → `ModelUnavailableError`、次の呼び出しで再試行される。最小しきい値 0.50 → `predict` に conf 0.499・classes [0]・device 0。戻り値が `[{box, confidence}]` に変換される
- API（TestClient、`read_frame` と検出器を差し替え、`VIDEO_NODE_DATA_DIR` は一時ディレクトリ）: node-types の値をプランの値（1 / null / 0.00 / 1.00 / 0.05 / 0.50）と直接比べる。videos は直下の対象ファイルだけで、`sub/a.mp4`・`dir.mp4/`（ディレクトリ）は返さない。run 正常 → 200・runId・状態。box は元座標のまま、`image.width` 640。`video: "../x.mp4"`・`"sub/a.mp4"` → 動画 `video_not_found` で読み込みに到達しない。不正なグラフ → 400・code・検出器は呼ばれない。frameIndex `-1`・`1.5`・`"5"`・`true`・キーなし、threshold `"0.5"`・NaN → 422。frameIndex が総数以上 → 200 で `frame_out_of_range`
- logging: マスク対象キーの値が `[masked]` になる。contextvars の runId が出力に載る
- 結合（`backend/tests/integration/`、ファイル I/O・GPU なし）: mpeg4・gop 5・B フレーム 2 で、輝度「番号 × 20」の 10 フレームを一時ディレクトリに作る。総数 10、9 → 2 → 5 の順で輝度 180 / 40 / 100（±10）、10 → 範囲外。同じパスを 6 フレームの動画で上書き → 総数 6（キャッシュの無効化）。乱数バイト → `VideoUnreadableError`

単体（frontend）:
- connection: image→image 可、detections→image 不可、自己接続不可、maxConnections に達した入力への接続不可。maxInstances 1 の種別が 1 つあれば置けない、null は置ける（定義はテスト内の値で与える）
- frameInput（総数 300）: `"0"`・`"100"`・`"299"` → 値。`"300"`・`"-1"`・`"abc"`・`"1.5"`・`""`・`" 100"`・`"1e2"`・`"0x10"`・`"+5"` → エラー
- runScheduler: A 実行中に B・C → A は表示されず C だけ送られ C が表示。単独は表示。最新の失敗は表示。古い指定の失敗は表示されず保留分が送られる
- scaleBox: 3840x2160→640x360 で `[1920,1080,3840,2160]` → `{x:320,y:180,width:320,height:180}`、`[0,0,3840,2160]` → 全面。1080x1920→360x640 も
- DetectionOverlay: 1280x720→640x360 で検出 2 件 → `detection-box` 2 個・座標が scaleBox と一致。検出 `[]` → 0 個で画像は表示
- PersonDetectorNode: `[0.6667,0.91]` → 「検出数 2」「0.67」「0.91」。0.5 → 「0.50」、1 → 「1.00」。status ごとの文言（上流でエラー・入力が未接続・処理中・GPU が使えません・不明なエラー）
- VideoInputNode: 一覧が空 → 「動画がありません」。未選択 → 「動画を選んでください」。総数未取得の実行中 → 「読み込み中」、取得済みの実行中 → 「処理中」
- FrameControl（総数 300）: 0 で前へ不可・1 で可、299 で次へ不可・298 で可。100 で前へ → 99、次へ → 101。スライダーの max 299、スライダーで 100 → `onChange(100)`。不正な入力でエラー・`onChange` なし、その後 `"5"` でエラーが消え `onChange(5)`。総数 1 → 両方不可
- PipelineEditor（`pipeline.api` の関数だけ差し替え）: 定義取得中はパレット無効、失敗で「サーバーに接続できません」。新しい検出ノードのしきい値が 0.50。動画未選択で接続しても run は呼ばれない。動画を選ぶ → frameIndex 0 で呼ばれる。30 フレームの動画でフレーム 25 から 10 フレームの動画へ切り替え → 0 で呼ばれ範囲 0〜9。しきい値・接続の追加・削除・ノードの削除のそれぞれで呼ばれ、呼び出し直後に全ノードが「処理中」

E2E（`e2e/frame-preview.spec.ts`。globalSetup: `cd backend && uv run python scripts/make_e2e_videos.py ../data/videos` → `e2e-people.mp4` のフレーム 0 で run を 1 回呼んで暖機（最大 300 秒。`gpu_unavailable`・`model_unavailable` なら例外で止める。スキップしない）。接続は testid で数える。要件の値の読み替え: フレーム 100 / 総数 300 → 5 / 30、しきい値 0.70 → 0.80（厳密な 0.42 / 0.67 / 0.91 は単体の detections が持つ）
- 1.1: 2 ノードを置き、画像出力 → 画像入力 → 接続 1 本
- 1.2: 検出ノード 2 つ。拒否前 0 本 → 検出結果出力 → 画像入力で 0 本のまま → 正しい組み合わせで 1 本
- 2.1: `e2e-people.mp4`・フレーム 5 → 動画ノードに画像、検出数 3 以上、`detection-box` の数 = 検出数、信頼度はすべて 0.50 以上
- 2.2: フレーム 15 → 検出数 0、`detection-box` 0 個、画像あり
- 2.3: `e2e-broken.mp4` → 動画ノードに読めない旨、検出ノードに「上流でエラー」
- 2.4: フレーム 5 の表示中に 30・-1・`abc` → 欄にエラー、`POST /api/pipeline/run` の送信回数が増えない（`page.on('request')` で観察）、検出数はそのまま
- 3.1: フレーム 5、0.50 の検出数 N（1 以上）→ 0.80 で検出数 < N かつ 1 以上、信頼度はすべて 0.80 以上（Step 7 で 0.95 から変更。0.95 では 0 件になり信頼度の確認が空回りした）
- FR-010: 検出数が出ている → 接続を削除 → 検出数が消え「入力が未接続」

## 6. 実装順

1. 依存追加（`uv add`・`uv.lock`）、Dockerfile・compose、`lib/config.py`・`lib/logging.py`（テスト先行）— 安いティア（Haiku）
2. 純粋関数: video_files・frame_index・detections・preview — 失敗するテスト → 最小実装。安いティア（Haiku）
3. node_types・request_models・graph_validation・execution — 失敗するテスト → 最小実装。上位（Opus）
4. video_reader（結合テスト先行）・videos service / controller・detector・pipeline service / controller・API テスト — 中位（Sonnet）。PyAV のシークで詰まったら上位に相談
5. フロントの純粋関数: connection・frameInput・scaleBox は安いティア、runScheduler は上位（Opus）
6. コンポーネントと PipelineEditor — 中位（Sonnet）
7. `make_e2e_videos.py`・globalSetup・E2E — 失敗する E2E → 調整。中位（Sonnet）
8. 文書: `CLAUDE.md`（`backend/tests/integration/`・`backend/scripts/`・重みのボリュームと初回ダウンロード・壊れた重みは `docker volume rm video_node_models` で消す）、`testing.md` の表に結合テストを追記、README、ADR-0001・0002 を Accepted に
9. `/7-review-impl` で P0 / P1 を修正、`/verify-run` で SC-001 を計測（`--reload` でモデルとキャッシュが消えるため、計測前にソースを触らず 1 回暖機する）

## 7. コミット前テスト実行

- `cd backend && uv run pytest`
- `cd backend && uv run ruff check . && uv run ruff format --check .`
- `cd frontend && npm test`
- `cd frontend && npm run lint && npm run typecheck`
- `npx playwright test`

## 8. スコープ外

- 要件のスコープ外と同じ（アップロード、追跡・描画、再生、保存、動画入力の複数配置、人以外の検出、書き出し、4K・30 分の計測）
- 推論結果・プレビュー画像のキャッシュ、SC-001 の自動テスト化（時間の assert は環境で揺れるため `/verify-run` で計測）

## レビューで確定した判断

1 往復目（2026-11-29。plan-reviewer × 4・test-coverage-reviewer・codex-reviewer）:
- P0 反映: (1) NMS の `> conf` でしきい値ちょうどが落ちる → conf を 0.001 下げ、判定は detections.py の `>=`（許容差 1e-6）だけで行う。(2) 置ける数・接続数の上限を定義（`maxInstances`・`maxConnections`）に入れ、画面とサーバーは定義だけを見る（ADR-0001 を更新）。(3) エラーの記録場所を I/O 層に決め、境界でノードの error 状態に変える扱いを logging.md ルール 3 に明文化
- P1 反映: videos に service を追加、400 と 422 の分離、要求モデルの型の厳格化と件数の上限、パス照合の経路の明記、ロガーのマスクと contextvars、ultralytics の版の下限・sync 無効・自動インストール無効、ポートを 127.0.0.1 に限定、torch の遅延 import、container を毎回閉じる、LRU とキー単位のロック、uv.lock の更新、E2E の暖機・タイムアウト・スクリプトの置き場所、フレームのスライダー、動画未選択時の扱い、動画切り替えでフレーム 0、変更時に即「処理中」、テストケースの境界の両側と空振りしない assert（テスト網羅 P1-1〜14）
- P1 見送り: 重みのハッシュ照合と自動ダウンロードの停止（本人が自動ダウンロードを選んだ。危険の受け入れは判断済みの論点に記載）
- P2 見送り（TODO）: コンテナの非 root 化、動画の解像度・デコードフレーム数の上限、Host ヘッダーの制限、例外メッセージ中のパス（ローカルのログに限るため許容）
- テストの重み付け（本人。2026-11-29）: よく起きる異常系は「スライダーを素早く動かす」（runScheduler・PipelineEditor の最新指定のテストを実装・レビューで厚く見る）。落とせない正常系は「指定フレームの正確さ」（結合テストのシーク）、「枠の位置と検出数の一致」（scaleBox・DetectionOverlay・E2E 2.1）、「しきい値の効き方」（detections・E2E 3.1）。これらは Step 6 で実装をわざと壊して Red になることを確かめる

実装中の技術判断（Step 5。後から戻せるもの。2026-11-29）:
- `lib/logging.py` に `level`（`info` / `error`）キーを追加。省略時は `err` があれば error、無ければ info。採らなかった案: `log_info` / `log_error` の 2 関数に分ける（呼び出しが分散する）。戻し方: 引数とキーを消す
- `lib/errors.py`（新規）に `DomainError`（`code` を持つ基底）を置き、videos・pipeline の例外はこれを継承する。execution は `code` だけを見る。採らなかった案: 例外を pipeline に置く（videos → pipeline の逆向き依存になる）、`getattr(e, "code")` のダックタイピング（型で追えない）。戻し方: 各機能に基底を置き、execution で個別に捕まえる
- 画面の文言で要件・プランに無かったもの（手順 6 で決定。変更は `errorMessages.ts` の 1 箇所）: `video_not_found`「動画が見つかりません」、`video_unreadable`「動画を読み込めません」、`frame_out_of_range`「フレーム番号が範囲外です」、`model_unavailable`「検出モデルを読み込めません」、`inference_failed`「検出に失敗しました」、フレーム入力「0 以上の整数を入力してください」「0〜N-1 の範囲で入力してください」。5xx は通信失敗と同じ「サーバーに接続できません」
- フレーム操作（`FrameControl`）は動画入力ノードの中ではなくツールバーに置く（画面に 1 つの想定のため）。総数を知るまでは出さない
- 表示する結果は「今の指定（フレーム + グラフ）のキー」と一致するものだけ（runScheduler と二重に最新指定を守る）。ノードの位置・選択はキーに含めない（動かしても再実行しない）
- testid を 2 つ追加: `detection-image`（検出ノードの画像）、`threshold-value`（しきい値の表示）
- B フレームのある動画では、後ろ向きのシークが目的より後ろのキーフレームに着地し目的のフレームが出ないことがある（2 番を指定して 3 番が返るのを再現）。着地を検出したらシーク先を表の上で 1・2・4… 枚手前に広げてやり直す（`video_reader._decode_at`）。採らなかった案: 毎回先頭からデコード（30 分の動画で 3 秒に収まらない）
- 422 の応答は FastAPI 標準の形のまま `input` だけを省く例外ハンドラを `main.py` に置く（標準のままだと NaN を含む入力で応答の JSON 化に失敗し 500 になるのを再現）
- ultralytics は ndarray を BGR として扱うため、detector で RGB → BGR に入れ替えて渡す
- API テストは `test_pipeline_api.py`（pipeline）と `test_videos_service.py`（videos）に分けた
- E2E FR-010 の接続の選択は testid `edge` のクリックだけで行う（手順 7 の初版は React Flow 内部の CSS クラスに依存していたため、testing.md に合わせて直した）

Step 6 の手動ミューテーション（2026-11-29。テストの重み付けで指定した箇所。すべて Red で検出）:
- スライダーを素早く動かす: runScheduler が古い結果も表示（4 件失敗）、古い保留を捨てない（1 件）、PipelineEditor がキー照合をしない（5 件）
- 指定フレームの正確さ: video_reader の着地ずれのやり直しを外す・やり直さず失敗にする（結合テストが各 1 件失敗）
- 枠の位置と検出数の一致: scaleBox の x・y の取り違え、高さの計算の誤り（各 4 件）、DetectionOverlay が枠を 1 つ落とす（3 件）
- しきい値の効き方: `>=` を `>` に（1 件）、許容差 0（2 件）、NMS 用の conf を下げない（1 件）
- 見逃しに見えた 1 件: scaleBox の y を幅の比で変換する改変は通ったが、縮小が縦横比を保つため幅の比と高さの比は等しく、結果の変わらない改変だった（テストの弱さではない）

Step 7 の 1 往復目（2026-11-29。design / edge-case / security / convention / test-coverage / codex-reviewer）:
- P0 修正: AVI（B フレーム）で別のフレームが成功として返る・読めるフレームが video_unreadable になる（edge-case が再現。Codex の要確認「パケットとフレームの PTS のずれ」と同根）。`video_reader` は走査時に先頭 32 フレームをデコードし、デコード後の PTS が表と食い違う動画は先頭から枚数を数えてデコードする。シークのやり直しが先頭まで尽きたときも同じ方式に切り替える。結合テストに mp4 / mkv / avi × mpeg4 / libx264 の 4 形式で全フレームを「先頭から順にデコードした i 枚目」と画素一致で比べるケースを追加。採らなかった案: 走査で全フレームをデコードして表を作る（libx264 の AVI はデコード後の PTS 自体が崩れており、それでも直らない。長い動画で遅い）。戻し方: `_VideoInfo.sequential` と `_decode_sequential` を消す
- convention の P0（PipelineEditor の肥大）は review.md の P0 の定義（要件の誤り・セキュリティ・データ破壊・存在しない API）に当たらないため P1 として修正: 判断・変換を `pipelineGraph.ts`（純粋関数・単体テスト付き）へ移し、種別名の分岐をやめて全ノードに同じ形のデータを渡す。型ガードは `pipelineGraph.ts` の 1 箇所に寄せた
- P1 修正: GPU 確認（torch の import）と重みのパスの設定不足が 500 になる → それぞれ `gpu_unavailable` / `model_unavailable`（Codex と edge-case の両方が指摘）。I/O 層のログに `nodeId` が載らない → execution が読み込み・推論の呼び出し中だけ contextvars に設定する（推論は 1 run で 1 回なので、きっかけになった最初の検出ノードの ID）。detector のテストが自前の包み関数を差し替えていた → `sys.modules` に偽の torch / ultralytics を入れる形に直し、sync 無効が YOLO の生成より先に 1 回呼ばれること・`import video_node.main` で torch を読まないことを追加。E2E 2.4 の送信回数をイベントの到着を待って数える。`DomainError` の既定の code を無くしサブクラスでの定義を強制。architecture.md の `lib/` にドメイン例外の基底を明記。エラー code の型は `string` にした（値の一覧はバックエンド。画面は文言の対応表で引く）
- 本人の判断（2026-11-29）: 入力が未接続の検出ノードは、動画の未選択や動画入力ノードの削除で実行しないときも「入力が未接続」を出す（FR-010 の文言どおり）。実装は 2 往復目で ADR-0001 に合わせて直した（下記）
- P1 見送り（本人の判断）: 実行のリクエストのタイムアウト（モデルの初回ダウンロードが正当に数分かかり、値を決める根拠が無い。本人用のローカルツールで、起きるのはバックエンドが固まったときだけ。グラフの保存が入る機能で改めて考える）。フレーム 0 だけ読めない動画で FrameControl が出ない（AVI の修正後は先頭だけ壊れた珍しい動画に限られる。直すには API の形の変更が要る）
- 見送り（誤検出）: runScheduler の「onOutcome が例外を投げると保留分が止まる」。保留があるのはより新しい指定が来たときだけで、そのとき完了した結果は最新でないため onOutcome は呼ばれない（両者は同時に起きない）。代わりに execute が同期的に例外を投げる経路のテストを追加
- 受け入れ: videos service と API のテストで `read_frame` の下の `read_video_frame` を差し替えている（動画名の照合を本物で通すため。差し替え位置は I/O の境界で、プランの意図の範囲）。テストの jsdom 代替（`setup.ts` の寸法・DOMMatrix、`PipelineEditor.test.tsx` の elementFromPoint）は React Flow を jsdom で描くためのもので、本物の接続操作は E2E 1.1・1.2 が持つ
- P2 のうち修正したもの: `frameIndex` の上限 2**31-1、走査に失敗したキーのロックを捨てる、元動画の幅・高さをデコードした配列から取る、frame_index の重複テストを値で比べる、E2E 2.1 / 3.1 でフレーム番号を確かめてから読む、FR-010 の `force: true` を外す、logging.md と documents.md の記述を実態に合わせる
- P2 のうち TODO: 要求の件数・文字列長の上限をモデルの段階で掛ける、`exclude-newer` で公開直後の版を避ける、controller の応答モデルを types に移す、`FrameData` と `VideoFrame` の詰め替えの意図をコメントに残す、ログの `index` キーと名前の形をそろえる、画面の文言の残り（処理中・読み込み中・動画がありません）を errorMessages に寄せる、機能の CSS を機能のフォルダへ、`initialGraph` prop の扱い、推論失敗後のモデルの作り直し、フレーム入力欄のエラーが動画の切り替えで残る

Step 7 の 2 往復目（2026-11-29。P0・P1 を出した 5 体に再レビュー。security は 1 往復目で P0・P1 なし）:
- 結果: codex-reviewer・test-coverage は P0・P1 なし。convention と design が同じ P1 を 1 件ずつ、edge-case が P0 の再発（下記）と P1 を 2 件挙げた
- P1 修正（convention・design が一致）: 1 往復目の `nodeView` が画面で `unconnected` の状態を作っており、「状態の判定はサーバーの実行 1 箇所」（ADR-0001）と二重になっていた（入力が 2 つの種別で食い違う）。画面は状態を作らず、実行していない（結果も処理中も無い）ときだけ表示用の印 `inputMissing` を渡して「入力が未接続」を出す形に直した。実行するときはサーバーの判定を表示する。これで ADR-0001 を覆さずに本人の判断を満たし、5 章 PipelineEditor の「接続の削除の直後に全ノードが『処理中』」も元のプランどおりに戻った。採らなかった案: ADR-0001 を部分的に Superseded にして画面でも未接続を判定する（判定が 2 箇所に分かれ、種別が増えると食い違う）
- P2 修正: 動画入力ノードの削除で run を呼ばないことの確認、4 形式の結合テストの正解を書いた輝度とも照合（mpeg4 は既定のビットレートで隣のフレームが潰れるため 4 Mbps で書く）、nodeId が失敗経路でも外れること、配置のテストを座標の値ではなく位置の関係で比べる、execution の docstring に副作用（contextvars）を明記
- P0 修正（edge-case が再現）: 先頭 32 枚には並べ替えが無く、後半に B フレームが現れる AVI は先頭の照合をすり抜け、別のフレームを返していた。AVI は PTS を持てない形式なので、常に先頭から数えて読む（`SEQUENTIAL_FORMATS`。先頭の照合は他の形式の保険として残す）。結合テストに「先頭 45 枚は乱数・後半 35 枚は B フレーム」の 80 枚の AVI を追加し、修正前の実装で 19 枚が別のフレームになる Red を確認した。採らなかった案: デコード中に PTS の逆行を見つけたら数える方式へ切り替える（目的のフレームに着いた時点で逆行がまだ見えていないことがあり、取りこぼす）
- P1 修正（edge-case）: PTS が当てになる動画でシークのやり直しが尽き、数える方式に切り替えたときは、数えた枚目の PTS が表の値と一致するかを確かめ、違えば別のフレームを返さず `video_unreadable` にする。この経路を通る動画は PyAV で作れず（壊したパケットは InvalidDataError になる）、テストは無い
- 見送り: detector の `except Exception` を `ImportError` などに絞る（GPU の有無を確かめる処理のどんな失敗も「GPU が使えない」としてノードの失敗にとどめ、run 全体を 500 にしない方を優先。記録してから投げ直しており握りつぶしではない）
- TODO（P2）: 数える方式は要求ごとに先頭からデコードし直す（720p で 1 枚あたり約 1 ms。2〜3 分を超える AVI の後半は SC-001 の 3 秒を超える。キーフレームの位置を覚えて途中から数える形にできる）。これにより 1 往復目のタイムアウトの見送り理由「起きるのはバックエンドが固まったときだけ」は当てはまらなくなった（長い AVI の後半で正当に数十秒かかる）。グラフの保存の機能で検討し直すときの材料にする。数える方式の総数がパケット数のまま（デコードされる枚数と違う動画で末尾が video_unreadable）。先頭の時刻が 0 より大きい動画での `container.seek(0)`。走査に失敗したキーのロックを捨てると、待っていたスレッドと次の要求で同じ壊れた動画の走査が重複しうる（Codex。結果は同じで害は小さい）。全ノードに渡す data の型を `VideoInputNodeData & PersonDetectorNodeData` の合成ではなく共通の型にする。`maxConnections` の型を backend の `int | None` に合わせる。`deleteKeyCode="Delete"`（React Flow の既定は Backspace）をプランに書く
- ルールへの昇格の提案（convention。本人の判断待ち）: `.claude/agents/*.md` の P0 の定義を review.md の定義にそろえる。ADR の決定に反する実装の判断は、プランの判断ログだけで済ませず Superseded の手順を踏むと documents.md に書く

Step 7 の 3 往復目（2026-11-29。edge-case・convention・design に再レビュー）:
- 結果: 3 体とも P0・P1 なしで合格。1〜2 往復目で合格済みの codex-reviewer・test-coverage・security と合わせ、全観点で P0・P1 ゼロ。両系統（Claude 系・Codex）とも P0・P1 なし
- P2 修正: `inputMissing` を入力ごとに接続を見る形に戻した（入力が複数ある種別で一部だけ未接続の場合も出す）。3 章本文の `frameIndex` の上限と detector の torch の import 失敗・重みのパス未設定の扱いを更新
- 本人の判断（2026-11-29）: 長い AVI の後半が 3 秒を超える件は、要件 SC-001 に計測の前提（mp4 など表示時刻を持つ形式。AVI には課さない）を足して扱う。速くする対応（キーフレームの位置を覚えて途中から数える）は TODO のまま
- 本人の判断（2026-11-29）: ルールへの昇格のうち「P0 の定義をそろえる」を採用し、`.claude/agents/` のレビュー担当（plan / design / edge-case / security / convention / test-coverage）の報告形式を review.md の「指摘の優先度分類」を正本とする書き方にそろえた。「ADR に反する判断は Superseded の手順を踏むと documents.md に書く」は採用しない
- TODO（P2）: `expected_pts` の確かめの処理を通るテスト（実際の動画では作れないため、作るなら偽の container の単体テスト）。`deleteKeyCode="Delete"` を 3 章に書く

