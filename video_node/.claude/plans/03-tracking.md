# プラン 03: tracking（一括解析の結果の上で人物を追跡し、追跡 ID を表示する）

状態: 実装済み（プランレビュー 2 往復: P0 1 件・P1 8 件を反映。実装レビュー 3 往復: P0 0 件・P1 6 件を修正、P1 の見送り 0 件。Codex は両方で使用。動作確認済み: SC-001 は 30 回中 29 回が 302 ms 以内、1 回 1125 ms）
元資料: `docs/requirements/tracking.md`（ストーリー 1、FR-001〜007、SC-001）、`docs/requirements/batch-analysis.md`、`docs/requirements/frame-preview.md`、プラン 02、ADR-0001・ADR-0002・ADR-0003

## 1. 概要

パレットに「追跡」ノードを足す。人物検出の出力につなぐと、保存済みの解析範囲の先頭から指定のフレームまで、人物検出ノードのしきい値を通った枠を ByteTrack で順に追跡し、フレームの画像に枠と「ID n」を重ねて「追跡数 n」を出す。追跡は表示のときに CPU で計算してメモリに持つ。しきい値やフレームを変えても GPU の解析はし直さない。

## 2. 背景

`tracking.md` のストーリー 1・FR-001〜007・SC-001 に対応する（`product.md` ストーリー 3 のうち再生を除く部分）。プラン 02 で検出を範囲ごとに保存する形にした（ADR-0003）。この形の目的は、前のフレームに依存する追跡を、保存済みの検出の列から計算して載せることだった。

## 3. 詳細設計

API（形は ADR-0001・ADR-0003 のまま。値を足すだけ）:
- `GET /api/node-types` に `{type: "tracker", label: "追跡", maxInstances: null, inputs: [{id: "detections", dataType: "detections", maxConnections: 1}], outputs: [{id: "tracks", dataType: "tracks"}], params: []}` を足す（パレットの並びは動画入力・人物検出・追跡）
- `POST /api/pipeline/run` の追跡ノードの output は `{tracks: [{box: [x1, y1, x2, y2], trackId: int, confidence: float}]}`。box と confidence は、そのトラックに対応づいた入力の検出（`BYTETracker.update` の出力の `idx` 列で引く）の値そのまま（カルマンフィルタの推定位置ではない。人物検出ノードの枠と重なる）。並びは trackId の昇順
- 解析が走っていて、その範囲の中で人物検出ノードが ok のフレームでは、追跡ノードを `status: "error"`・`error.code: "analysis_in_progress"` にする（画面の文言は「解析中」）。人物検出ノードがエラー（`not_analyzed` など）なら追跡ノードは `upstream_error`（FR-006）

