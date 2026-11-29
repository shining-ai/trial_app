// フレーム画像に人物の枠を SVG で重ねる。枠は元動画の座標で受け取り、プレビュー画像の座標に変換する
import { scaleBox, type Size } from './scaleBox'
import type { Detection, ImageOutput } from './pipeline.types'

type Props = {
  image: ImageOutput
  // 元動画の幅と高さ（枠の座標系）
  source: Size
  detections: Detection[]
}

export function DetectionOverlay({ image, source, detections }: Props) {
  const preview = { width: image.width, height: image.height }
  return (
    <div style={{ position: 'relative', lineHeight: 0 }}>
      <img
        data-testid="detection-image"
        src={`data:image/jpeg;base64,${image.jpegBase64}`}
        width={image.width}
        height={image.height}
        alt="検出結果"
        style={{ width: '100%', height: 'auto', display: 'block' }}
      />
      <svg
        viewBox={`0 0 ${image.width} ${image.height}`}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
      >
        {detections.map((detection, index) => {
          const rect = scaleBox(detection.box, source, preview)
          return (
            <rect
              key={index}
              data-testid="detection-box"
              x={rect.x}
              y={rect.y}
              width={rect.width}
              height={rect.height}
              fill="none"
              stroke="#e53935"
              strokeWidth={2}
              vectorEffect="non-scaling-stroke"
            />
          )
        })}
      </svg>
    </div>
  )
}
