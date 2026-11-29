import { describe, expect, it } from 'vitest'
import {
  createRunScheduler,
  type RunOutcome,
} from '../../../../src/features/pipeline-editor/runScheduler'

// 手動で resolve / reject できる実行関数の偽物。時間では待たない
type Call = {
  spec: string
  resolve: (value: string) => void
  reject: (error: Error) => void
}

function createFakeExecutor() {
  const calls: Call[] = []
  let running = 0
  let maxConcurrent = 0
  const execute = (spec: string): Promise<string> => {
    running += 1
    maxConcurrent = Math.max(maxConcurrent, running)
    return new Promise<string>((resolve, reject) => {
      calls.push({
        spec,
        resolve: (value) => {
          running -= 1
          resolve(value)
        },
        reject: (error) => {
          running -= 1
          reject(error)
        },
      })
    })
  }
  return {
    execute,
    calls,
    sentSpecs: () => calls.map((c) => c.spec),
    maxConcurrent: () => maxConcurrent,
  }
}

// Promise の後続処理（then / catch）を流し切る
async function flush(): Promise<void> {
  for (let i = 0; i < 10; i += 1) {
    await Promise.resolve()
  }
}

function setup() {
  const fake = createFakeExecutor()
  const shown: RunOutcome<string, string>[] = []
  const scheduler = createRunScheduler<string, string>({
    execute: fake.execute,
    onOutcome: (outcome) => shown.push(outcome),
  })
  return { fake, shown, scheduler }
}

describe('runScheduler', () => {
  it('単独の指定は送られ、その結果が表示される', async () => {
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    expect(fake.sentSpecs()).toEqual(['A'])
    expect(shown).toEqual([])

    fake.calls[0].resolve('result-A')
    await flush()

    expect(shown).toEqual([{ ok: true, spec: 'A', value: 'result-A' }])
  })

  it('A の実行中に B・C が来ると、A の完了時に A は表示されず C だけが送られ、C の完了で C が表示される', async () => {
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    scheduler.request('B')
    scheduler.request('C')
    // A の実行中は B も C も送られない
    expect(fake.sentSpecs()).toEqual(['A'])

    fake.calls[0].resolve('result-A')
    await flush()

    // A は表示されず、保留の最新である C だけが送られる（B は一度も送られない）
    expect(shown).toEqual([])
    expect(fake.sentSpecs()).toEqual(['A', 'C'])

    fake.calls[1].resolve('result-C')
    await flush()

    expect(shown).toEqual([{ ok: true, spec: 'C', value: 'result-C' }])
    expect(fake.sentSpecs()).toEqual(['A', 'C'])
    expect(fake.maxConcurrent()).toBe(1)
  })

  it('最新の指定が失敗したら、そのエラーが表示される', async () => {
    const { fake, shown, scheduler } = setup()
    const error = new Error('run failed')

    scheduler.request('A')
    fake.calls[0].reject(error)
    await flush()

    expect(shown).toEqual([{ ok: false, spec: 'A', error }])
  })

  it('古い指定 A が失敗し新しい指定 B が保留中なら、A のエラーは表示されず B が送られ、B の結果が表示される', async () => {
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    scheduler.request('B')
    fake.calls[0].reject(new Error('A failed'))
    await flush()

    expect(shown).toEqual([])
    expect(fake.sentSpecs()).toEqual(['A', 'B'])

    fake.calls[1].resolve('result-B')
    await flush()

    expect(shown).toEqual([{ ok: true, spec: 'B', value: 'result-B' }])
  })

  it('実行中でない状態で連続して 2 回指定すると、2 本目は保留になり同時に 2 本走らない', async () => {
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    scheduler.request('B')

    expect(fake.sentSpecs()).toEqual(['A'])
    expect(fake.maxConcurrent()).toBe(1)

    fake.calls[0].resolve('result-A')
    await flush()
    expect(fake.sentSpecs()).toEqual(['A', 'B'])
    expect(fake.maxConcurrent()).toBe(1)

    fake.calls[1].resolve('result-B')
    await flush()
    expect(shown).toEqual([{ ok: true, spec: 'B', value: 'result-B' }])
  })

  it('最新の指定の結果を表示した後に来た指定は、待たずにすぐ送られる', async () => {
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    fake.calls[0].resolve('result-A')
    await flush()

    scheduler.request('B')
    expect(fake.sentSpecs()).toEqual(['A', 'B'])

    fake.calls[1].resolve('result-B')
    await flush()
    expect(shown).toEqual([
      { ok: true, spec: 'A', value: 'result-A' },
      { ok: true, spec: 'B', value: 'result-B' },
    ])
  })

  it('同じ値を再指定しても古い実行の結果は表示されず、再指定した分が送られて表示される', async () => {
    // 最新かどうかは値の等しさではなく指定の順番で決まる
    const { fake, shown, scheduler } = setup()

    scheduler.request('A')
    scheduler.request('A')
    fake.calls[0].resolve('stale-A')
    await flush()

    expect(shown).toEqual([])
    expect(fake.sentSpecs()).toEqual(['A', 'A'])

    fake.calls[1].resolve('fresh-A')
    await flush()
    expect(shown).toEqual([{ ok: true, spec: 'A', value: 'fresh-A' }])
  })

  it('execute が同期的に例外を投げても失敗として表示し、次の指定は送られる', async () => {
    const error = new Error('sync failure')
    const sent: string[] = []
    const shown: RunOutcome<string, string>[] = []
    const scheduler = createRunScheduler<string, string>({
      execute: (spec) => {
        sent.push(spec)
        if (spec === 'A') throw error
        return Promise.resolve(`result-${spec}`)
      },
      onOutcome: (outcome) => shown.push(outcome),
    })

    scheduler.request('A')
    await flush()
    scheduler.request('B')
    await flush()

    expect(sent).toEqual(['A', 'B'])
    expect(shown).toEqual([
      { ok: false, spec: 'A', error },
      { ok: true, spec: 'B', value: 'result-B' },
    ])
  })
})
