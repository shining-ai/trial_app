import { expect, test, type Locator, type Page } from '@playwright/test'

// ノードはパレットのクリックで置く
async function placeNode(page: Page, type: 'video_input' | 'person_detector'): Promise<void> {
  const button = page.getByTestId(`palette-${type}`)
  await expect(button).toBeEnabled()
  await button.click()
}

// 出力ハンドルから入力ハンドルへマウスでドラッグして接続する
async function drag(page: Page, from: Locator, to: Locator): Promise<void> {
  const fromBox = await from.boundingBox()
  const toBox = await to.boundingBox()
  if (!fromBox || !toBox) throw new Error('handle is not visible')
  await page.mouse.move(fromBox.x + fromBox.width / 2, fromBox.y + fromBox.height / 2)
  await page.mouse.down()
  await page.mouse.move(toBox.x + toBox.width / 2, toBox.y + toBox.height / 2, { steps: 10 })
  await page.mouse.up()
}

// 動画入力ノードと人物検出ノードを置いて接続し、動画を選ぶ
async function setUpPipeline(page: Page, video: string): Promise<void> {
  await page.goto('/')
  await placeNode(page, 'video_input')
  await placeNode(page, 'person_detector')
  await drag(page, page.getByTestId('port-out-image'), page.getByTestId('port-in-image'))
  await expect(page.getByTestId('edge')).toHaveCount(1)
  await page.getByTestId('video-select').selectOption(video)
}

async function detectionCount(page: Page): Promise<number> {
  const text = await page.getByTestId('detection-count').innerText()
  const match = /^検出数 (\d+)$/.exec(text.trim())
  if (!match) throw new Error(`unexpected detection count text: ${text}`)
  return Number(match[1])
}

async function confidences(page: Page): Promise<number[]> {
  const texts = await page.getByTestId('detection-confidence').allInnerTexts()
  return texts.map(Number)
}

test('動画入力ノードの画像出力を人物検出ノードの画像入力につなぐと、接続が 1 本できる', async ({ page }) => {
  await page.goto('/')
  await placeNode(page, 'video_input')
  await placeNode(page, 'person_detector')
  await expect(page.getByTestId('edge')).toHaveCount(0)

  await drag(page, page.getByTestId('port-out-image'), page.getByTestId('port-in-image'))

  await expect(page.getByTestId('edge')).toHaveCount(1)
})

test('型の合わない接続は拒否され、正しい組み合わせだけが接続できる', async ({ page }) => {
  await page.goto('/')
  await placeNode(page, 'video_input')
  await placeNode(page, 'person_detector')
  await placeNode(page, 'person_detector')
  await expect(page.getByTestId('edge')).toHaveCount(0)

  // 検出結果の出力 → 画像の入力は型が違うので拒否される
  await drag(page, page.getByTestId('port-out-detections').first(), page.getByTestId('port-in-image').nth(1))
  await expect(page.getByTestId('edge')).toHaveCount(0)

  // 画像の出力 → 画像の入力は接続できる
  await drag(page, page.getByTestId('port-out-image'), page.getByTestId('port-in-image').first())
  await expect(page.getByTestId('edge')).toHaveCount(1)
})

test('動画のフレーム 5 を選ぶと、画像と検出数と同数の枠・0.50 以上の信頼度が表示される', async ({ page }) => {
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await page.getByTestId('frame-input').fill('5')
  // フレーム 0〜9 は同じ画なので、指定がフレーム 5 に変わったことを確かめてから読む
  // （画面は今の指定の結果だけを出すので、指定が 5 なら表示はフレーム 5 の結果）
  await expect(page.getByTestId('frame-input')).toHaveValue('5')

  await expect(page.getByTestId('detection-count')).toBeVisible()
  await expect(page.getByTestId('frame-image')).toBeVisible()
  const count = await detectionCount(page)
  expect(count).toBeGreaterThanOrEqual(3)
  await expect(page.getByTestId('detection-box')).toHaveCount(count)
  const values = await confidences(page)
  expect(values).toHaveLength(count)
  for (const value of values) {
    expect(value).toBeGreaterThanOrEqual(0.5)
  }
})