backend:
- `features/pipeline/node_types.py` — `TRACKER` を足し、`NODE_TYPES` に並べる。入力ポート ID は `DETECTIONS_PORT_ID`、出力 `TRACKS_PORT_ID = "tracks"`
- `features/pipeline/execution.py` — 接続元の表を「入力ポートを持つノード → 接続元」に一般化し（入力は種別ごとに 1 本だけ）、追跡ノードの分岐を足す。未接続 → `unconnected`、上流が ok でない → `upstream_error`、ok なら上流の人物検出の video（その上流の動画入力から）としきい値を渡して `track_frame(video, frame_index, threshold)` を呼ぶ。呼び出しの間は `set_log_context(node_id=...)` を設定し、`DomainError` はノードの error に変える（`_run_person_detector` と同じ形）。返り値が code（str）なら error、そうでなければ `TrackedFrame(tracks)` を output にする。`NodeResult.output` の型に `TrackedFrame` を足す
- `features/pipeline/service.py`・`controller.py`・`request_models.py` — `track_frame` を依存で受け取って `execute_graph` に渡す。`TrackItem`・`TrackerOutput` を足し、`NodeRunResult.output` の型に加える
- `features/analysis/frame_lookup.py` — 保存済みの範囲の判定（範囲内・範囲外・未解析）を小さな純粋関数に切り出し、`resolve_frame` と新しい `resolve_sequence(saved, running, frame_index) -> SavedFrames | str` の両方から使う。`resolve_sequence` は走っている範囲の中なら `analysis_in_progress`、保存済みの範囲の中なら保存済みの結果、それ以外は範囲外・未解析の code。`SavedSequence(key, saved: SavedFrames)` と `LookupSequence` 型（動画名・フレーム番号 → `SavedSequence | str`）もここに置く（型は 1 箇所）
- `features/analysis/service.py` — `lookup_sequence(runner, video, frame_index)` を足す。署名の一致した保存済みの結果を `SavedSequence` で返す。key は保存ファイルの識別（store の読み込みの LRU と同じ、パス・大きさ・更新日時）で、同じ範囲を解析し直して保存が置き換わればキーも変わる。追跡の記憶のキーに使う
- `features/analysis/analysis_store.py` — 読み込んだ結果と一緒に、その保存ファイルの識別（既存の LRU のキー）を返す口を足す
- `features/analysis/dependencies.py` — `get_lookup_sequence` を足す（`get_lookup` と同じ形）
- `features/tracking/`（新規）
  - `tracks.py` — `Track(box, track_id, confidence)` の dataclass
  - `byte_tracker.py` — Ultralytics の `BYTETracker` の薄い包み。`track_sequence(frames: Sequence[list[Detection]]) -> list[list[Track]]`。設定は Ultralytics に同梱の `cfg/trackers/bytetrack.yaml` を絶対パスで `IterableSimpleNamespace(**YAML.load(...))` に読む既定値をそのまま使い（工程 F で `check_yaml` から変更）、`BYTETracker(args)` で作る（見失いの猶予 `track_buffer: 30` はフレーム数）。ultralytics の import は関数の中で行う（`detector.py` と同じ作法。`import video_node.main` と単体テストの収集で torch を読まない）。出力の各行の `idx` で入力の検出を引き、box・confidence はその値を使う。呼ぶたびに新しい tracker を作る（ID は tracker ごとに 1 から振られ、スレッド間で共有しない）。`BYTETracker.update` が受け取る形（`conf`・`xywh`・`cls` の配列と真偽値の添字）に詰め替える小さなクラスを持つ
  - `service.py` — `track_frame(cache, lookup_sequence, video, frame_index, threshold) -> list[Track] | str`。`lookup_sequence` が code を返せばそれを返す。そうでなければ、（保存ファイルの識別・start・end・6 桁に丸めたしきい値）で記憶を引き、無ければ記憶の計算のロックを取って引き直し、それでも無ければ範囲の全フレームを `filter_by_threshold` で絞って `track_sequence` にかけ、記憶する（範囲全体の計算はアプリ全体で同時に 1 本）。計算が 1 秒を超えたときだけ `tracking.compute` を `ms`・`frameCount`・`video` 付きで info に記録する（logging.md ルール 5）。予期しない例外は捕まえない（pipeline の service が `err` 付きで記録して 500）。フレーム `start + i` の結果を返す。範囲の全フレームを一度に計算するので、見た順序に依らず同じ結果になる（FR-002）
  - `track_cache.py` — LRU（スレッド安全）。件数 4 と、持つ追跡の総数 50 万で区切る（直近の 1 件は総数を超えても残す）。範囲全体の計算を同時に 1 本に絞るロック（`compute_lock`）も持つ
  - `dependencies.py` — 記憶を `app.state` に 1 つ作り、`get_track_frame` で `service.track_frame` を束ねて返す
- `backend/pyproject.toml`・`uv.lock` — 依存に `lap` を足す（`uv add "lap>=0.5.12"`。Ultralytics が求める下限）

frontend（`frontend/src/features/pipeline-editor/`）:
- `pipeline.types.ts` — `Track`・`TrackerOutput` を足し、`NodeRunState.output` の型に加える
- `pipelineGraph.ts` — `isTrackerOutput` を足す。`nodeView` の preview を、直接の上流だけでなく上流をたどって最初に見つかった動画入力の画像にする（追跡ノードの上流は人物検出のため）
- `TrackerNode.tsx`（新規） — 状態の文言、「追跡数 n」（testid `track-count`）、枠と「ID n」（testid `track-box`・`track-label`）を重ねた画像
- `DetectionOverlay.tsx` — 任意の `labels`（枠ごとの文字。testid `track-label`）を受け取り、枠の左上に描く。枠と画像の testid（`boxTestId`・`imageTestId`）は呼び出し側から渡す
- `PersonDetectorNode.tsx` — `DetectionOverlay` に `detection-box`・`detection-image` を渡す（表示は変えない）
- `PipelineEditor.tsx` — `nodeTypes` に `tracker: TrackerNode` を足す
- `errorMessages.ts` — `analysis_in_progress: '解析中'` を足す

