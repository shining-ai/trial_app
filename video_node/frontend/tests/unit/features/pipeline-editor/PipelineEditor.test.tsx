import { act, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterAll, afterEach, beforeAll, beforeEach, describe, expect, it, vi } from 'vitest'
import { PipelineEditor } from '../../../../src/features/pipeline-editor/PipelineEditor'
import { ApiError } from '../../../../src/lib/api'
import type {
  Detection,
  GraphEdge,
  RunRequest,
  RunResponse,
} from '../../../../src/features/pipeline-editor/pipeline.types'
import * as api from '../../../../src/features/pipeline-editor/pipeline.api'
import * as analysisApi from '../../../../src/features/pipeline-editor/analysis.api'
import { personDetectorDefinition, videoInputDefinition } from '../../../helpers/definitions'

// 差し替えるのは通信の 3 関数だけ。graphErrorCodes などの純粋な部分は本物を使う
vi.mock('../../../../src/features/pipeline-editor/pipeline.api', async (importOriginal) => ({
  ...(await importOriginal<typeof import('../../../../src/features/pipeline-editor/pipeline.api')>()),
  fetchNodeTypes: vi.fn(),
  fetchVideoNames: vi.fn(),
  runPipeline: vi.fn(),
}))

// 解析の状態の取得も通信なので差し替える（既定は「何も無い」状態）
vi.mock('../../../../src/features/pipeline-editor/analysis.api', () => ({
  fetchAnalysisStatus: vi.fn(),
  startAnalysis: vi.fn(),
  cancelAnalysis: vi.fn(),
}))

const fetchAnalysisStatus = vi.mocked(analysisApi.fetchAnalysisStatus)
const fetchNodeTypes = vi.mocked(api.fetchNodeTypes)
const fetchVideoNames = vi.mocked(api.fetchVideoNames)
const runPipeline = vi.mocked(api.runPipeline)

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

const edge: GraphEdge = { source: 'v', sourcePort: 'image', target: 'd', targetPort: 'image' }
const videoSeed = { id: 'v', type: 'video_input', position: { x: 0, y: 0 }, params: { video: null } }
const detectorSeed = (threshold = 0.5) => ({
  id: 'd',
  type: 'person_detector',
  position: { x: 400, y: 0 },
  params: { threshold },
})

function okResponse(frameCount: number, detections: Detection[]): RunResponse {
  return {
    runId: 'r',
    nodes: {
      v: {
        status: 'ok',
        output: {
          image: { jpegBase64: 'AAAA', width: 640, height: 360 },
          source: { width: 1280, height: 720, frameCount, fps: 30 },
        },
      },
      d: { status: 'ok', output: { detections } },
    },
  }
}

function renderEditor(edges: GraphEdge[] = [edge]) {
  render(<PipelineEditor initialGraph={{ nodes: [videoSeed, detectorSeed()], edges }} />)
}

async function selectVideo(name: string) {
  const select = (await screen.findByTestId('video-select')) as HTMLSelectElement
  await waitFor(() => expect(Array.from(select.options).map((o) => o.value)).toContain(name))
  fireEvent.change(select, { target: { value: name } })
}

function statusOf(type: string) {
  return within(screen.getByTestId(`node-${type}`)).getByTestId('node-status').textContent
}

// 最後の runPipeline 呼び出しの引数
function lastRequest(): RunRequest {
  return runPipeline.mock.calls[runPipeline.mock.calls.length - 1][0]
}

// jsdom には座標から要素を引く document.elementFromPoint が無い。React Flow はハンドルのクリックによる接続で
// これを使うため、「直前にクリックされた要素」を返す代替を置く（ポインタ位置を持たないテスト用の近似）
let lastClicked: EventTarget | null = null
const recordClick = (event: Event) => {
  lastClicked = event.target
}

beforeAll(() => {
  document.addEventListener('click', recordClick, true)
  Object.defineProperty(document, 'elementFromPoint', { configurable: true, value: () => lastClicked })
})

