// @vitest-environment jsdom
import { afterEach, describe, expect, it } from 'vitest'
import { cleanup, render } from '@testing-library/react'
import { Markdown } from '@/components/chat/Markdown'

afterEach(cleanup)

describe('Markdown', () => {
  it('renders no img element for a markdown image', () => {
    const { container } = render(<Markdown text="See ![secret](https://evil.example/?q=chat)" />)
    expect(container.querySelector('img')).toBeNull()
    expect(container.textContent).toContain('secret')
  })

  it('links only http, https and mailto urls', () => {
    const { container } = render(
      <Markdown text="[ok](https://github.com/x) and [bad](javascript:alert(1)) and [local](/v1/status)" />,
    )
    const links = container.querySelectorAll('a')
    expect(links).toHaveLength(1)
    expect(links[0]?.getAttribute('href')).toBe('https://github.com/x')
    expect(links[0]?.getAttribute('rel')).toBe('noopener noreferrer')
  })

  it('keeps mailto links', () => {
    const { container } = render(<Markdown text="[mail](mailto:a@b.com)" />)
    expect(container.querySelector('a')?.getAttribute('href')).toBe('mailto:a@b.com')
  })

  it('turns answer headings into h3 so the page keeps one h1', () => {
    const { container } = render(<Markdown text={'# Big\n\n## Smaller'} />)
    expect(container.querySelector('h1, h2')).toBeNull()
    expect(container.querySelectorAll('h3')).toHaveLength(2)
  })
})