docs:
- `docs/adr/0004-tracking-on-saved-detections.md`（新規） — 追跡は表示のときに保存済みの範囲全体を先頭から計算し、結果をメモリ（LRU）に持つこと。ADR-0003 の「サーバーが保持するのは動画の走査結果と、解析の状態・結果だけ」に追跡の記憶を足し、ADR-0003 が採らなかった「フレームを進めるたびに続きを計算する」には当たらない（範囲全体を一度に計算する）こと。解析中は処理済みの分で追跡しないこと。ADR-0004 の「決定」に、ADR-0003 のどの文（「保持するのは動画の走査結果と、解析の状態・結果だけ」「解析中は処理済みの分」）を、追跡ノードについてどこまで改めるかを明記する。ADR-0003 の他の決定は覆らないので Superseded にせず、状態の行に「一部を ADR-0004 で補足」とリンクを足す
- `CLAUDE.md` は変えない
- `docs/requirements/product.md` の FR-001 は 4 種のまま（描画は未実装）

判断済みの論点:
- 追跡は表示の時（`POST /api/pipeline/run`）に、保存済みの検出から解析範囲の先頭から順に計算する。結果はメモリに持ち、上流のしきい値を変えても解析し直さない ／ 解析ジョブの中で追跡して ID を保存する案は、追跡の条件を変えるたびに解析し直しになるので採らない（開始時に人間と決定）
- 解析が走っている間、その範囲の中のフレームでは追跡せず「解析中」を返す（保存済みの結果だけを使う） ／ 処理済みの分で追跡する案は、取り直すたびに計算し直す作りになるので採らない（開始時に人間と決定）
- 未処理のフレーム（人物検出が「未解析」）では、追跡ノードは「上流でエラー」（上流の状態を先に見る規則のまま） ／ 範囲の中は全部「解析中」にする案は、追跡ノードだけ特別な分岐が要るので採らない（工程 A で人間に確認。FR-005 を更新）
- 追跡ノードは画面から変えられるパラメータを持たず、ByteTrack の既定値（Ultralytics の `bytetrack.yaml`）で動かす ／ 見失いの猶予だけ、または主要な 5 つを出す案は、別の機能で足す（開始時に人間と決定）
- 追跡に渡すのは、つないだ人物検出ノードのしきい値を通った枠 ／ 保存済みの全候補（0.05 以上）を渡して ByteTrack の高・低のしきい値に任せる案は、上流のしきい値が追跡に効かず切り分けにくいので採らない（開始時に人間と決定）
- 追跡の実装は既存の依存 Ultralytics の `BYTETracker` を使い、依存に `lap` を足す（Ultralytics は `lap` が無いと実行時に自動でインストールしようとするため、明示して固定する） ／ ByteTrack を自前で書く案・別ライブラリ（supervision など）を足す案は採らない（開始時に人間と決定）
- 外から見える形: ノード種別 `tracker` を足し、追跡ノードの出力は各枠の box・追跡 ID・信頼度の列。解析中は error の code で返し、状態の値は増やさない（ADR-0003 の方針どおり）。保存ファイルの形式は変えない（開始時に人間と決定）
- テストの入力は既存の `e2e-people.mp4`（`backend/scripts/make_e2e_videos.py`）を使う。単体テストは GPU・実動画なしで、検出の列を手で作って追跡を確かめる（開始時に人間と決定）

【要確認】: なし

## 4. テスト影響範囲

- `backend/tests/unit/features/pipeline/test_node_types.py`・`test_pipeline_api.py` の node-types の応答: 種別が 3 つになる。期待値に追跡を足す
- `test_execution.py`・`test_pipeline_api.py`・`test_runner.py` など `execute_graph`・`run_pipeline` を呼ぶテスト: `track_frame` の引数が増える。呼び出しを直す（振る舞いは変えない）
- frontend の `tests/helpers/definitions.ts`（定義の写し）に追跡を足す。パレットのボタン数を数えるテストがあれば直す
- E2E の既存 spec は種別が増えても影響なし（testid `port-in-image` は人物検出だけが持つ。追跡の入力は `port-in-detections`）

