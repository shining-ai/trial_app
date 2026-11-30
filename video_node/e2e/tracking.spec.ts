// 追跡の受け入れテスト（docs/requirements/tracking.md シナリオ 1〜3。シナリオ 4 は backend の単体 B1）。
// 解析は全体で 1 つだけで、e2e-people.mp4 の保存結果を batch-analysis.spec.ts と共有するため、各テストは自分で解析し、
// 前後に「走っている解析の中断 → 保存ファイルの削除」で片付ける（playwright.config.ts は workers: 1）
import { rm } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { detectionCount, setUpTrackingPipeline, trackCount } from './pipeline-page'

const VIDEO = 'e2e-people.mp4'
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

function trackerNode(page: Page) {
  return page.getByTestId('node-tracker')
}

async function showFrame(page: Page, frame: number): Promise<void> {
  await page.getByTestId('frame-input').fill(String(frame))
  await expect(page.getByTestId('frame-input')).toHaveValue(String(frame))
}

// 範囲を変えずに（既定は 0〜29）解析し、終わるまで待つ
async function analyzeWholeVideo(page: Page): Promise<void> {
  await expect(page.getByTestId('analysis-run')).toBeEnabled()
  await page.getByTestId('analysis-run').click()
  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 0〜29')
}

type TrackView = {
  count: number
  labels: string[]
  boxes: { x: string | null; y: string | null; width: string | null; height: string | null }[]
}

// フレームを表示し、追跡ノードの結果が出るのを待って読む。
// 追跡数 = 人物検出の検出数 = 枠の数 = ID の数で、画像が見えていることも確かめる（シナリオ 1）
async function showFrameAndReadTracks(page: Page, frame: number): Promise<TrackView> {
  await showFrame(page, frame)
  await expect(page.getByTestId('track-count')).toBeVisible()
  await expect(page.getByTestId('detection-count')).toBeVisible()
  await expect(trackerNode(page).getByTestId('track-image')).toBeVisible()
  const count = await trackCount(page)
  expect(await detectionCount(page)).toBe(count)
  await expect(page.getByTestId('track-box')).toHaveCount(count)
  await expect(page.getByTestId('track-label')).toHaveCount(count)
  const labels = (await page.getByTestId('track-label').allTextContents()).map((text) => text.trim())
  const boxes = await page.getByTestId('track-box').evaluateAll((elements) =>
    elements.map((element) => ({
      x: element.getAttribute('x'),
      y: element.getAttribute('y'),
      width: element.getAttribute('width'),
      height: element.getAttribute('height'),
    })),
  )
  return { count, labels, boxes }
}

test('フレーム 9 → 0 → 9 で、追跡数は検出数と等しく、フレーム 0 と 9 の ID の組は同じで、2 回目のフレーム 9 は 1 回目と同じ ID・枠になる', async ({
  page,
}) => {
  await setUpTrackingPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)

  const first9 = await showFrameAndReadTracks(page, 9)
  const frame0 = await showFrameAndReadTracks(page, 0)
  const second9 = await showFrameAndReadTracks(page, 9)

  expect(first9.count).toBeGreaterThanOrEqual(3)
  for (const label of first9.labels) {
    expect(label).toMatch(/^ID [1-9]\d*$/)
  }
  expect([...frame0.labels].sort()).toEqual([...first9.labels].sort())
  expect(second9.labels).toEqual(first9.labels)
  expect(second9.boxes).toEqual(first9.boxes)
})

test('フレーム 15 は追跡数 0 で枠のない画像が出て、フレーム 25 は追跡数が検出数と等しい', async ({ page }) => {
  await setUpTrackingPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)

  await showFrame(page, 15)
  await expect(page.getByTestId('track-count')).toHaveText('追跡数 0')
  await expect(page.getByTestId('track-box')).toHaveCount(0)
  await expect(trackerNode(page).getByTestId('track-image')).toBeVisible()

  await showFrame(page, 25)
  await expect(page.getByTestId('track-count')).toBeVisible()
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const count = await trackCount(page)
  expect(count).toBeGreaterThanOrEqual(1)
  expect(await detectionCount(page)).toBe(count)
})

test('しきい値を 0.95 にすると、解析し直さずに追跡数が検出数と等しくなり、0.50 に戻すと元の追跡数に戻る', async ({
  page,
}) => {
  await setUpTrackingPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)
  await showFrame(page, 5)
  await expect(page.getByTestId('track-count')).toBeVisible()
  const before = await trackCount(page)

  await page.getByTestId('threshold-slider').fill('0.95')

  await expect(page.getByTestId('threshold-value')).toHaveText('0.95')
  // しきい値が変わった時点で古い結果は消える（処理中）。新しい結果が出てから、同じ応答の 2 つの数を比べる
  await expect(page.getByTestId('track-count')).toBeVisible()
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const after = await trackCount(page)
  expect(await detectionCount(page)).toBe(after)
  expect(after).toBeLessThanOrEqual(before)
  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 0〜29')
  await expect(page.getByTestId('analysis-progress')).toHaveCount(0)

  await page.getByTestId('threshold-slider').fill('0.5')

  await expect(page.getByTestId('threshold-value')).toHaveText('0.50')
  await expect.poll(() => trackCount(page).catch(() => null)).toBe(before)
})
