// 解析の API（GET /api/analysis・POST /api/analysis/start・POST /api/analysis/cancel）の形を写す型。
// saved・failure は指定した動画の分、running は動画に関係なく全体で走っている解析（0 か 1 つ）

export type AnalyzedRange = { start: number; end: number }

export type RunningAnalysis = {
  video: string
  start: number
  end: number
  processed: number
  total: number
}

// 保存の失敗（code save_failed）では、frameIndex は範囲の最後のフレーム番号
export type AnalysisFailure = { frameIndex: number; code: string }

export type AnalysisStatus = {
  video: string
  saved: AnalyzedRange | null
  running: RunningAnalysis | null
  failure: AnalysisFailure | null
}

export type StartAnalysisRequest = { video: string; start: number; end: number }