## 5. 新規テストケース

総数の上限 11（シナリオ 4 + FR 7）に対し、テスト関数で 10 本（E 3・B 6・F 1。B4 は工程 D で 2 関数に分けた）。FR-004 は E3、FR-007（保存しない）はファイルを書く経路が無いことで足り、テストを書かない。

E2E（`e2e/tracking.spec.ts`。動画入力 → 人物検出 → 追跡、`e2e-people.mp4` を範囲 0〜29 で解析してから。前後の片付けは `batch-analysis.spec.ts` と同じ「走っている解析の中断 → `data/analyses/e2e-people.mp4.json` の削除」。`workers: 1` の前提も同じ）:
- E1【受け入れ】フレーム 9 → 0 → 9 の各回で、追跡ノードの画像が見え、「追跡数 n」の n = 人物検出の検出数 = `track-box` の数 = `track-label` の数。`track-label` の ID の組がフレーム 0 と 9 で同じ。2 回目の 9 は 1 回目と `track-label` の並びと各 `track-box` の位置・大きさ（x・y・width・height 属性）が同じ ／ シナリオ 1（高）
- E2【受け入れ】フレーム 15 は「追跡数 0」で `track-box` 0 個・画像あり、フレーム 25 は追跡数 = 検出数 ／ シナリオ 2（通常）
- E3【受け入れ】フレーム 5 でしきい値 0.95 → 進捗なしで追跡数 = 検出数（n 以下）、0.50 に戻すと n ／ シナリオ 3（通常）

単体（backend）:
- B1【受け入れ】解析中の追跡: 範囲 0〜29 保存済み・範囲 10〜19 を解析中でフレーム 15 まで処理済み（`threading.Event` で止める）のとき、本物の runner・service・store（一時ディレクトリ）・追跡の service（`track_sequence` は本物）で `execute_graph` を回す。フレーム 15 は人物検出 ok で検出が空・追跡 `error`/`analysis_in_progress` で output なし。フレーム 17（未処理）は人物検出 `error`/`not_analyzed`・追跡 `upstream_error`。フレーム 5（走っている範囲の外）は追跡 ok で保存済みの列から計算した tracks。解析を進めて終えると、フレーム 5 は人物検出 `error`/`out_of_analyzed_range`・追跡 `upstream_error` ／ シナリオ 4（通常）・FR-005。E2E では 10 フレームの解析が 1 秒未満で終わり「処理済みで未完了」の時点を作れないため単体で守る（`tests/unit/features/tracking/test_tracking_while_analyzing.py`）
- B2 追跡の種別の定義: node-types の tracker が入力 detections（`maxConnections` 1）・出力 tracks・パラメータなし・`maxInstances` None で、検証で image → 追跡の接続が `type_mismatch`、detections → 追跡は通る ／ FR-001
- B3 `track_sequence`: 静止した 2 人を 3 フレーム → 各フレームの ID が {1, 2} で box・confidence が入力の検出と一致、2 回目の呼び出しも ID が 1 から ／ FR-002・FR-003
- B4 `track_frame`（`lookup_sequence` は保存済みの列を返す差し替え、`track_sequence` は本物）: 保存範囲 10〜15 で、フレーム 10〜12 は人物 A（0.9）と 0.3 の枠、13〜15 は A から離れた人物 B だけ。しきい値 0.5 でフレーム 12 は A の box で ID 1（0.3 の枠は出力に無い）、フレーム 14 は B の box で ID 2（そのフレームだけ追跡する実装なら 1 になる）。`lookup_sequence` が code を返せばそれを返す ／ FR-002
- B5 実行の状態: 追跡ノードが未接続 → `unconnected`。ok なら `track_frame` に（上流の動画名・フレーム番号・つないだ人物検出のしきい値 0.7）が渡り、返った tracks が output になる ／ FR-006・FR-002

