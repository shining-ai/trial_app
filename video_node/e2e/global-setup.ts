// E2E の事前準備: (1) E2E 用の動画を作る (2) バックエンドの起動を待つ (3) 検出モデルを暖機する。
// webServer は globalSetup より先に起動し終わっている。暖機の失敗は例外で止める（スキップしない）。
// 暖機は e2e-people.mp4 の範囲 0〜0 を解析して終わるまで待ち、保存された結果は消す（他のテストに残さない）
import { execFileSync } from 'node:child_process'
import { mkdir, rm } from 'node:fs/promises'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { FullConfig } from '@playwright/test'

const rootDir = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const HEALTH_TIMEOUT_MS = 120_000
const WARMUP_TIMEOUT_MS = 300_000
const UNUSABLE_CODES = ['gpu_unavailable', 'model_unavailable']

const WARMUP_VIDEO = 'e2e-people.mp4'
const POLL_INTERVAL_MS = 500

type AnalysisStatus = {
  saved: { start: number; end: number } | null
  running: { video: string } | null
  failure: { frameIndex: number; code: string } | null
}

async function waitForHealth(baseURL: string): Promise<void> {
  const deadline = Date.now() + HEALTH_TIMEOUT_MS
  let lastError = 'no response'
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${baseURL}/api/health`)
      if (response.ok) return
      lastError = `status ${response.status}`
    } catch (error) {
      lastError = String(error)
    }
    await new Promise((resolve) => setTimeout(resolve, 1000))
  }
  throw new Error(`backend did not become healthy: ${lastError}`)
}

async function readStatus(response: Response): Promise<AnalysisStatus> {
  if (!response.ok) {
    throw new Error(`analysis request failed: status ${response.status} ${await response.text()}`)
  }
  return (await response.json()) as AnalysisStatus
}

// 範囲 0〜0 を解析し、終わるまで待つ（初回はモデルの読み込みとダウンロードを含む）
async function warmUpDetector(baseURL: string): Promise<void> {
  let status = await readStatus(
    await fetch(`${baseURL}/api/analysis/start`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ video: WARMUP_VIDEO, start: 0, end: 0 }),
    }),
  )
  const deadline = Date.now() + WARMUP_TIMEOUT_MS
  while (status.running !== null) {
    if (Date.now() > deadline) {
      throw new Error('warm-up analysis did not finish in time')
    }
    await new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS))
    status = await readStatus(
      await fetch(`${baseURL}/api/analysis?video=${encodeURIComponent(WARMUP_VIDEO)}`),
    )
  }
  const code = status.failure?.code
  if (code && UNUSABLE_CODES.includes(code)) {
    throw new Error(`detector is unusable for E2E: ${code}`)
  }
  if (status.saved === null) {
    throw new Error(`warm-up did not succeed: ${JSON.stringify(status)}`)
  }
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  execFileSync('uv', ['run', 'python', 'scripts/make_e2e_videos.py', '../data/videos'], {
    cwd: path.join(rootDir, 'backend'),
    stdio: 'inherit',
  })
  const baseURL = config.projects[0].use.baseURL
  if (!baseURL) throw new Error('baseURL is not configured')
  // 解析の結果の置き場所を先に作る（コンテナに root の持ち物で作らせない）
  await mkdir(path.join(rootDir, 'data', 'analyses'), { recursive: true })
  await waitForHealth(baseURL)
  await warmUpDetector(baseURL)
  await rm(path.join(rootDir, 'data', 'analyses', `${WARMUP_VIDEO}.json`), { force: true })
}
