// Testing Library のマッチャー（toBeInTheDocument など）を Vitest に登録する
import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

// globals を有効にしていないため、Testing Library の自動後始末が効かない。テストごとに描画を片付ける
afterEach(() => {
  cleanup()
})

// jsdom には React Flow が要求するブラウザ API が無いため、最小の代替を置く。
// ResizeObserver は監視を始めた要素をすぐ 1 回通知する（React Flow はこの通知でノードの寸法を測り、
// 寸法が測れたノードの接続だけを描画する）。
class ResizeObserverStub {
  callback: ResizeObserverCallback
  constructor(callback: ResizeObserverCallback) {
    this.callback = callback
  }
  observe(target: Element): void {
    this.callback([{ target } as ResizeObserverEntry], this as unknown as ResizeObserver)
  }
  unobserve(): void {}
  disconnect(): void {}
}
globalThis.ResizeObserver = ResizeObserverStub

// jsdom はレイアウトを計算せず寸法が常に 0 になるため、ノードが「測れた」と見なされる最小の寸法を与える
Object.defineProperty(HTMLElement.prototype, 'offsetWidth', { configurable: true, value: 100 })
Object.defineProperty(HTMLElement.prototype, 'offsetHeight', { configurable: true, value: 50 })

// ビューポートの変換行列（React Flow がズーム値の読み取りに使う）
class DOMMatrixReadOnlyStub {
  m22: number
  constructor(transform?: string) {
    const scale = transform?.match(/scale\(([\d.]+)\)/)
    this.m22 = scale ? Number(scale[1]) : 1
  }
}
globalThis.DOMMatrixReadOnly = DOMMatrixReadOnlyStub as unknown as typeof DOMMatrixReadOnly
