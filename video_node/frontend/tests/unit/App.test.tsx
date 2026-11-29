import { render, screen } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import App from '../../src/App'

describe('App', () => {
  it('アプリ名を見出しとして表示する', () => {
    render(<App />)
    expect(screen.getByRole('heading', { level: 1, name: 'Video Node' })).toBeInTheDocument()
  })
})
