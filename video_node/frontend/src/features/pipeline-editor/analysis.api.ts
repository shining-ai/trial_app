// バックエンドとの通信（GET /api/analysis・POST /api/analysis/start・POST /api/analysis/cancel）
import { getJson, postJson } from '../../lib/api'
import type { AnalysisStatus, StartAnalysisRequest } from './analysis.types'

export function fetchAnalysisStatus(video: string): Promise<AnalysisStatus> {
  return getJson<AnalysisStatus>(`/api/analysis?video=${encodeURIComponent(video)}`)
}

export function startAnalysis(request: StartAnalysisRequest): Promise<AnalysisStatus> {
  return postJson<AnalysisStatus>('/api/analysis/start', request)
}

export function cancelAnalysis(video: string): Promise<AnalysisStatus> {
  return postJson<AnalysisStatus>('/api/analysis/cancel', { video })
}
