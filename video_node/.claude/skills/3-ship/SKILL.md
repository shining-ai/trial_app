---
name: 3-ship
description: 人間が完成報告を確認して承認した後に、機能ブランチを push し、/2-build が下書きした PR 本文で GitHub に PR を作る。引数に merge があればマージまで行う。人間が打ったときだけ動く
argument-hint: "[merge（任意。付けるとマージまで）]"
disable-model-invocation: true
---
# 3-ship（最後: 人間の承認を受けて出す）

人間がこのコマンドを打ったことが、push と PR 作成の明示的な指示になる。マージは引数に `merge` があるときだけ。

## 1. 確かめる

- `feature/<機能名>` に居て、プランの `状態:` が `実装済み` であること。違えば止めて `/2-build` を案内する
- 未コミットの変更が無いこと。あれば内容を示して止める（勝手にコミットしない）
- `docs/pr/<branch>.md` があること。無ければ `/2-build <プラン> report` を案内する
- 最後のコミットの後でコミット前テスト一式が通っていること（完成報告の後に人間が手を入れていたら、流し直して出力を示す。落ちたら止める）

## 2. 出す

- `git push -u origin <branch>`
- `gh pr create --base main --title "<機能名>: <要約>" --body-file docs/pr/<branch>.md`。`gh` が無い・認証切れなら、PR 本文のパスと手で作る手順を示す
- 引数に `merge` があるときだけ: CI があれば結果を待ち、通ったら `gh pr merge --merge --delete-branch`（CI が落ちたら止める）。`gh` が無ければ `main` を fast-forward して push し、機能ブランチを手元と origin から消す。force push はしない

## 3. 報告する

PR の URL（またはマージ後の `main` の先頭コミット）を示す。