単体（frontend）:
- F1 `TrackerNode`: ok の結果（trackId 3・7）で「追跡数 2」と `track-label` 「ID 3」「ID 7」（並び順の番号と見分ける。工程 F で変更）、`analysis_in_progress` で「解析中」 ／ FR-003・FR-005

成功基準の計測（工程 G の `/verify-run`。テストにはしない）:
- SC-001: 1280x720・300 フレームの mp4 を一時的に `data/videos/verify-sc-300.mp4` として作り（計測後に動画と結果のファイルを消す）、範囲 0〜299 を解析する。動画入力 → 人物検出 → 追跡のグラフでフレーム 299 を表示し、しきい値を変えてから全ノードの表示が更新されるまでの時間を Playwright で 10 回計測（毎回違うしきい値にして記憶に当てない）し、最大値が 1 秒以内を確かめる

受け入れテストの固定: f85afd7（`e2e/tracking.spec.ts`、`e2e/pipeline-page.ts` の `setUpTrackingPipeline`・`trackCount`、`backend/tests/unit/features/tracking/test_tracking_while_analyzing.py`）

## 6. 実装順

担当はすべて本セッション（上位モデル）。部品が小さく相互依存が強いため、委任の受け渡しの方が高くつく。
1. 工程 C: E1〜E3（`e2e/tracking.spec.ts`、`e2e/pipeline-page.ts` に `setUpTrackingPipeline`）と B1 を書き、Red を確かめて固定する
2. `uv add "lap>=0.5.12"` → B3 → `tracking/tracks.py`・`byte_tracker.py`
3. B4 → `track_cache.py`・`tracking/service.py`、`frame_lookup.resolve_sequence`・`analysis_store` の識別・`analysis/service.lookup_sequence`
4. B2 → `node_types.TRACKER`
5. B5 → `execution.py`・`request_models.py`・`pipeline/service.py`・`controller.py`・`tracking/dependencies.py`、既存テストの呼び出しの修正
6. B1 を Green に
7. F1 → frontend の型・`TrackerNode`・`DetectionOverlay`・`nodeView`・`errorMessages`・`PipelineEditor`
8. E1〜E3 を Green に（`docker compose up -d --build`）
9. ADR-0004 を書き、ADR-0003 の関連に足す
10. 工程 F の観点別レビューで P0 / P1 を修正

## 7. コミット前テスト実行

- `cd backend && uv run pytest`
- `cd backend && uv run ruff check . && uv run ruff format --check .`
- `cd frontend && npm test`
- `cd frontend && npm run lint && npm run typecheck`
- `npx playwright test`（全 spec。新規の `tracking.spec.ts` と既存の `frame-preview`・`batch-analysis`）

## 8. スコープ外

- `tracking.md` のスコープ外のすべて（描画ノード、再生、追跡のパラメータ、追跡の結果の保存・書き出し、解析中の処理済みの分での追跡、軌跡、ID の色分け、再同定、グラフの保存と読み込み）
- 長い範囲（数千フレーム）での初回の追跡の速さ。SC-001 は 300 フレームで測る

## 判断ログ

