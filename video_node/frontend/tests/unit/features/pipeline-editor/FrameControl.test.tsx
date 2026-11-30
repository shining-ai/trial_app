import { fireEvent, render, screen } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { FrameControl } from '../../../../src/features/pipeline-editor/FrameControl'

function setup(value: number, frameCount = 300) {
  const onChange = vi.fn()
  render(<FrameControl frameCount={frameCount} value={value} onChange={onChange} playing={false} onPlayToggle={vi.fn()} onStop={vi.fn()} />)
  return onChange
}

describe('FrameControl', () => {
  it('先頭フレーム（0）では「前へ」を押せない', () => {
    setup(0)
    expect(screen.getByTestId('frame-prev')).toBeDisabled()
  })

  it('フレーム 1 では「前へ」を押せる', () => {
    setup(1)
    expect(screen.getByTestId('frame-prev')).toBeEnabled()
  })

  it('最後のフレーム（299）では「次へ」を押せない', () => {
    setup(299)
    expect(screen.getByTestId('frame-next')).toBeDisabled()
  })

  it('298 では「次へ」を押せる', () => {
    setup(298)
    expect(screen.getByTestId('frame-next')).toBeEnabled()
  })

  it('100 で「前へ」は 99、「次へ」は 101 を通知する', () => {
    const onChange = setup(100)
    fireEvent.click(screen.getByTestId('frame-prev'))
    expect(onChange).toHaveBeenLastCalledWith(99)
    fireEvent.click(screen.getByTestId('frame-next'))
    expect(onChange).toHaveBeenLastCalledWith(101)
  })

  it('スライダーは 0 から総数 - 1 までで、操作した値を通知する', () => {
    const onChange = setup(0)
    const slider = screen.getByTestId('frame-slider')
    expect(slider).toHaveAttribute('min', '0')
    expect(slider).toHaveAttribute('max', '299')
    fireEvent.change(slider, { target: { value: '100' } })
    expect(onChange).toHaveBeenCalledWith(100)
  })

  it('番号入力欄は現在のフレーム番号を表示する', () => {
    setup(42)
    expect(screen.getByTestId('frame-input')).toHaveValue('42')
  })

  it.each([
    ['300', '0〜299 の範囲で入力してください'],
    ['-1', '0 以上の整数を入力してください'],
    ['abc', '0 以上の整数を入力してください'],
  ])('不正な入力「%s」は欄にエラーを出し、通知しない', (text, message) => {
    const onChange = setup(100)
    fireEvent.change(screen.getByTestId('frame-input'), { target: { value: text } })
    expect(screen.getByTestId('frame-input-error')).toHaveTextContent(message)
    expect(onChange).not.toHaveBeenCalled()
  })

  it('不正な入力のあとに正しい番号 5 を入れるとエラーが消えて 5 を通知する', () => {
    const onChange = setup(100)
    const input = screen.getByTestId('frame-input')
    fireEvent.change(input, { target: { value: 'abc' } })
    expect(screen.getByTestId('frame-input-error')).toBeInTheDocument()
    fireEvent.change(input, { target: { value: '5' } })
    expect(screen.queryByTestId('frame-input-error')).not.toBeInTheDocument()
    expect(onChange).toHaveBeenCalledTimes(1)
    expect(onChange).toHaveBeenCalledWith(5)
  })

  it('総数 1 のときは前へ・次へとも押せない', () => {
    setup(0, 1)
    expect(screen.getByTestId('frame-prev')).toBeDisabled()
    expect(screen.getByTestId('frame-next')).toBeDisabled()
  })

  it('外から値が変わったら入力欄の表示とエラーも更新する', () => {
    const onChange = vi.fn()
    const { rerender } = render(<FrameControl frameCount={300} value={100} onChange={onChange} playing={false} onPlayToggle={vi.fn()} onStop={vi.fn()} />)
    fireEvent.change(screen.getByTestId('frame-input'), { target: { value: 'abc' } })
    rerender(<FrameControl frameCount={300} value={7} onChange={onChange} playing={false} onPlayToggle={vi.fn()} onStop={vi.fn()} />)
    expect(screen.getByTestId('frame-input')).toHaveValue('7')
    expect(screen.queryByTestId('frame-input-error')).not.toBeInTheDocument()
  })
})
