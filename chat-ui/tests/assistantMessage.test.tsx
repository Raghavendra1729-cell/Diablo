// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { AssistantMessage } from '@/components/chat/AssistantMessage'
import { applyStreamEvent, type ChatMessage } from '@/lib/chatMessage'
import { ANSWER_CUT_OFF } from '@/lib/chatErrors'

afterEach(cleanup)

function show(msg: Partial<ChatMessage>, stage: 'retrieving' | 'writing' | null = null, onRetry = () => {}) {
  const full: ChatMessage = { id: 2, role: 'assistant', content: '', createdAt: 0, state: 'done', ...msg }
  return render(
    <AssistantMessage msg={full} stage={stage} disabled={false} onSend={() => {}} onRetry={onRetry} onTrace={() => {}} />,
  )
}

describe('AssistantMessage', () => {
  it('shows the stage line before the first token', () => {
    const { container, rerender } = show({ state: 'streaming' })
    expect(screen.getByText("Searching Linga's repositories")).toBeTruthy()
    expect(container.querySelector('.answer')).toBeNull()
    rerender(
      <AssistantMessage msg={{ id: 2, role: 'assistant', content: '', createdAt: 0, state: 'streaming' }} stage="writing" disabled={false} onSend={() => {}} onRetry={() => {}} onTrace={() => {}} />,
    )
    expect(screen.getByText('Writing')).toBeTruthy()
  })

  it('marks the answer as streaming only while streaming', () => {
    const streaming = show({ state: 'streaming', content: 'Hello' })
    expect(streaming.container.querySelector('.answer')?.hasAttribute('data-streaming')).toBe(true)
    cleanup()
    const done = show({ state: 'done', content: 'Hello' })
    expect(done.container.querySelector('.answer')?.hasAttribute('data-streaming')).toBe(false)
  })

  it('shows a notice with and without retry', () => {
    show({ state: 'notice', content: 'Diablo has used up its model budget for today.' })
    expect(screen.getByText(/model budget/)).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull()
    expect(screen.queryByText('Copy')).toBeNull()
    cleanup()
    show({ state: 'notice', content: 'The answer was too long.', retryText: 'q' })
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
  })

  it('renders the rate limit notice with and without a reason, and the too-long notice', () => {
    const limited = (reason?: string) =>
      applyStreamEvent(
        { type: 'error', error: { code: 'rate_limited', message: '', retryable: true, retry_after: 30, reason } },
        '',
        'q',
      )
    show(limited('budget_exceeded'))
    expect(screen.getByText('Diablo has used up its model budget for today. Try again in 30 seconds.')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeTruthy()
    cleanup()
    show(limited())
    expect(screen.getByText('Too many requests. Try again in 30 seconds.')).toBeTruthy()
    cleanup()
    const tooLong = applyStreamEvent(
      { type: 'done', result: { response: 'He built', ui: null, bookingConfirmed: false, bookingDetails: null, truncated: true } },
      'He built',
      'q',
    )
    show(tooLong)
    expect(screen.getByText('He built')).toBeTruthy()
    expect(screen.getByText(ANSWER_CUT_OFF)).toBeTruthy()
  })

  it('retries an error', () => {
    const onRetry = vi.fn()
    show({ state: 'error', content: 'Something broke.', retryText: 'q' }, null, onRetry)
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('explains a cut off answer and a stopped one', () => {
    show({ state: 'cutoff', content: 'Partial', retryText: 'q' })
    expect(screen.getByText('The answer was cut off.')).toBeTruthy()
    cleanup()
    show({ state: 'stopped', content: 'Partial' })
    expect(screen.getByText('Stopped.')).toBeTruthy()
  })

  it('offers trace and copy after the answer, with no sources for a greeting', () => {
    show({ content: 'Hi', requestId: 'req_1' })
    expect(screen.getByText('How this was answered')).toBeTruthy()
    expect(screen.getByText('Copy')).toBeTruthy()
    expect(screen.queryByText(/No source files/)).toBeNull()
  })
})
