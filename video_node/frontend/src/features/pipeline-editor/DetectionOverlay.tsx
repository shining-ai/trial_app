// フレーム画像に人物の枠を SVG で重ねる。枠は元動画の座標で受け取り、プレビュー画像の座標に変換する。
// 枠ごとの文字（追跡 ID など）があれば枠の左上に描く。testid は呼び出すノードが決める
import { scaleBox, type Size } from './scaleBox'
import type { ImageOutput } from './pipeline.types'

type Props = {
  image: ImageOutput
  // 元動画の幅と高さ（枠の座標系）
  source: Size
  boxes: { box: [number, number, number, number] }[]
  // boxes と同じ並びの、枠ごとの文字。無ければ描かない
  labels?: string[]
  imageTestId: string
  boxTestId: string
  labelTestId?: string
  alt: string
}

const LABEL_FONT_SIZE = 14

export function DetectionOverlay({ image, source, boxes, labels, imageTestId, boxTestId, labelTestId, alt }: Props) {
  const preview = { width: image.width, height: image.height }
  return (
    <div style={{ position: 'relative', lineHeight: 0 }}>
      <img
        data-testid={imageTestId}
        src={`data:image/jpeg;base64,${image.jpegBase64}`}
        width={image.width}
        height={image.height}
        alt={alt}
        style={{ width: '100%', height: 'auto', display: 'block' }}
      />
      <svg
        viewBox={`0 0 ${image.width} ${image.height}`}
        style={{ position: 'absolute', inset: 0, width: '100%', height: '100%' }}
      >
        {boxes.map((item, index) => {
          const rect = scaleBox(item.box, source, preview)
          const label = labels?.[index]
          return (
            <g key={index}>
              <rect
                data-testid={boxTestId}
                x={rect.x}
                y={rect.y}
                width={rect.width}
                height={rect.height}
                fill="none"
                stroke="#e53935"
                strokeWidth={2}
                vectorEffect="non-scaling-stroke"
              />
              {label !== undefined && (
                <text
                  data-testid={labelTestId}
                  x={rect.x + 2}
                  y={rect.y + LABEL_FONT_SIZE}
                  fontSize={LABEL_FONT_SIZE}
                  fill="#ffeb3b"
                  stroke="#000"
                  strokeWidth={0.5}
                >
                  {label}
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </div>
  )
}
