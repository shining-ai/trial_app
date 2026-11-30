// 再生の受け入れテスト（docs/requirements/playback.md シナリオ 1〜3）。
// 解析は全体で 1 つだけで、e2e-people.mp4 の保存結果を他の spec と共有するため、各テストは自分で解析し、
// 前後に「走っている解析の中断 → 保存ファイルの削除」で片付ける（playwright.config.ts は workers: 1）
import { rm } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page, type Request } from '@playwright/test'
import { detectionCount, setUpTrackingPipeline, trackCount } from './pipeline-page'

const VIDEO = 'e2e-people.mp4'
const LAST_FRAME = 29
const rootDir = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const savedResultPath = path.join(rootDir, 'data', 'analyses', `${VIDEO}.json`)

async function clearAnalysis(request: APIRequestContext): Promise<void> {
  const response = await request.post('/api/analysis/cancel', { data: { video: VIDEO } })
  expect(response.ok()).toBe(true)
  await rm(savedResultPath, { force: true })
}

test.beforeEach(async ({ request }) => {
  await clearAnalysis(request)
})

test.afterEach(async ({ request }) => {
  await clearAnalysis(request)
})

function isRunRequest(request: Request): boolean {
  return request.method() === 'POST' && request.url().endsWith('/api/pipeline/run')
}

// 実行の応答が返ったフレーム番号を順に記録する（表示中の結果がどのフレームのものかを、画面の外から確かめるため）
function recordRespondedFrames(page: Page): number[] {
  const frames: number[] = []
  page.on('response', (response) => {
    const request = response.request()
    if (!isRunRequest(request)) return
    const body = request.postDataJSON() as { frameIndex: number }
    frames.push(body.frameIndex)
  })
  return frames
}

function toggle(page: Page) {
  return page.getByTestId('playback-toggle')
}

async function frameNumber(page: Page): Promise<number> {
  return Number(await page.getByTestId('frame-input').inputValue())
}

// 範囲を変えずに（既定は 0〜29）解析し、終わるまで待つ
async function analyzeWholeVideo(page: Page): Promise<void> {
  await expect(page.getByTestId('analysis-run')).toBeEnabled()
  await page.getByTestId('analysis-run').click()
  await expect(page.getByTestId('analysis-saved')).toHaveText(`解析済み: フレーム 0〜${LAST_FRAME}`)
}

// グラフを組んで解析し、フレーム 0 の結果が出た状態にする
async function prepareAtFrame0(page: Page): Promise<number[]> {
  const responded = recordRespondedFrames(page)
  await setUpTrackingPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)
  await expect(page.getByTestId('frame-input')).toHaveValue('0')
  await expect(page.getByTestId('track-count')).toBeVisible()
  return responded
}

// フレーム n の結果が各ノードに出ていることを確かめる。
// 最後に応答が返ったのがフレーム n で、画像が見え、追跡数 = 検出数で、検出数が動画の区間に合っている
// （0〜9 と 20〜29 は人物あり、10〜19 は人物なし。要件の動画の内訳）
async function expectResultOfFrame(page: Page, responded: number[], n: number): Promise<void> {
  await expect.poll(() => responded[responded.length - 1]).toBe(n)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await expect(page.getByTestId('track-image')).toBeVisible()
  await expect(async () => {
    const detections = await detectionCount(page)
    expect(await trackCount(page)).toBe(detections)
    if (n >= 10 && n <= 19) {
      expect(detections).toBe(0)
    } else {
      expect(detections).toBeGreaterThanOrEqual(1)
    }
  }).toPass()
}

// 止まった後、2 秒の間に次の実行が始まらず、フレーム番号が n のままであることを確かめる。
// 「起きないこと」を確かめる要件（シナリオ 2・3 の「2 秒待っても」）のため、期限つきの待ちを使う。
// testing.md「時間で待たない」の例外として人間と決めた（プラン 04 の 3 判断済みの論点）
async function expectStaysAt(page: Page, n: number): Promise<void> {
  await expect(page.waitForRequest(isRunRequest, { timeout: 2_000 })).rejects.toMatchObject({
    name: 'TimeoutError',
  })
  await expect(page.getByTestId('frame-input')).toHaveValue(String(n))
}

test('再生を押すとフレームが進み、フレーム 29 の結果を表示したところで自動で止まり、再生を押せなくなる', async ({
  page,
}) => {
  const responded = await prepareAtFrame0(page)
  await expect(toggle(page)).toHaveText('再生')

  await toggle(page).click()

  await expect(toggle(page)).toHaveText('停止')
  // 30 フレーム分の実行を待つので、この待ちだけ既定の 15 秒より長くする
  await expect(page.getByTestId('frame-input')).toHaveValue(String(LAST_FRAME), { timeout: 60_000 })
  await expect(toggle(page)).toHaveText('再生', { timeout: 60_000 })
  await expect(toggle(page)).toBeDisabled()
  await expectResultOfFrame(page, responded, LAST_FRAME)
})

test('再生中にフレーム 5 以上で停止を押すと、そのフレームで止まり、2 秒たってもフレーム番号は変わらない', async ({
  page,
}) => {
  const responded = await prepareAtFrame0(page)

  await toggle(page).click()
  await expect(toggle(page)).toHaveText('停止')
  await expect.poll(() => frameNumber(page), { intervals: [50] }).toBeGreaterThanOrEqual(5)
  await toggle(page).click()

  await expect(toggle(page)).toHaveText('再生')
  const n = await frameNumber(page)
  expect(n).toBeGreaterThanOrEqual(5)
  expect(n).toBeLessThan(LAST_FRAME)
  await expectResultOfFrame(page, responded, n)
  await expectStaysAt(page, n)
})

test('再生中にフレーム番号の欄へ 25 を入れると、再生が止まり、フレーム 25 の結果が出て、2 秒たっても 25 のまま', async ({
  page,
}) => {
  const responded = await prepareAtFrame0(page)

  await toggle(page).click()
  await expect.poll(() => frameNumber(page), { intervals: [50] }).toBeGreaterThanOrEqual(1)
  // 自動で止まった後に入れると、手で指定したときに止める振る舞いを確かめられないので、再生中であることを先に確かめる
  await expect(toggle(page)).toHaveText('停止')
  await page.getByTestId('frame-input').fill('25')

  await expect(toggle(page)).toHaveText('再生')
  await expect(page.getByTestId('frame-input')).toHaveValue('25')
  await expectResultOfFrame(page, responded, 25)
  await expectStaysAt(page, 25)
})
