// E2E の事前準備: (1) E2E 用の動画を作る (2) バックエンドの起動を待つ (3) 検出モデルを暖機する。
// webServer は globalSetup より先に起動し終わっている。暖機の失敗は例外で止める（スキップしない）。
import { execFileSync } from 'node:child_process'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import type { FullConfig } from '@playwright/test'

const rootDir = path.dirname(path.dirname(fileURLToPath(import.meta.url)))
const HEALTH_TIMEOUT_MS = 120_000
const WARMUP_TIMEOUT_MS = 300_000
const UNUSABLE_CODES = ['gpu_unavailable', 'model_unavailable']

type RunResponse = {
  nodes: Record<string, { status: string; error?: { code: string } }>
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

async function warmUpDetector(baseURL: string): Promise<void> {
  const response = await fetch(`${baseURL}/api/pipeline/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      frameIndex: 0,
      graph: {
        nodes: [
          { id: 'warmup-video', type: 'video_input', params: { video: 'e2e-people.mp4' } },
          { id: 'warmup-detector', type: 'person_detector', params: { threshold: 0.5 } },
        ],
        edges: [
          { source: 'warmup-video', sourcePort: 'image', target: 'warmup-detector', targetPort: 'image' },
        ],
      },
    }),
    signal: AbortSignal.timeout(WARMUP_TIMEOUT_MS),
  })
  if (!response.ok) {
    throw new Error(`warm-up request failed: status ${response.status}`)
  }
  const body = (await response.json()) as RunResponse
  for (const state of Object.values(body.nodes)) {
    const code = state.error?.code
    if (code && UNUSABLE_CODES.includes(code)) {
      throw new Error(`detector is unusable for E2E: ${code}`)
    }
  }
  const detector = body.nodes['warmup-detector']
  if (detector?.status !== 'ok') {
    throw new Error(`warm-up did not succeed: ${JSON.stringify(body.nodes)}`)
  }
}

export default async function globalSetup(config: FullConfig): Promise<void> {
  execFileSync('uv', ['run', 'python', 'scripts/make_e2e_videos.py', '../data/videos'], {
    cwd: path.join(rootDir, 'backend'),
    stdio: 'inherit',
  })
  const baseURL = config.projects[0].use.baseURL
  if (!baseURL) throw new Error('baseURL is not configured')
  await waitForHealth(baseURL)
  await warmUpDetector(baseURL)
}
