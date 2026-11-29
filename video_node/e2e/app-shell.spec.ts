import { expect, test } from '@playwright/test'

test('画面を開くとアプリ名の見出しが表示される', async ({ page }) => {
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: 'Video Node' })).toBeVisible()
})

test('フロントエンド経由でバックエンドのヘルスチェックに到達できる', async ({ request }) => {
  const response = await request.get('/api/health')
  expect(response.status()).toBe(200)
  expect(await response.json()).toEqual({ status: 'ok' })
})