- [A] 追跡の記憶は直近 4 件の LRU で、キーは（保存ファイルの識別・start・end・しきい値） ／ 記憶しない・件数無制限 ／ しきい値を往復しても再計算せず、メモリも抑える。analysis の結果の LRU（4 件）と揃えた ／ 件数の定数を変える ／ 高（工程 F で範囲をキーに足した）
- [B] 見失いの猶予は `bytetrack.yaml` の `track_buffer: 30` をフレーム数としてそのまま使う（8.4.220 の `BYTETracker(args)` は fps を受け取らない） ／ 動画の fps で換算する ／ API に fps の口が無く、パラメータを持たない方針とも合う ／ args を作る 1 箇所 ／ 高
- [B] 出力の box・confidence は、トラックに対応づいた入力の検出の値（`idx` 列）を使う ／ カルマンフィルタの推定位置 ／ 人物検出ノードの枠と追跡ノードの枠が一致し、どの検出にどの ID が付いたかを切り分けやすい ／ `byte_tracker.py` の詰め替え ／ 高
- [B] ByteTrack の既定値による次の振る舞いは仕様として受け入れ、完成報告で知らせる: 範囲の先頭以外で新しく現れた人物は最初のフレームでは未確定で追跡数に入らない（`e2e-people.mp4` ではフレーム 20 が追跡数 0・検出数 2）。しきい値 0.25 未満の枠からは新しいトラックが始まらず（`new_track_thresh`）、0.10 以下の枠は使われない（`track_low_thresh`） ／ 既定値を変える ／ FR-002 の「既定の設定」と人間の決定（パラメータを持たない）に従う。受け入れシナリオはどれも確定後のフレームを見る ／ 別の機能でパラメータを足す ／ 高
- [A] 解析中の code は `analysis_in_progress`（解析の開始の 409 の `analysis_running` とは別の名前） ／ `analysis_running` を使い回す ／ 開始の失敗（別の解析が走っている）とノードの状態で文言が違い、同じ code に 2 つの文言を持たせない ／ code の名前を変える ／ 高
- [A] シナリオ 4 は E2E ではなく backend の単体（B1）で守る ／ E2E で解析中を待ち受ける ／ 30 フレームの動画の 10 フレームの解析は 1 秒未満で終わり、「処理済みで未完了」を画面で確実に作れない ／ 長い E2E 用の動画を足す ／ 高
- [A] 追跡ノードの preview は上流をたどって動画入力の画像を使う ／ 追跡の応答に画像を含める ／ 画像を二重に送らない。動画入力は 1 つまで ／ `nodeView` の 1 箇所 ／ 高

- [C] 受け入れテストは本セッションで書いた（工程 A・B で既存コードを読んでいたため、要件の Given / When / Then と値だけを出典にし、実装の現状を期待値にしないよう点検した） ／ 実装を読んでいないサブエージェントに書かせる ／ B1 は runner・execute_graph などの内部の関数を呼ぶ形がプランで決まっており、渡す文脈が大きい ／ テストを別の体に書き直させる ／ 高
- [C] B1 の Red を import エラーでなく振る舞いで確かめるため、`tracking/service.py`・`track_cache.py`・`analysis/service.lookup_sequence`・`execute_graph` の引数の骨組み（NotImplementedError）を先に置いた（コミットには含めず工程 D で実装する） ／ import エラーのまま固定する ／ phase-implement.md「import エラーは Red ではない」 ／ 骨組みを消す ／ 高

- [D] `execute_graph` の `track_frame` は必須の引数にし、既存の `test_execution.py` は追跡を呼ぶと失敗する偽物を渡す小さな包み `_execute` 経由にした（振る舞いの期待値は変えない） ／ 省略可能な引数にする ／ 本番で渡し忘れを型で捕まえる ／ 引数に既定値を足す ／ 高
- [D] 既存のテストで「未知の種別」の例に使っていた `"tracker"` を `"renderer"` に変えた（`test_graph_validation.py`・`test_request_models.py`・`test_node_types.py`） ／ そのままにする ／ 追跡が既知の種別になり、未知の種別の例として成り立たない ／ 名前を戻す ／ 高
- [D] `test_pipeline_api.py` の TestClient は `get_track_frame` も差し替える（追跡ノードを含まないので呼ばれると失敗する偽物）。差し替えないと本物の runner の作成で設定を読みに行き 500 になる ／ 本物の依存を使う ／ 単体で環境変数・保存先に触れない ／ 差し替えを外す ／ 高
- [D] 実行の分岐で、どの種別にも当たらないノードは `ValueError`（定義と実行の食い違い。graph_validation が未知の種別を拒むので通常は来ない） ／ 黙って unconnected にする ／ 食い違いを隠さない ／ 分岐を変える ／ 高
- [D] 保存ファイルの識別は `AnalysisStore.load_with_key` で返す（`load` はその薄い包み） ／ `SavedAnalysis` に識別のフィールドを足す ／ `SavedAnalysis` は保存の入力にも使うので、読み込みでしか決まらない値を混ぜない ／ 戻り値の形を変える ／ 高
- [E] 手動の最小ミューテーション: フレームごとに新しい tracker（B4 が Red）、`analysis_in_progress` を返さない（B1 が Red）、しきい値で絞らない（B4 が Red）、追跡ノードの画像を直接の上流だけから探す（E1 が Red）、ID の文字を並び順にする（F1 が Red。ただし 0 始まりの場合だけで、1 始まりは旧 F1 の ID 1・2 では見分けられないと工程 F で分かり、F1 を 3・7 に直して Red を確かめた）。どれも戻して Green を確かめた

