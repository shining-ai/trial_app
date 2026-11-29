---
paths:
  - "src/**"
  - "app/**"
  - "apps/**"
  - "backend/**"
  - "services/**"
  - "packages/**"
---
# logging（構造化・要約・秘密値禁止）

共通ロガーは backend が `backend/src/video_node/lib/logging.py`、frontend が `frontend/src/lib/logger.ts`。どちらもプラン 01 で作った。

## ルール

1. 業務コードで `print` / `console.log` / `console.error` を直接使わない。ログは上記の共通ロガーを経由する。直書きすると相関 ID の付与とマスク処理を迂回する
2. ラップするのは外部 I/O・副作用・失敗しうる処理だけ（動画の読み込み・モデルの読み込み・推論・グラフ JSON の読み書き）。純粋関数はラップしない
3. エラーは記録したあと必ず再スローする。握りつぶして正常系を返さない。ライブラリの例外は I/O 層で `err` 付きで記録し、ドメイン例外として投げ直す（`raise ... from e`）。グラフ実行の境界でドメイン例外をノードの `error` 状態に変えて応答に載せるのは握りつぶしに当たらない（`ok` にはしない）
4. 引数は要約だけを記録する（ID など）。オブジェクトを丸ごと渡さない
5. `info` を出すのは外部 API の成功・1 秒を超える処理・重要イベントだけ。それ以外の成功は黙る

## エラーに添えるもの（AI が読める形にする）

どの関数が・どんな入力で・誰の操作で失敗したかを添える。「Something went wrong」の 1 行では人間も AI も原因にたどり着けない。

| キー | 内容 |
| --- | --- |
| `level` | `info` / `error`（backend。省略時は `err` があれば `error`） |
| `name` | `domain.function` 形式（例: `invoice.createDraft`） |
| `requestId` / `traceId` | リクエスト単位の相関 ID |
| `subjectId` | 関連する主体の ID（ユーザー・デバイスなど） |
| `err` | `{ name, message, stack }` に整形 |
| `ms` | 所要時間 |

## 秘密値をログに流さない

認証トークン・パスワード再設定リンク・API キー・カード / 口座情報・生の個人情報は、いかなるログにも書かない。マスクするキーの一覧は共通ロガーに 1 箇所で持つ。

```ts
// ❌ リンクは実質パスワード
console.log("reset link generated", email, link);
// ✅ 共通関数経由で要約のみ
log.info("auth.sendResetLink", { emailDomain: email.split("@")[1] });
```