afterAll(() => {
  document.removeEventListener('click', recordClick, true)
  Reflect.deleteProperty(document, 'elementFromPoint')
})

beforeEach(() => {
  fetchNodeTypes.mockResolvedValue([videoInputDefinition, personDetectorDefinition])
  fetchVideoNames.mockResolvedValue(['a.mp4', 'b.mp4'])
  fetchAnalysisStatus.mockImplementation((video) =>
    Promise.resolve({ video, saved: null, running: null, failure: null }),
  )
  vi.spyOn(console, 'error').mockImplementation(() => {})
})

afterEach(() => {
  vi.restoreAllMocks()
  vi.resetAllMocks()
})

describe('PipelineEditor 定義の取得とパレット', () => {
  it('定義の取得中はパレットを無効にして「読み込み中」と表示する', async () => {
    const pending = deferred<(typeof videoInputDefinition)[]>()
    fetchNodeTypes.mockReturnValue(pending.promise)
    render(<PipelineEditor />)
    expect(screen.getByText('読み込み中')).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'ノードの一覧' })).toBeDisabled()
    expect(screen.queryByTestId('palette-video_input')).not.toBeInTheDocument()

    pending.resolve([videoInputDefinition, personDetectorDefinition])
    expect(await screen.findByTestId('palette-video_input')).toBeEnabled()
    expect(screen.getByTestId('palette-person_detector')).toBeEnabled()
    expect(screen.queryByText('読み込み中')).not.toBeInTheDocument()
  })

  it('定義の取得に失敗したら「サーバーに接続できません」と表示する', async () => {
    fetchNodeTypes.mockRejectedValue(new TypeError('Failed to fetch'))
    render(<PipelineEditor />)
    expect(await screen.findByText('サーバーに接続できません')).toBeInTheDocument()
    expect(screen.queryByTestId('palette-video_input')).not.toBeInTheDocument()
  })

  it('動画一覧の取得に失敗したら「サーバーに接続できません」と表示する', async () => {
    fetchVideoNames.mockRejectedValue(new TypeError('Failed to fetch'))
    render(<PipelineEditor />)
    expect(await screen.findByText('サーバーに接続できません')).toBeInTheDocument()
  })

  it('パレットからノードを置ける。動画入力は 1 つ置くとそれ以上置けず、人物検出は何個でも置ける', async () => {
    render(<PipelineEditor />)
    fireEvent.click(await screen.findByTestId('palette-video_input'))
    expect(screen.getAllByTestId('node-video_input')).toHaveLength(1)
    expect(screen.getByTestId('palette-video_input')).toBeDisabled()

    fireEvent.click(screen.getByTestId('palette-person_detector'))
    fireEvent.click(screen.getByTestId('palette-person_detector'))
    expect(screen.getAllByTestId('node-person_detector')).toHaveLength(2)
    expect(screen.getByTestId('palette-person_detector')).toBeEnabled()
  })

  it('新しい人物検出ノードのしきい値は定義の既定値 0.50 になる', async () => {
    render(<PipelineEditor />)
    fireEvent.click(await screen.findByTestId('palette-person_detector'))
    expect(screen.getByTestId('threshold-slider')).toHaveValue('0.5')
    expect(screen.getByTestId('threshold-value')).toHaveTextContent('0.50')
  })
})