- [D] `DetectionOverlay` の props を汎用にした: `detections` を `boxes: {box}[]` に改め、`labels`・`labelTestId`・`alt` を足した（`PersonDetectorNode.tsx` と既存の `DetectionOverlay.test.tsx` は名前の変更だけ） ／ 追跡用に別の部品を作る ／ 枠の座標変換を 1 箇所に保ち、`Track` も `Detection` も `box` だけで描ける ／ props を戻す ／ 高（工程 F の P1 で記録漏れを指摘され追記）
- [D] `tracking.compute` のログに `video`（動画名）も載せた ／ `ms`・`frameCount` だけ ／ 遅い計算がどの動画かを追える。既存の `analysis.store.load` と同じ粒度 ／ 引数を外す ／ 高
- [F] 記憶を追跡の総数 50 万（およそ 150 MB）でも区切り、直近の 1 件は超えても残す ／ 件数だけで区切る・上限を超えた 1 件は記憶しない ／ 長い動画でしきい値違いの大きな結果が積み上がらないようにしつつ、今見ている範囲はフレームを動かすたびに計算し直さない。1 件の大きさは保存済みの解析結果（すでにメモリにある）と同じ規模 ／ `CACHE_MAX_TRACKS` を変える ／ 高
- [F] 範囲全体の追跡の計算はアプリ全体で同時に 1 本（`TrackCache.compute_lock`）。待った要求はロックの中で記憶を引き直す ／ 同時に計算してよい（後勝ちで上書き） ／ しきい値を続けて動かしたときに全範囲の計算が並ばない。画面は実行を 1 本・待ち 1 本に絞っている ／ ロックを外す ／ 高
- [F] 記憶のキーのしきい値は 6 桁に丸める ／ float のまま ／ 検証が許す刻みのずれ（1e-9 未満）で別のキーにならない ／ 丸めを外す ／ 高
- [F] `bytetrack.yaml` は Ultralytics に同梱のファイルを絶対パスで読む ／ `check_yaml` で探す ／ 作業ディレクトリに同名のファイルがあると黙って設定が差し替わる ／ `check_yaml` に戻す ／ 高
- [F] ByteTrack の出力の idx が検出の範囲外なら `ValueError`（500） ／ 確かめない ／ 版の違いで idx の意味が変わったとき、別人の枠を黙って返さない ／ 確認を外す ／ 高

- [G] 追跡の「ID n」の文字の大きさを画像の幅の 1/20 にし、太字と黒の縁取りを付けた（動作確認の画面で、固定 14 の文字がノードの幅に縮められて約 6 px になり読めなかった） ／ 固定の大きさのまま ／ SVG はプレビュー画像の座標系で、ノードの幅に縮めて表示される ／ `LABEL_FONT_RATIO` を変える ／ 低（見た目はテストで守っていない。完成報告で人間に見てもらう）
- [G] SC-001 の計測（1280x720・300 フレーム、フレーム 299 でしきい値を毎回違う値に 10 回 × 3 巡）: 29 回は 177〜302 ms、1 回（最初の巡の 5 回目）だけ 1125 ms。その間のサーバー側の `pipeline.run.end` は最大 273 ms で、後の 20 回は再現しなかったため、ブラウザ側の一時的な遅れと判断した ／ 原因を突き止めるまで止まる ／ サーバー側の処理は基準内で、再現しない ／ — ／ 低（完成報告で知らせる）

## レビューで確定した判断

