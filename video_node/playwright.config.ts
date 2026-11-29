import { defineConfig, devices } from '@playwright/test'

const baseURL = process.env.E2E_BASE_URL ?? 'http://localhost:5173'

// ガード: E2E はローカルの開発環境にだけ向ける。別ホストを指していたら実行前に止める
const host = new URL(baseURL).hostname
if (!['localhost', '127.0.0.1'].includes(host)) {
  throw new Error(`E2E_BASE_URL must point to localhost, got: ${baseURL}`)
}

export default defineConfig({
  testDir: './e2e',
  globalSetup: './e2e/global-setup.ts',
  // 初回の推論などで画面の更新が遅れることがあるため既定の 5 秒より長くする
  expect: { timeout: 15_000 },
  fullyParallel: true,
  forbidOnly: !!process.env.CI,
  reporter: 'list',
  use: {
    baseURL,
    trace: 'retain-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  // 起動済みなら再利用する。未起動なら Docker Compose で backend と frontend を立ち上げる
  webServer: {
    command: 'docker compose up --build',
    url: baseURL,
    reuseExistingServer: true,
    timeout: 600_000,
  },
})