describe('PipelineEditor 実行のきっかけ', () => {
  it('動画が未選択なら、接続されていても run を呼ばず「動画を選んでください」と表示する', async () => {
    renderEditor()
    await screen.findByTestId('node-video_input')
    await waitFor(() => expect(screen.getByTestId('video-select')).toBeEnabled())
    expect(runPipeline).not.toHaveBeenCalled()
    expect(statusOf('video_input')).toBe('動画を選んでください')
  })

  it('動画一覧が空なら「動画がありません」と表示し、run を呼ばない', async () => {
    fetchVideoNames.mockResolvedValue([])
    renderEditor()
    await waitFor(() => expect(statusOf('video_input')).toBe('動画がありません'))
    expect(runPipeline).not.toHaveBeenCalled()
  })

  it('動画を選ぶとフレーム 0 とグラフの内容で run を呼ぶ', async () => {
    runPipeline.mockReturnValue(new Promise(() => {}))
    renderEditor()
    await selectVideo('a.mp4')
    expect(runPipeline).toHaveBeenCalledTimes(1)
    expect(lastRequest()).toEqual({
      frameIndex: 0,
      graph: {
        nodes: [
          { id: 'v', type: 'video_input', params: { video: 'a.mp4' } },
          { id: 'd', type: 'person_detector', params: { threshold: 0.5 } },
        ],
        edges: [edge],
      },
    })
  })

  it('総数を知らない動画の初回は動画ノードが「読み込み中」、検出ノードが「処理中」になる', async () => {
    runPipeline.mockReturnValue(new Promise(() => {}))
    renderEditor()
    await selectVideo('a.mp4')
    expect(statusOf('video_input')).toBe('読み込み中')
    expect(statusOf('person_detector')).toBe('処理中')
  })

  it('結果が返ったら、動画ノードに画像、検出ノードに検出数・信頼度・枠を表示する', async () => {
    runPipeline.mockResolvedValue(okResponse(30, [{ box: [640, 360, 1280, 720], confidence: 0.91 }]))
    renderEditor()
    await selectVideo('a.mp4')
    expect(await screen.findByTestId('frame-image')).toHaveAttribute('src', 'data:image/jpeg;base64,AAAA')
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 1')
    expect(screen.getByTestId('detection-confidence')).toHaveTextContent('0.91')
    expect(screen.queryAllByTestId('node-status')).toHaveLength(0)
  })

  it('枠の数は検出数と一致し、枠の位置は元動画の座標をプレビューの座標に変換した値になる', async () => {
    runPipeline.mockResolvedValue(
      okResponse(30, [
        { box: [640, 360, 1280, 720], confidence: 0.91 },
        { box: [0, 0, 128, 72], confidence: 0.67 },
        { box: [256, 144, 384, 216], confidence: 0.55 },
      ]),
    )
    renderEditor()
    await selectVideo('a.mp4')
    await screen.findByTestId('detection-count')
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 3')
    const boxes = screen.getAllByTestId('detection-box')
    expect(boxes).toHaveLength(3)
    expect(screen.getAllByTestId('detection-confidence')).toHaveLength(3)
    // 1280x720 の元動画を 640x360 のプレビューにした 1/2 の位置と大きさ
    const rects = boxes.map((b) => ['x', 'y', 'width', 'height'].map((k) => b.getAttribute(k)))
    expect(rects).toEqual([
      ['320', '180', '320', '180'],
      ['0', '0', '64', '36'],
      ['128', '72', '64', '36'],
    ])
  })

  it('動画の読み込みエラーは動画ノードに表示し、検出ノードは「上流でエラー」になる', async () => {
    runPipeline.mockResolvedValue({
      runId: 'r',
      nodes: {
        v: { status: 'error', error: { code: 'video_unreadable' } },
        d: { status: 'upstream_error' },
      },
    })
    renderEditor()
    await selectVideo('a.mp4')
    await waitFor(() => expect(statusOf('video_input')).toBe('動画を読み込めません'))
    expect(statusOf('person_detector')).toBe('上流でエラー')
    expect(screen.queryByTestId('frame-image')).not.toBeInTheDocument()
  })

  it('未接続の検出ノードは「入力が未接続」と表示する', async () => {
    runPipeline.mockResolvedValue({
      runId: 'r',
      nodes: {
        v: okResponse(30, []).nodes.v,
        d: { status: 'unconnected' },
      },
    })
    renderEditor([])
    await selectVideo('a.mp4')
    await waitFor(() => expect(statusOf('person_detector')).toBe('入力が未接続'))
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })

  it('run の通信が失敗したら「サーバーに接続できません」と表示し、処理中のまま残さない', async () => {
    runPipeline.mockRejectedValue(new TypeError('Failed to fetch'))
    renderEditor()
    await selectVideo('a.mp4')
    expect(await screen.findByText('サーバーに接続できません')).toBeInTheDocument()
    expect(screen.queryByText('処理中')).not.toBeInTheDocument()
    expect(screen.queryByText('読み込み中')).not.toBeInTheDocument()
  })

  it.each([400, 422])('run が HTTP %i のときは「リクエストが不正です」と表示する', async (status) => {
    runPipeline.mockRejectedValue(new ApiError(status, { errors: [{ code: 'type_mismatch' }] }))
    renderEditor()
    await selectVideo('a.mp4')
    expect(await screen.findByText('リクエストが不正です')).toBeInTheDocument()
  })
})