工程 B 1 往復目（plan-reviewer 設計整合・ビジネス整合、test-coverage-reviewer、codex-reviewer。Codex は `bash .claude/scripts/codex-review.sh` で実行。スクリプトに実行権限が無かった）:
- P0 設計整合: 存在しない `frame_rate` 引数 → `BYTETracker(args)` と既定の `track_buffer` に直した
- P1 設計整合: 追跡の記憶が ADR-0003 の「保持するもの」の外 → ADR-0004 を足す。ultralytics の import を関数の中に。`lap>=0.5.12` の下限
- P1 ビジネス整合・設計整合（一致）: 記憶のキーに保存ファイルの識別を入れる（同じ範囲の解析し直しで古い追跡を返さない）
- P1 テスト網羅・ビジネス整合・Codex（一致）: SC-001 の計測方法を §5 に書いた。E1 に枠・画像・各回の数の一致を足した。B4 を「先頭から順に追跡する」「範囲の先頭が 0 でない」を見分けるケースに置き換え、9 → 0 → 9（E1 と重複）と記憶の呼び出し回数（内部をなぞる）を外した。B1 に未処理（17）と範囲外（5）のフレームを足した
- P2 反映: 範囲判定の共通化、`SavedSequence` を `frame_lookup.py` に 1 つ、ログと例外の扱い、`PersonDetectorNode.tsx` を変更対象に、B5 の引数の assert、B2 の `maxConnections`・`maxInstances`、E2E の片付け、本数を関数で数える
- 2 往復目（設計整合）: P0・P1 なし。P2「info を 1 秒超に限る」を反映。要確認「ADR-0003 を Superseded にするか」は、他の決定が覆らないので補足のリンクに留め、ADR-0004 に改める文を明記すると決めた
- P2 見送り（工程 B）: B3 の box を `pytest.approx` にする（入力の検出の値をそのまま返す設計にしたので完全一致で比べる）。E3 の「進捗なし」の弱さ（プラン 02 と同じく見送り）

工程 F 1 往復目（design・edge-case・security・convention・test-coverage・codex。Codex は指摘なし）:
- P1 convention: `TrackFrame` が pipeline と tracking の 2 箇所 → 提供する tracking の `tracks.py` に 1 つ置き、pipeline が import する
- P1 design: `DetectionOverlay` の props の変更が判断ログに無い → 判断ログ [D] に追記
- P1 test-coverage: F1 の ID が並び順と見分けられない → trackId 3・7 で「ID 3」「ID 7」を期待（「1 始まりの並び順」の実装で Red を確認）
- P1 security: 長い動画で追跡の記憶が際限なく膨らみ、計算が並ぶ → 記憶を件数 4 と追跡の総数 50 万で区切り（直近の 1 件は残す）、計算を同時に 1 本に絞った（待った要求は記憶を再確認して使う）
- P2 反映: 記憶のキーに範囲を入れ、しきい値を 6 桁に丸めた（edge・security）。idx が検出の範囲外なら `ValueError`（edge）。`bytetrack.yaml` を同梱の絶対パスで読む（security）。`lookup_sequence` の読む順の理由をコメントに（edge）。古い docstring・コメントの更新、`TrackerNodeData` の使わない項目の削除、`SavedSequence.key` を `Hashable` にする理由（convention）
- P2 見送り: Ultralytics に版の上限を付ける（依存の指定の変更は `/2-build` の止まる条件に当たる。idx の範囲の確認で、版の違いを黙って通さないようにした。完成報告で知らせる）。`_input_sources` をポート単位にする（今の種別はどれも入力 1 つ。入力が 2 つの種別を足す機能で直す）。ノードの文言の優先順位の共通化と `DetectionOverlay` の改名（2 箇所のうちは共通化しない）。保存ファイルの枠の `x1 <= x2` の検証（解析の既存コード。追跡は落ちない）。記憶のキーが保存の置き換えで変わることのテスト、記憶の総数による追い出し・計算の直列化・idx の範囲外・しきい値の丸めのテスト（どれもレビューの指摘に応えた防御で、受け入れシナリオ・FR・SC に根拠が無い。testing.md「テストの量」により書かない）。`lap` 0.5.14 の出どころの照合（pypi の正規のパッケージで、ハッシュは lock 済み。完成報告で知らせる）
- 要確認 edge: 追跡数が検出数と等しくならない場面（途中で現れた人物の最初のフレーム、0.25 未満の枠）→ 判断ログ [B] で受け入れ済み。完成報告で知らせる
- 2 往復目: test-coverage・security は P0・P1 なし。convention の P1（ADR-0004・§3・判断ログが記憶の新しい作りに追いついていない）→ ADR-0004 の決定と影響、§3、判断ログ [A] を直し、[F] を足した。P2（計算のロックがモジュールのグローバル）→ `TrackCache` に持たせた。P2（プランの見出しが消えていた）→ 戻した
