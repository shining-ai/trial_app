// バックエンドとの通信（GET /api/node-types・GET /api/videos・POST /api/pipeline/run）
import { ApiError, getJson, postJson } from '../../lib/api'
import type {
  GraphValidationError,
  NodeTypeDefinition,
  RunRequest,
  RunResponse,
  VideoListResponse,
} from './pipeline.types'

export function fetchNodeTypes(): Promise<NodeTypeDefinition[]> {
  return getJson<NodeTypeDefinition[]>('/api/node-types')
}

export async function fetchVideoNames(): Promise<string[]> {
  const response = await getJson<VideoListResponse>('/api/videos')
  return response.videos.map((video) => video.name)
}

export function runPipeline(request: RunRequest): Promise<RunResponse> {
  return postJson<RunResponse>('/api/pipeline/run', request)
}

// 400 の本文（グラフの意味の不正）から code だけを取り出す。ログの要約に使う
export function graphErrorCodes(error: unknown): string[] {
  if (!(error instanceof ApiError)) {
    return []
  }
  const body = error.body as Partial<GraphValidationError> | null
  if (!body || !Array.isArray(body.errors)) {
    return []
  }
  return body.errors.map((item) => item.code)
}
