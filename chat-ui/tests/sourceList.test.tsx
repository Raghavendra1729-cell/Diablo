// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { SourceList } from '@/components/chat/SourceList'
import type { Source } from '@/api/types'

afterEach(cleanup)

const src = (repo: string, path: string, start = 12, end = 40): Source => ({
  repo: `o/${repo}`,
  path,
  sha: 'abcdef1234567',
  start_line: start,
  end_line: end,
  url: `https://github.com/o/${repo}/blob/abcdef1/${path}`,
  score: 0.5,
})

describe('SourceList', () => {
  it('sorts rows and puts path, lines and sha in the link text', () => {
    render(<SourceList sources={[src('zeta', 'a.py'), src('alpha', 'src/book.cpp')]} />)
    const [first, second] = screen.getAllByRole('link')
    expect(first?.textContent).toContain('alpha')
    expect(first?.textContent).toContain('src/book.cpp')
    expect(first?.textContent).toContain('lines 12-40')
    expect(first?.textContent).toContain('abcdef1')
    expect(first?.querySelector('.sr-only')?.textContent).toBe(', opens in a new tab')
    expect(first?.hasAttribute('aria-label')).toBe(false)
    expect(second?.textContent).toContain('zeta')
    expect(first?.getAttribute('target')).toBe('_blank')
  })

  it('shows three rows and expands in place', () => {
    render(<SourceList sources={['a', 'b', 'c', 'd', 'e'].map((r) => src(r, 'f.py'))} />)
    expect(screen.getAllByRole('link')).toHaveLength(3)
    fireEvent.click(screen.getByRole('button', { name: 'Show 2 more' }))
    expect(screen.getAllByRole('link')).toHaveLength(5)
    expect(screen.queryByRole('button', { name: /Show/ })).toBeNull()
  })

  it('renders a source without a safe url as a non-link', () => {
    render(<SourceList sources={[{ ...src('a', 'f.py'), url: 'javascript:alert(1)' }]} />)
    expect(screen.queryByRole('link')).toBeNull()
    expect(screen.getByText('f.py')).toBeTruthy()
  })

  it('shows the repo name and no line range for a repo card', () => {
    const card: Source = { ...src('proj', ''), kind: 'repo_card', start_line: 0, end_line: 0, url: 'https://github.com/o/proj' }
    render(<SourceList sources={[card]} />)
    const link = screen.getByRole('link')
    expect(link.textContent).not.toContain('lines')
    expect(link.textContent?.match(/proj/g)).toHaveLength(2)
  })

  it('shows no source area for an empty array', () => {
    const { container } = render(<SourceList sources={[]} />)
    expect(container.innerHTML).toBe('')
  })

  it('says nothing for a greeting and speaks only after a search', () => {
    const { rerender } = render(<SourceList sources={[]} />)
    expect(screen.queryByText(/No source files/)).toBeNull()
    rerender(<SourceList sources={[]} searched />)
    expect(screen.getByText('No source files were used for this answer.')).toBeTruthy()
  })
})
