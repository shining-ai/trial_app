// 実行の指定を順番に流し、最新の指定の結果だけを表示に渡すスケジューラ（純粋。React に依存しない）
// - 実行中のリクエストは常に 1 本だけ
// - 実行中に来た指定は最新の 1 つだけ保留し、それより前の保留は捨てる（送らない）
// - 完了した結果（成功・失敗とも）が最新の指定でなければ表示せず、保留分を送る

export type RunOutcome<S, R> =
  | { ok: true; spec: S; value: R }
  | { ok: false; spec: S; error: unknown }

export type RunSchedulerDeps<S, R> = {
  execute: (spec: S) => Promise<R>
  onOutcome: (outcome: RunOutcome<S, R>) => void
}

export type RunScheduler<S> = {
  request: (spec: S) => void
}

type Ticket<S> = { seq: number; spec: S }

export function createRunScheduler<S, R>(deps: RunSchedulerDeps<S, R>): RunScheduler<S> {
  // 最新かどうかは値の等しさではなく指定の順番（seq）で判定する
  let latestSeq = 0
  let running = false
  let pending: Ticket<S> | null = null

  const start = (ticket: Ticket<S>): void => {
    running = true
    // execute が同期的に例外を投げても失敗として同じ経路で扱う
    new Promise<R>((resolve) => resolve(deps.execute(ticket.spec))).then(
      (value) => finish(ticket, { ok: true, spec: ticket.spec, value }),
      (error: unknown) => finish(ticket, { ok: false, spec: ticket.spec, error }),
    )
  }

  const finish = (ticket: Ticket<S>, outcome: RunOutcome<S, R>): void => {
    running = false
    if (ticket.seq === latestSeq) {
      deps.onOutcome(outcome)
    }
    if (pending !== null) {
      const next = pending
      pending = null
      start(next)
    }
  }

  return {
    request(spec: S): void {
      latestSeq += 1
      const ticket = { seq: latestSeq, spec }
      if (running) {
        pending = ticket
        return
      }
      start(ticket)
    },
  }
}