test('人物のいないフレーム 15 では、画像は表示され検出数 0・枠 0 個になる', async ({ page }) => {
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await page.getByTestId('frame-input').fill('15')

  await expect(page.getByTestId('detection-count')).toHaveText('検出数 0')
  await expect(page.getByTestId('detection-box')).toHaveCount(0)
  await expect(page.getByTestId('frame-image')).toBeVisible()
})

test('読めない動画を選ぶと、動画ノードに読めない旨・検出ノードに「上流でエラー」が出る', async ({ page }) => {
  await setUpPipeline(page, 'e2e-broken.mp4')

  await expect(page.getByTestId('node-video_input').getByTestId('node-status')).toHaveText('動画を読み込めません')
  await expect(page.getByTestId('node-person_detector').getByTestId('node-status')).toHaveText('上流でエラー')
  await expect(page.getByTestId('frame-image')).toHaveCount(0)
})

test('範囲外・負数・文字のフレーム入力は欄にエラーが出て、再実行されず表示も変わらない', async ({ page }) => {
  let runRequests = 0
  page.on('request', (request) => {
    if (request.method() === 'POST' && new URL(request.url()).pathname === '/api/pipeline/run') {
      runRequests += 1
    }
  })
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await page.getByTestId('frame-input').fill('5')
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const countBefore = await detectionCount(page)
  const requestsBefore = runRequests

  for (const invalid of ['30', '-1', 'abc']) {
    await page.getByTestId('frame-input').fill(invalid)
    await expect(page.getByTestId('frame-input-error')).toBeVisible()
    await expect(page.getByTestId('detection-count')).toHaveText(`検出数 ${countBefore}`)
    await expect(page.getByTestId('frame-image')).toBeVisible()
  }

  // 正しい値を入れると送信が 1 回増え、エラーが消える。request イベントは非同期に届くので、
  // 到着を待ってから数え、さらに結果の表示まで待って増えすぎていないことを確かめる
  // （不正な入力で誤って送っていれば、ここで合計が +2 以上になる）
  await page.getByTestId('frame-input').fill('6')
  await expect(page.getByTestId('frame-input-error')).toHaveCount(0)
  await expect.poll(() => runRequests).toBe(requestsBefore + 1)
  await expect(page.getByTestId('detection-count')).toBeVisible()
  expect(runRequests).toBe(requestsBefore + 1)
})

test('しきい値を 0.80 に上げると検出数が減り、残った信頼度はすべて 0.80 以上になる', async ({ page }) => {
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('frame-image')).toBeVisible()
  await page.getByTestId('frame-input').fill('5')
  await expect(page.getByTestId('frame-input')).toHaveValue('5')
  await expect(page.getByTestId('detection-count')).toBeVisible()
  const before = await detectionCount(page)
  expect(before).toBeGreaterThanOrEqual(1)

  await page.getByTestId('threshold-slider').fill('0.8')

  await expect(page.getByTestId('threshold-value')).toHaveText('0.80')
  await expect.poll(() => detectionCount(page)).toBeLessThan(before)
  // 0 件だと下の信頼度の確認が空回りするので、残る件数があることも確かめる
  // （e2e-people.mp4 のフレーム 5 は 0.80 以上が 2 件。0.95 では 0 件になるため 0.80 にした）
  const after = await detectionCount(page)
  expect(after).toBeGreaterThanOrEqual(1)
  const values = await confidences(page)
  expect(values).toHaveLength(after)
  for (const value of values) {
    expect(value).toBeGreaterThanOrEqual(0.8)
  }
})

test('検出数が出ている状態で接続を削除すると、検出数が消えて「入力が未接続」になる', async ({ page }) => {
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('detection-count')).toBeVisible()

  // 接続を選択して Delete キーで削除する
  await page.getByTestId('edge').click()
  await page.keyboard.press('Delete')

  await expect(page.getByTestId('edge')).toHaveCount(0)
  await expect(page.getByTestId('detection-count')).toHaveCount(0)
  await expect(page.getByTestId('node-person_detector').getByTestId('node-status')).toHaveText('入力が未接続')
})
