// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { Composer } from '@/components/chat/Composer'

afterEach(() => {
  cleanup()
})

describe('Composer', () => {
  it('sends on Enter and clears the textarea', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: 'Tell me about orderbook' } })
    fireEvent.keyDown(input, { key: 'Enter' })

    expect(onSend).toHaveBeenCalledTimes(1)
    expect(onSend).toHaveBeenCalledWith('Tell me about orderbook')
    expect(input.value).toBe('')
  })

  it('does not send on Shift+Enter', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: 'Line one' } })
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })

    expect(onSend).not.toHaveBeenCalled()
    expect(input.value).toBe('Line one')
  })

  it('does not send on Enter during IME composition', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: '日本語' } })
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true })

    expect(onSend).not.toHaveBeenCalled()
    expect(input.value).toBe('日本語')
  })

  it('shows Stop instead of Send while streaming and calls onStop', () => {
    const onStop = vi.fn()
    render(<Composer streaming waking={false} onSend={() => {}} onStop={onStop} />)

    expect(screen.queryByRole('button', { name: 'Send' })).toBeNull()
    const stopButton = screen.getByRole('button', { name: 'Stop the answer' })
    fireEvent.click(stopButton)

    expect(onStop).toHaveBeenCalledTimes(1)
  })

  it('shows the waking line only while waking, and the composer stays enabled', () => {
    const { rerender } = render(
      <Composer streaming={false} waking={false} onSend={() => {}} onStop={() => {}} />,
    )

    expect(
      screen.queryByText('Diablo is waking up. The first answer can take up to a minute.'),
    ).toBeNull()

    rerender(<Composer streaming={false} waking onSend={() => {}} onStop={() => {}} />)

    expect(
      screen.getByText('Diablo is waking up. The first answer can take up to a minute.'),
    ).toBeTruthy()
    expect(screen.getByLabelText<HTMLTextAreaElement>('Message').disabled).toBe(false)
  })
})
