#!/usr/bin/env bash
# 別系統の AI（OpenAI Codex CLI）に差分や文書をレビューさせる。
# Claude とは学習の癖が違うため、同系統では共有してしまう見落としを拾う（書籍 7.3.6）。
# 実行は読み取り専用サンドボックス。ファイルは変更しない。実装の経緯は渡さず、差分と基準文書だけを渡す。
#
# 使い方:
#   codex-review.sh diff   [--focus "観点"] [--plan PATH] [-- <pathspec>...]   # git diff HEAD（未コミットの変更 + 未追跡ファイル）
#   codex-review.sh base   <branch> [--focus "観点"] [--plan PATH] [-- <pathspec>...]  # git diff <branch>...HEAD
#   codex-review.sh file   <path> [--focus "観点"] [--plan PATH]                 # 文書（プランなど）そのもの
# 出力: 標準出力に Codex の最終メッセージ（P0〜P2）。同じ内容を $OUT にも書く。
set -euo pipefail

MODE="${1:-}"; shift || true
FOCUS="プランとの乖離（不足と、プランにない変更の混入）と、バグの候補（異常系・境界値・失敗経路）"
PLAN=""
ARG=""
PATHSPEC=()
case "$MODE" in
  diff) ;;
  base|file) ARG="${1:-}"; shift || { echo "usage: $0 $MODE <arg>" >&2; exit 2; } ;;
  *) sed -n '2,12p' "$0" >&2; exit 2 ;;
esac
while [ $# -gt 0 ]; do
  case "$1" in
    --focus) FOCUS="$2"; shift 2 ;;
    --plan) PLAN="$2"; shift 2 ;;
    --) shift; PATHSPEC=("$@"); break ;;
    *) echo "unknown option: $1" >&2; exit 2 ;;
  esac
done

command -v codex >/dev/null || { echo "codex CLI が無い。npm install -g @openai/codex && codex login" >&2; exit 3; }

ROOT="$(git rev-parse --show-toplevel)"
OUT="${CODEX_REVIEW_OUT:-$(mktemp -t codex-review.XXXXXX.md)}"
INPUT="$(mktemp -t codex-review-input.XXXXXX)"
trap 'rm -f "$INPUT"' EXIT

# レビュー対象を 1 つの入力にまとめる
case "$MODE" in
  diff)
    {
      git -C "$ROOT" diff HEAD -- "${PATHSPEC[@]}"
      # 未追跡ファイルは新規ファイルとして差分化する
      git -C "$ROOT" ls-files --others --exclude-standard -- "${PATHSPEC[@]}" | while read -r f; do
        git -C "$ROOT" diff --no-index -- /dev/null "$f" || true
      done
    } > "$INPUT" ;;
  base) git -C "$ROOT" diff "$ARG"...HEAD -- "${PATHSPEC[@]}" > "$INPUT" ;;
  file) cat "$ARG" > "$INPUT" ;;
esac
[ -s "$INPUT" ] || { echo "レビュー対象が空（差分なし）" >&2; exit 4; }

read -r -d '' PROMPT <<PROMPT_EOF || true
あなたは独立したコードレビューアーである。書いた本人ではなく、実装の経緯も知らない前提で読む。
下の <stdin> ブロックがレビュー対象（$([ "$MODE" = file ] && echo "文書そのもの" || echo "unified diff")）である。
判定の基準は、リポジトリの .claude/rules/review.md と、対象パスに一致する .claude/rules/*.md${PLAN:+、およびプラン $PLAN}。必要な範囲だけ読む。
観点: $FOCUS
報告の形式:
- P0（必須修正）/ P1（推奨修正）/ P2（軽微）に分類し、P0 から順に並べる
- 各指摘に file:line（文書なら節）と、どの基準のどの記述とずれるか、壊れる入力の実例を添える
- 観点の外の一般論は書かない。確証が無いものは「要確認」として分ける
- 指摘が無ければ、確認した項目を列挙してそう書く
ファイルは一切変更しない。コマンドは読むためだけに使う。日本語で書く。
PROMPT_EOF

cd "$ROOT"
# プロンプトを引数で渡すと、パイプした標準入力は <stdin> ブロックとして自動で後ろに付く
LOG="${OUT%.md}.log"
status=0
codex exec --sandbox read-only --ephemeral --color never -o "$OUT" "$PROMPT" < "$INPUT" > "$LOG" 2>&1 || status=$?
if [ -s "$OUT" ]; then
  cat "$OUT"
  echo; echo "[codex-review] mode=$MODE focus=$FOCUS out=$OUT log=$LOG"
else
  echo "[codex-review] Codex から出力が得られなかった（exit $status）。codex login と https_proxy を確認する。ログ: $LOG" >&2
  tail -20 "$LOG" >&2
  exit "${status:-1}"
fi
