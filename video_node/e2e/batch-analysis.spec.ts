// 一括解析の受け入れテスト（docs/requirements/batch-analysis.md シナリオ 1-1〜1-4）。
// 解析は全体で 1 つだけで、e2e-people.mp4 の保存結果を共有するため、各テストは自分で解析し、
// 前後に「走っている解析の中断 → 保存ファイルの削除」で片付ける（playwright.config.ts は workers: 1）
import { rm } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { confidences, detectionCount, setUpPipeline } from './pipeline-page'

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

function detectorStatus(page: Page) {
  return page.getByTestId('node-person_detector').getByTestId('node-status')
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

test('未解析のフレームは「未解析」と画像だけが出て、範囲 0〜29 を解析すると進捗の後に検出の結果が出る', async ({
  page,
}) => {
  await setUpPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await showFrame(page, 5)

  await expect(detectorStatus(page)).toHaveText('未解析')
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await expect(page.getByTestId('detection-count')).toHaveCount(0)
  await expect(page.getByTestId('analysis-start')).toHaveValue('0')
  await expect(page.getByTestId('analysis-end')).toHaveValue('29')

  await page.getByTestId('analysis-run').click()

  await expect(page.getByTestId('analysis-progress')).toHaveText(/^\d+ \/ 30 フレーム（\d+%）$/)
  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 0〜29')
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const count = await detectionCount(page)
  expect(count).toBeGreaterThanOrEqual(3)
  await expect(page.getByTestId('detection-box')).toHaveCount(count)
  const values = await confidences(page)
  expect(values).toHaveLength(count)
  for (const value of values) {
    expect(value).toBeGreaterThanOrEqual(0.5)
  }
})

test('解析を終えた後に画面を再読み込みしても、動画を選ぶだけで同じ結果が出る', async ({ page }) => {
  await setUpPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)
  await showFrame(page, 5)
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const countBefore = await detectionCount(page)
  const valuesBefore = await confidences(page)

  await page.reload()
  await setUpPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await showFrame(page, 5)

  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 0〜29')
  await expect(page.getByTestId('detection-count')).toHaveText(`検出数 ${countBefore}`)
  expect(await confidences(page)).toEqual(valuesBefore)
})

test('解析後にしきい値を 0.95 にすると、解析し直さずに 0.95 以上の枠だけになり、0.50 に戻すと元の数に戻る', async ({
  page,
}) => {
  await setUpPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await analyzeWholeVideo(page)
  await showFrame(page, 5)
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const before = await detectionCount(page)

  await page.getByTestId('threshold-slider').fill('0.95')

  await expect(page.getByTestId('threshold-value')).toHaveText('0.95')
  // しきい値が変わった時点で古い結果は消える（処理中）。新しい結果の表示を待ってから読む
  await expect(page.getByTestId('detection-count')).toBeVisible()
  await expect.poll(() => detectionCount(page)).toBeLessThanOrEqual(before)
  const values = await confidences(page)
  expect(values).toHaveLength(await detectionCount(page))
  for (const value of values) {
    expect(value).toBeGreaterThanOrEqual(0.95)
  }
  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 0〜29')
  await expect(page.getByTestId('analysis-progress')).toHaveCount(0)

  await page.getByTestId('threshold-slider').fill('0.5')

  await expect(page.getByTestId('threshold-value')).toHaveText('0.50')
  await expect.poll(() => detectionCount(page)).toBe(before)
})

test('範囲 10〜19 を解析すると、フレーム 15 は検出数 0、フレーム 5 は「解析範囲外」になる', async ({ page }) => {
  await setUpPipeline(page, VIDEO)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await page.getByTestId('analysis-start').fill('10')
  await page.getByTestId('analysis-end').fill('19')

  await page.getByTestId('analysis-run').click()
  await expect(page.getByTestId('analysis-saved')).toHaveText('解析済み: フレーム 10〜19')

  await showFrame(page, 15)
  await expect(page.getByTestId('detection-count')).toHaveText('検出数 0')
  await expect(page.getByTestId('detection-box')).toHaveCount(0)
  await expect(page.getByTestId('frame-image')).toBeVisible()

  await showFrame(page, 5)
  await expect(detectorStatus(page)).toHaveText('解析範囲外')
  await expect(page.getByTestId('detection-count')).toHaveCount(0)
})
