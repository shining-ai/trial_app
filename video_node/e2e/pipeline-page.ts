// E2E で使う画面の操作（ノードの配置・接続・表示の読み取り）。シナリオの spec から共通で使う
import { expect, type Locator, type Page } from '@playwright/test'

// ノードはパレットのクリックで置く
export async function placeNode(
  page: Page,
  type: 'video_input' | 'person_detector' | 'tracker',
): Promise<void> {
  const button = page.getByTestId(`palette-${type}`)
  await expect(button).toBeEnabled()
  await button.click()
}

// 出力ハンドルから入力ハンドルへマウスでドラッグして接続する
export async function drag(page: Page, from: Locator, to: Locator): Promise<void> {
  const fromBox = await from.boundingBox()
  const toBox = await to.boundingBox()
  if (!fromBox || !toBox) throw new Error('handle is not visible')
  await page.mouse.move(fromBox.x + fromBox.width / 2, fromBox.y + fromBox.height / 2)
  await page.mouse.down()
  await page.mouse.move(toBox.x + toBox.width / 2, toBox.y + toBox.height / 2, { steps: 10 })
  await page.mouse.up()
}

// 動画入力ノードと人物検出ノードを置いて接続し、動画を選ぶ
export async function setUpPipeline(page: Page, video: string): Promise<void> {
  await page.goto('/')
  await placeNode(page, 'video_input')
  await placeNode(page, 'person_detector')
  await drag(page, page.getByTestId('port-out-image'), page.getByTestId('port-in-image'))
  await expect(page.getByTestId('edge')).toHaveCount(1)
  await page.getByTestId('video-select').selectOption(video)
}

// 動画入力 → 人物検出 → 追跡を置いて接続し、動画を選ぶ
export async function setUpTrackingPipeline(page: Page, video: string): Promise<void> {
  await setUpPipeline(page, video)
  await placeNode(page, 'tracker')
  await drag(page, page.getByTestId('port-out-detections'), page.getByTestId('port-in-detections'))
  await expect(page.getByTestId('edge')).toHaveCount(2)
}

export async function trackCount(page: Page): Promise<number> {
  const text = await page.getByTestId('track-count').innerText()
  const match = /^追跡数 (\d+)$/.exec(text.trim())
  if (!match) throw new Error(`unexpected track count text: ${text}`)
  return Number(match[1])
}

export async function detectionCount(page: Page): Promise<number> {
  const text = await page.getByTestId('detection-count').innerText()
  const match = /^検出数 (\d+)$/.exec(text.trim())
  if (!match) throw new Error(`unexpected detection count text: ${text}`)
  return Number(match[1])
}

export async function confidences(page: Page): Promise<number[]> {
  const texts = await page.getByTestId('detection-confidence').allInnerTexts()
  return texts.map(Number)
}