describe('PipelineEditor フレームの指定', () => {
  it('30 フレームの動画でフレーム 25 から 10 フレームの動画へ切り替えると、フレーム 0 で呼ばれ範囲は 0〜9 になる', async () => {
    runPipeline.mockResolvedValueOnce(okResponse(30, []))
    renderEditor()
    await selectVideo('a.mp4')
    const slider = await screen.findByTestId('frame-slider')
    await waitFor(() => expect(slider).toHaveAttribute('max', '29'))

    runPipeline.mockResolvedValueOnce(okResponse(30, []))
    fireEvent.change(screen.getByTestId('frame-input'), { target: { value: '25' } })
    await waitFor(() => expect(lastRequest().frameIndex).toBe(25))
    expect(screen.getByTestId('frame-input')).toHaveValue('25')

    runPipeline.mockResolvedValueOnce(okResponse(10, []))
    await selectVideo('b.mp4')
    expect(lastRequest().frameIndex).toBe(0)
    expect(JSON.stringify(lastRequest().graph)).toContain('b.mp4')
    await waitFor(() => expect(screen.getByTestId('frame-slider')).toHaveAttribute('max', '9'))
    expect(screen.getByTestId('frame-input')).toHaveValue('0')
  })

  it('範囲外の入力では run を呼ばず、直前の結果を残す', async () => {
    runPipeline.mockResolvedValue(okResponse(30, [{ box: [0, 0, 128, 72], confidence: 0.67 }]))
    renderEditor()
    await selectVideo('a.mp4')
    await screen.findByTestId('detection-count')
    const calls = runPipeline.mock.calls.length

    fireEvent.change(screen.getByTestId('frame-input'), { target: { value: '30' } })
    expect(screen.getByTestId('frame-input-error')).toBeInTheDocument()
    expect(runPipeline).toHaveBeenCalledTimes(calls)
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 1')
  })

  it('スライダーを素早く動かしても、最後の指定の結果だけを表示する', async () => {
    runPipeline.mockResolvedValueOnce(okResponse(30, []))
    renderEditor()
    await selectVideo('a.mp4')
    await waitFor(() => expect(screen.getByTestId('frame-slider')).toHaveAttribute('max', '29'))
    await screen.findByTestId('detection-count')

    const run5 = deferred<RunResponse>()
    const run7 = deferred<RunResponse>()
    runPipeline.mockReturnValueOnce(run5.promise).mockReturnValueOnce(run7.promise)
    const slider = screen.getByTestId('frame-slider')
    fireEvent.change(slider, { target: { value: '5' } })
    fireEvent.change(slider, { target: { value: '6' } })
    fireEvent.change(slider, { target: { value: '7' } })
    // 実行中は 1 本だけ。5 の実行中に来た 6 は捨てられ、最後の 7 だけが保留される
    expect(runPipeline.mock.calls.map((c) => c[0].frameIndex)).toEqual([0, 5])

    await act(async () => {
      run5.resolve(okResponse(30, [{ box: [0, 0, 128, 72], confidence: 0.55 }]))
    })
    // フレーム 5 の結果は表示されず、保留していた 7 が送られる
    expect(runPipeline.mock.calls.map((c) => c[0].frameIndex)).toEqual([0, 5, 7])
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
    expect(statusOf('person_detector')).toBe('処理中')

    await act(async () => {
      run7.resolve(okResponse(30, [{ box: [0, 0, 640, 360], confidence: 0.91 }]))
    })
    expect(screen.getByTestId('detection-count')).toHaveTextContent('検出数 1')
    expect(screen.getByTestId('detection-confidence')).toHaveTextContent('0.91')
  })

  it('最後の指定が失敗したら、古い指定の成功結果ではなくエラーを表示する', async () => {
    runPipeline.mockResolvedValueOnce(okResponse(30, []))
    renderEditor()
    await selectVideo('a.mp4')
    await waitFor(() => expect(screen.getByTestId('frame-slider')).toHaveAttribute('max', '29'))
    await screen.findByTestId('detection-count')

    const run5 = deferred<RunResponse>()
    const run7 = deferred<RunResponse>()
    runPipeline.mockReturnValueOnce(run5.promise).mockReturnValueOnce(run7.promise)
    const slider = screen.getByTestId('frame-slider')
    fireEvent.change(slider, { target: { value: '5' } })
    fireEvent.change(slider, { target: { value: '7' } })
    await act(async () => {
      run5.resolve(okResponse(30, [{ box: [0, 0, 128, 72], confidence: 0.55 }]))
    })
    await act(async () => {
      run7.reject(new TypeError('Failed to fetch'))
    })
    expect(screen.getByText('サーバーに接続できません')).toBeInTheDocument()
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })
})

