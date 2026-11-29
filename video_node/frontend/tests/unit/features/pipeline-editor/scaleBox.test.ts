import { describe, expect, it } from 'vitest'
import { scaleBox } from '../../../../src/features/pipeline-editor/scaleBox'

describe('scaleBox（元動画の枠をプレビュー上の位置へ変換する）', () => {
  it('3840x2160 を 640x360 に縮めると、右下の象限の枠は x・y が半分の位置になる', () => {
    expect(
      scaleBox([1920, 1080, 3840, 2160], { width: 3840, height: 2160 }, { width: 640, height: 360 }),
    ).toEqual({ x: 320, y: 180, width: 320, height: 180 })
  })

  it('元動画の全面の枠はプレビューの全面になる', () => {
    expect(
      scaleBox([0, 0, 3840, 2160], { width: 3840, height: 2160 }, { width: 640, height: 360 }),
    ).toEqual({ x: 0, y: 0, width: 640, height: 360 })
  })

  it('縦長の 1080x1920 を 360x640 に縮めても縦横比どおりに変換する', () => {
    expect(
      scaleBox([540, 960, 1080, 1920], { width: 1080, height: 1920 }, { width: 360, height: 640 }),
    ).toEqual({ x: 180, y: 320, width: 180, height: 320 })
  })
})
