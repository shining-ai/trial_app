// プラン 01 の画面の受け入れテストのうち、一括解析（プラン 02）の後も残るもの。
// 検出の表示・しきい値はプラン 02 の batch-analysis.spec.ts が受け持つ
import { expect, test } from '@playwright/test'
import { drag, placeNode, setUpPipeline } from './pipeline-page'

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
  await expect(page.getByTestId('frame-input')).toHaveValue('5')
  await expect(page.getByTestId('node-person_detector').getByTestId('node-status')).toHaveText('未解析')
  const imageBefore = await page.getByTestId('frame-image').getAttribute('src')
  const requestsBefore = runRequests

  for (const invalid of ['30', '-1', 'abc']) {
    await page.getByTestId('frame-input').fill(invalid)
    await expect(page.getByTestId('frame-input-error')).toBeVisible()
    await expect(page.getByTestId('frame-image')).toHaveAttribute('src', imageBefore ?? '')
  }

  // 正しい値を入れると送信が 1 回増え、エラーが消える。request イベントは非同期に届くので、
  // 到着を待ってから数え、さらに結果の表示まで待って増えすぎていないことを確かめる
  // （不正な入力で誤って送っていれば、ここで合計が +2 以上になる）
  await page.getByTestId('frame-input').fill('6')
  await expect(page.getByTestId('frame-input-error')).toHaveCount(0)
  await expect.poll(() => runRequests).toBe(requestsBefore + 1)
  await expect(page.getByTestId('frame-image')).toBeVisible()
  expect(runRequests).toBe(requestsBefore + 1)
})

test('「未解析」が出ている状態で接続を削除すると「入力が未接続」になる', async ({ page }) => {
  await setUpPipeline(page, 'e2e-people.mp4')
  await expect(page.getByTestId('node-person_detector').getByTestId('node-status')).toHaveText('未解析')

  // 接続を選択して Delete キーで削除する
  await page.getByTestId('edge').click()
  await page.keyboard.press('Delete')

  await expect(page.getByTestId('edge')).toHaveCount(0)
  await expect(page.getByTestId('node-person_detector').getByTestId('node-status')).toHaveText('入力が未接続')
})
