import { afterEach, describe, expect, it, vi } from 'vitest'
import {
  fetchNodeTypes,
  fetchVideoNames,
  graphErrorCodes,
  runPipeline,
} from '../../../../src/features/pipeline-editor/pipeline.api'
import { ApiError } from '../../../../src/lib/api'

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('pipeline.api', () => {
  it('fetchNodeTypes は GET /api/node-types の配列を返す', async () => {
    const fetchMock = vi.fn(async () => Response.json([{ type: 'video_input' }]))
    vi.stubGlobal('fetch', fetchMock)
    await expect(fetchNodeTypes()).resolves.toEqual([{ type: 'video_input' }])
    expect(fetchMock).toHaveBeenCalledWith('/api/node-types')
  })

  it('fetchVideoNames は GET /api/videos の名前の配列を返す', async () => {
    const fetchMock = vi.fn(async () => Response.json({ videos: [{ name: 'a.mp4' }, { name: 'B.mov' }] }))
    vi.stubGlobal('fetch', fetchMock)
    await expect(fetchVideoNames()).resolves.toEqual(['a.mp4', 'B.mov'])
    expect(fetchMock).toHaveBeenCalledWith('/api/videos')
  })

  it('runPipeline は POST /api/pipeline/run に要求を送り応答を返す', async () => {
    const fetchMock = vi.fn(async () => Response.json({ runId: 'r1', nodes: {} }))
    vi.stubGlobal('fetch', fetchMock)
    const request = { frameIndex: 5, graph: { nodes: [], edges: [] } }
    await expect(runPipeline(request)).resolves.toEqual({ runId: 'r1', nodes: {} })
    expect(fetchMock).toHaveBeenCalledWith('/api/pipeline/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(request),
    })
  })
})

describe('graphErrorCodes', () => {
  it('400 の本文から code の一覧を取り出す', () => {
    const error = new ApiError(400, { errors: [{ code: 'type_mismatch' }, { code: 'unknown_port', nodeId: 'n1' }] })
    expect(graphErrorCodes(error)).toEqual(['type_mismatch', 'unknown_port'])
  })

  it('形が違う本文や ApiError 以外は空にする', () => {
    expect(graphErrorCodes(new ApiError(400, { detail: 'x' }))).toEqual([])
    expect(graphErrorCodes(new ApiError(400, null))).toEqual([])
    expect(graphErrorCodes(new TypeError('x'))).toEqual([])
  })
})
