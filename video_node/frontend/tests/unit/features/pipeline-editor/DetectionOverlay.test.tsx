import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { DetectionOverlay } from '../../../../src/features/pipeline-editor/DetectionOverlay'

const image = { jpegBase64: 'AAAA', width: 640, height: 360 }
const source = { width: 1280, height: 720 }
// 人物検出ノードが渡す testid と代替テキスト
const testIds = { imageTestId: 'detection-image', boxTestId: 'detection-box', alt: '検出結果' }

describe('DetectionOverlay', () => {
  it('検出 2 件を元動画の座標からプレビューの座標に変換した枠 2 個で重ねる', () => {
    render(
      <DetectionOverlay
        image={image}
        source={source}
        {...testIds}
        boxes={[{ box: [640, 360, 1280, 720] }, { box: [0, 0, 128, 72] }]}
      />,
    )
    const boxes = screen.getAllByTestId('detection-box')
    expect(boxes).toHaveLength(2)
    expect(boxes[0]).toHaveAttribute('x', '320')
    expect(boxes[0]).toHaveAttribute('y', '180')
    expect(boxes[0]).toHaveAttribute('width', '320')
    expect(boxes[0]).toHaveAttribute('height', '180')
    expect(boxes[1]).toHaveAttribute('x', '0')
    expect(boxes[1]).toHaveAttribute('y', '0')
    expect(boxes[1]).toHaveAttribute('width', '64')
    expect(boxes[1]).toHaveAttribute('height', '36')
  })

  it('SVG の座標系はプレビュー画像の幅と高さに合わせる', () => {
    const { container } = render(<DetectionOverlay image={image} source={source} boxes={[]} {...testIds} />)
    expect(container.querySelector('svg')).toHaveAttribute('viewBox', '0 0 640 360')
  })

  it('画像は JPEG の data URL で表示する', () => {
    render(<DetectionOverlay image={image} source={source} boxes={[]} {...testIds} />)
    expect(screen.getByTestId('detection-image')).toHaveAttribute('src', 'data:image/jpeg;base64,AAAA')
  })

  it('検出が空なら枠は 0 個で、画像は表示する', () => {
    render(<DetectionOverlay image={image} source={source} boxes={[]} {...testIds} />)
    expect(screen.queryAllByTestId('detection-box')).toHaveLength(0)
    expect(screen.getByTestId('detection-image')).toBeInTheDocument()
  })
})
