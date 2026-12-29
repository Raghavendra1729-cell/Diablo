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
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} onJobText={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: 'Tell me about orderbook' } })
    fireEvent.keyDown(input, { key: 'Enter' })

    expect(onSend).toHaveBeenCalledTimes(1)
    expect(onSend).toHaveBeenCalledWith('Tell me about orderbook')
    expect(input.value).toBe('')
  })

  it('does not send on Shift+Enter', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} onJobText={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: 'Line one' } })
    fireEvent.keyDown(input, { key: 'Enter', shiftKey: true })

    expect(onSend).not.toHaveBeenCalled()
    expect(input.value).toBe('Line one')
  })

  it('does not send on Enter during IME composition', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} waking={false} onSend={onSend} onStop={() => {}} onJobText={() => {}} />)

    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: '日本語' } })
    fireEvent.keyDown(input, { key: 'Enter', isComposing: true })

    expect(onSend).not.toHaveBeenCalled()
    expect(input.value).toBe('日本語')
  })

  it('shows Stop instead of Send while streaming and calls onStop', () => {
    const onStop = vi.fn()
    render(<Composer streaming waking={false} onSend={() => {}} onStop={onStop} onJobText={() => {}} />)

    expect(screen.queryByRole('button', { name: 'Send' })).toBeNull()
    const stopButton = screen.getByRole('button', { name: 'Stop the answer' })
    fireEvent.click(stopButton)

    expect(onStop).toHaveBeenCalledTimes(1)
  })

  it('has a button of its own for Stop, so a click on it never sends the next question', () => {
    const composer = (streaming: boolean) => <Composer streaming={streaming} onSend={() => {}} onStop={() => {}} onJobText={() => {}} />
    const { rerender } = render(composer(true))
    const stopButton = screen.getByRole('button', { name: 'Stop the answer' })
    rerender(composer(false))
    expect(screen.getByRole('button', { name: 'Send' })).not.toBe(stopButton)
  })

  it('shows the waking line only while waking, and the composer stays enabled', () => {
    const { rerender } = render(
      <Composer streaming={false} waking={false} onSend={() => {}} onStop={() => {}} onJobText={() => {}} />,
    )

    expect(
      screen.queryByText('Diablo is waking up. The first answer can take up to a minute.'),
    ).toBeNull()

    rerender(<Composer streaming={false} waking onSend={() => {}} onStop={() => {}} onJobText={() => {}} />)

    expect(
      screen.getByText('Diablo is waking up. The first answer can take up to a minute.'),
    ).toBeTruthy()
    expect(screen.getByLabelText<HTMLTextAreaElement>('Message').disabled).toBe(false)
  })

  it('keeps a long paste whole, says the limit and offers to check it as a job description', () => {
    const onSend = vi.fn()
    const onJobText = vi.fn()
    render(<Composer streaming={false} onSend={onSend} onStop={() => {}} onJobText={onJobText} />)
    const job = `Backend engineer\n${'Python. '.repeat(400)}`
    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    expect(input.maxLength).toBe(-1) // With a limit here the browser cuts a paste without a word.

    fireEvent.change(input, { target: { value: job } })
    expect(input.value).toBe(job)
    expect(screen.getByText('A question can have up to 2,000 characters.')).toBeTruthy()
    expect(screen.getByText('3,216 characters')).toBeTruthy()
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSend).not.toHaveBeenCalled()
    expect(screen.getByRole<HTMLButtonElement>('button', { name: 'Send' }).disabled).toBe(true)

    fireEvent.click(screen.getByRole('button', { name: 'Check it as a job description' }))
    expect(onJobText).toHaveBeenCalledWith(job)
  })

  it('sends a question that is exactly as long as the limit', () => {
    const onSend = vi.fn()
    render(<Composer streaming={false} onSend={onSend} onStop={() => {}} onJobText={() => {}} />)
    const input = screen.getByLabelText<HTMLTextAreaElement>('Message')
    fireEvent.change(input, { target: { value: `${'x'.repeat(2000)}\n` } })
    expect(screen.queryByRole('button', { name: 'Check it as a job description' })).toBeNull()
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(onSend).toHaveBeenCalledTimes(1)
  })
})