describe('PipelineEditor グラフの変化で再実行する', () => {
  async function renderWithResults() {
    runPipeline.mockResolvedValueOnce(okResponse(30, [{ box: [0, 0, 128, 72], confidence: 0.67 }]))
    renderEditor()
    await selectVideo('a.mp4')
    await screen.findByTestId('detection-count')
    runPipeline.mockReturnValue(new Promise(() => {}))
  }

  it('しきい値を変えると新しい値で run を呼び、直後に全ノードが「処理中」になる', async () => {
    await renderWithResults()
    const calls = runPipeline.mock.calls.length
    fireEvent.change(screen.getByTestId('threshold-slider'), { target: { value: '0.7' } })
    expect(runPipeline).toHaveBeenCalledTimes(calls + 1)
    expect(lastRequest().graph.nodes.find((n) => n.id === 'd')?.params).toEqual({ threshold: 0.7 })
    expect(lastRequest().frameIndex).toBe(0)
    expect(statusOf('video_input')).toBe('処理中')
    expect(statusOf('person_detector')).toBe('処理中')
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })

  it('接続を追加すると run を呼び、直後に全ノードが「処理中」になる', async () => {
    runPipeline.mockResolvedValueOnce({
      runId: 'r',
      nodes: { v: okResponse(30, []).nodes.v, d: { status: 'unconnected' } },
    })
    renderEditor([])
    await selectVideo('a.mp4')
    await waitFor(() => expect(statusOf('person_detector')).toBe('入力が未接続'))
    runPipeline.mockReturnValue(new Promise(() => {}))
    const calls = runPipeline.mock.calls.length

    fireEvent.click(screen.getByTestId('port-out-image'))
    fireEvent.click(screen.getByTestId('port-in-image'))

    expect(runPipeline).toHaveBeenCalledTimes(calls + 1)
    expect(lastRequest().graph.edges).toEqual([edge])
    expect(statusOf('video_input')).toBe('処理中')
    expect(statusOf('person_detector')).toBe('処理中')
  })

  it('動画未選択で接続しても run は呼ばれない', async () => {
    renderEditor([])
    await waitFor(() => expect(screen.getByTestId('video-select')).toBeEnabled())
    fireEvent.click(screen.getByTestId('port-out-image'))
    fireEvent.click(screen.getByTestId('port-in-image'))
    expect(screen.getAllByTestId('edge')).toHaveLength(1)
    expect(runPipeline).not.toHaveBeenCalled()
  })

  it('データの種類が合わない接続は作られない', async () => {
    render(
      <PipelineEditor
        initialGraph={{ nodes: [detectorSeed(), { ...detectorSeed(), id: 'd2' }], edges: [] }}
      />,
    )
    await screen.findAllByTestId('node-person_detector')
    const outs = screen.getAllByTestId('port-out-detections')
    const ins = screen.getAllByTestId('port-in-image')
    fireEvent.click(outs[0])
    fireEvent.click(ins[1])
    expect(screen.queryAllByTestId('edge')).toHaveLength(0)
  })

  it('接続を削除すると run を呼び、直後に全ノードが「処理中」になる', async () => {
    await renderWithResults()
    const calls = runPipeline.mock.calls.length
    fireEvent.click(screen.getByTestId('edge'))
    fireEvent.keyDown(document.body, { key: 'Delete' })
    await waitFor(() => expect(runPipeline).toHaveBeenCalledTimes(calls + 1))
    expect(lastRequest().graph.edges).toEqual([])
    expect(lastRequest().graph.nodes).toHaveLength(2)
    expect(statusOf('video_input')).toBe('処理中')
    expect(statusOf('person_detector')).toBe('処理中')
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
  })

  it('結果の表示中に動画入力ノードを削除すると、run は呼ばず、検出ノードは結果が消えて「入力が未接続」になる', async () => {
    await renderWithResults()
    const calls = runPipeline.mock.calls.length
    fireEvent.click(screen.getByTestId('node-video_input'))
    fireEvent.keyDown(document.body, { key: 'Delete' })
    await waitFor(() => expect(screen.queryByTestId('node-video_input')).not.toBeInTheDocument())
    expect(statusOf('person_detector')).toBe('入力が未接続')
    expect(screen.queryByTestId('detection-count')).not.toBeInTheDocument()
    expect(runPipeline).toHaveBeenCalledTimes(calls)
  })

  it('動画が未選択でも、入力が未接続の検出ノードは「入力が未接続」と表示する（run は呼ばない）', async () => {
    renderEditor([])
    await waitFor(() => expect(screen.getByTestId('video-select')).toBeEnabled())
    expect(statusOf('person_detector')).toBe('入力が未接続')
    expect(runPipeline).not.toHaveBeenCalled()
  })

  it('ノードを削除すると、そのノードと接続を除いて run を呼び、直後に全ノードが「処理中」になる', async () => {
    await renderWithResults()
    const calls = runPipeline.mock.calls.length
    fireEvent.click(screen.getByTestId('node-person_detector'))
    fireEvent.keyDown(document.body, { key: 'Delete' })
    await waitFor(() => expect(runPipeline).toHaveBeenCalledTimes(calls + 1))
    expect(screen.queryByTestId('node-person_detector')).not.toBeInTheDocument()
    expect(lastRequest().graph.nodes.map((n) => n.id)).toEqual(['v'])
    expect(lastRequest().graph.edges).toEqual([])
    expect(statusOf('video_input')).toBe('処理中')
  })
})

// プラン 02 の 5 章 F4（FR-005・FR-009）
describe('PipelineEditor 解析の状態', () => {
  it('動画を選んだときに解析が走っていれば、進捗を出し、動画の選択を無効にする', async () => {
    runPipeline.mockReturnValue(new Promise(() => {}))
    fetchAnalysisStatus.mockResolvedValue({
      video: 'a.mp4',
      saved: null,
      running: { video: 'a.mp4', start: 0, end: 29, processed: 12, total: 30 },
      failure: null,
    })
    renderEditor()

    await selectVideo('a.mp4')

    expect(fetchAnalysisStatus).toHaveBeenCalledWith('a.mp4')
    expect((await screen.findByTestId('analysis-progress')).textContent).toBe('12 / 30 フレーム（40%）')
    expect(screen.getByTestId('video-select')).toBeDisabled()
  })
})

