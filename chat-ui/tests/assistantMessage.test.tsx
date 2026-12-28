// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { AssistantMessage } from '@/components/chat/AssistantMessage'
import { applyStreamEvent, type ChatMessage } from '@/lib/chatMessage'
import { ANSWER_CUT_OFF } from '@/lib/failures'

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
    expect(screen.getByText('Searching his notes and repositories')).toBeTruthy()
    expect(container.querySelector('.answer')).toBeNull()
    rerender(
      <AssistantMessage msg={{ id: 2, role: 'assistant', content: '', createdAt: 0, state: 'streaming' }} stage="writing" disabled={false} onSend={() => {}} onRetry={() => {}} onTrace={() => {}} />,
    )
    expect(screen.getByText('Writing the answer')).toBeTruthy()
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
    expect(screen.getByText("Today's model budget is used up.")).toBeTruthy()
    cleanup()
    show(limited())
    expect(screen.getByText('Too many questions are coming in at once.')).toBeTruthy()
    cleanup()
    const tooLong = applyStreamEvent(
      { type: 'done', result: { response: 'He built', kind: 'answer', ui: null, bookingConfirmed: false, bookingDetails: null, truncated: true, timing: null, tools: [], searchedRepos: null } },
      'He built',
      'q',
    )
    show(tooLong)
    expect(screen.getByText('He built')).toBeTruthy()
    expect(screen.getByText(ANSWER_CUT_OFF)).toBeTruthy()
  })

  it('drops Retry from an older reply', () => {
    const full: ChatMessage = { id: 2, role: 'assistant', content: 'Something broke.', createdAt: 0, state: 'error', retryText: 'q' }
    render(<AssistantMessage msg={full} stage={null} disabled onSend={() => {}} onRetry={() => {}} onTrace={() => {}} latest={false} />)
    expect(screen.queryByRole('button', { name: 'Retry' })).toBeNull()
  })

  it('retries an error', () => {
    const onRetry = vi.fn()
    show({ state: 'error', content: 'Something broke.', retryText: 'q' }, null, onRetry)
    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('explains a cut off answer and a stopped one', () => {
    show({ state: 'cutoff', content: 'Partial', retryText: 'q' })
    expect(screen.getByText('The answer was cut off here.')).toBeTruthy()
    cleanup()
    const onRetry = vi.fn()
    show({ state: 'stopped', content: 'Partial', retryText: 'q' }, null, onRetry)
    expect(screen.getByText('Stopped. The answer above is incomplete.')).toBeTruthy()
    fireEvent.click(screen.getByRole('button', { name: 'Ask again' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('says so when a question was stopped before the first word, and offers to ask it again', () => {
    const onRetry = vi.fn()
    show({ state: 'stopped', content: '', retryText: 'q' }, null, onRetry)
    expect(screen.getByText('Stopped before the answer began.')).toBeTruthy()
    expect(screen.queryByText('Copy')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'Ask again' }))
    expect(onRetry).toHaveBeenCalledTimes(1)
  })

  it('says what was searched and how long it took, from the data of this answer only', () => {
    const src = { repo: 'o/r', path: 'a.md', sha: 'HEAD', start_line: 1, end_line: 2, url: 'https://github.com/o/r', score: 1 }
    const facts = () => screen.queryAllByRole('listitem').filter((li) => li.closest('[aria-label^="What this answer took"]')).map((li) => li.textContent?.replace(/\u00a0/g, ' '))
    show({ content: 'Hi', sources: [src], searchedRepos: 29, timing: { search: 104, firstToken: 1811, total: 2543 }, tools: ['get_cp_profiles', 'get_cp_profiles'] })
    expect(facts()).toEqual(['searched 29 repos, listed 1 source', 'looked up: Coding profiles', 'search 104 ms', 'first word 1.8 s', 'total 2.5 s'])
    cleanup()
    // A booking reply or a refusal comes from the server: no search, no model.
    show({ content: 'Pick a time.', sources: [], searchedRepos: null, timing: { search: 0, firstToken: null, total: 412 }, tools: ['check_availability'] })
    expect(facts()).toEqual(['looked up: Free times in the calendar', 'answered by the server, no model needed', 'total 412 ms'])
    cleanup()
    show({ content: 'Hi' })
    expect(facts()).toEqual([])
  })

  it('offers trace and copy after the answer, with no sources for a greeting', () => {
    show({ content: 'Hi', requestId: 'req_1' })
    expect(screen.getByText('How this was answered')).toBeTruthy()
    expect(screen.getByText('Copy')).toBeTruthy()
    expect(screen.queryByText(/no sources are listed/)).toBeNull()
  })

  it('sets a reply the backend calls not covered apart and offers next questions', () => {
    const onSend = vi.fn()
    const full: ChatMessage = { id: 2, role: 'assistant', content: "His notes here don't cover that.", createdAt: 0, state: 'done', kind: 'not_covered', sources: [] }
    render(
      <AssistantMessage msg={full} stage={null} disabled={false} onSend={onSend} onRetry={() => {}} onTrace={() => {}} nextQuestions={[{ text: 'What is his LeetCode rating?' }]} />,
    )
    expect(screen.getByText(/no sources are listed/)).toBeTruthy()
    expect(screen.queryByText('Sources')).toBeNull()
    fireEvent.click(screen.getByRole('button', { name: 'What is his LeetCode rating?' }))
    expect(onSend).toHaveBeenCalledWith('What is his LeetCode rating?')
  })

  it('treats a reply with sources as an answer, and offers what to ask next', () => {
    const src = { repo: 'o/r', path: 'a.md', sha: 'HEAD', start_line: 1, end_line: 2, url: 'https://github.com/o/r', score: 1, kind: 'profile' as const }
    const full: ChatMessage = { id: 2, role: 'assistant', content: '1844', createdAt: 0, state: 'done', kind: 'answer', sources: [src] }
    render(
      <AssistantMessage msg={full} stage={null} disabled={false} onSend={() => {}} onRetry={() => {}} onTrace={() => {}} nextQuestions={[{ text: 'Q?' }]} />,
    )
    expect(screen.queryByText(/no sources are listed/)).toBeNull()
    expect(screen.getByText('Ask next:')).toBeTruthy()
    expect(screen.getByRole('button', { name: 'Q?' })).toBeTruthy()
  })

  it('decides the non-answer box from kind, not from the source list', () => {
    const base: ChatMessage = { id: 2, role: 'assistant', content: 'Hello! Ask me about him.', createdAt: 0, state: 'done', sources: [] }
    const props = { stage: null, disabled: false, onSend: () => {}, onRetry: () => {}, onTrace: () => {} }
    render(<AssistantMessage msg={{ ...base, kind: 'answer' }} {...props} />)
    expect(screen.queryByText(/no sources are listed/)).toBeNull()
    cleanup()
    render(<AssistantMessage msg={{ ...base, content: "That's not something I discuss about him.", kind: 'private' }} {...props} />)
    expect(screen.getByText(/A private matter/)).toBeTruthy()
    expect(screen.getByText('Private')).toBeTruthy()
    expect(screen.queryByText('Off topic')).toBeNull()
    cleanup()
    render(<AssistantMessage msg={{ ...base, content: 'I can only discuss professional qualifications.', kind: 'off_topic' }} {...props} />)
    expect(screen.getByText(/Outside what this assistant answers/)).toBeTruthy()
    expect(screen.getByText('Off topic')).toBeTruthy()
    expect(screen.getByText(/questions about him and his work/)).toBeTruthy()
    cleanup()
    render(<AssistantMessage msg={{ ...base, content: "I don't have that detail.", kind: 'not_covered' }} {...props} />)
    expect(screen.getByText('Not covered')).toBeTruthy()
    expect(screen.getByText(/Try naming a project/)).toBeTruthy()
  })

  it('gives a failed answer direct links to his work', () => {
    show({ state: 'error', content: 'The model is unavailable right now.' })
    expect(screen.getByRole('link', { name: /GitHub/ }).getAttribute('href')).toContain('github.com/')
    expect(screen.getByRole('link', { name: /LinkedIn/ })).toBeTruthy()
  })

  it('books with one button after the details are repeated, only on the latest reply', () => {
    const onSend = vi.fn()
    const msg: ChatMessage = { id: 2, role: 'assistant', content: 'Is that correct?', createdAt: 0, state: 'done', ui: { type: 'confirm' } }
    const props = { msg, stage: null, disabled: false, onSend, onRetry: () => {}, onTrace: () => {} }
    const { rerender } = render(<AssistantMessage {...props} latest />)
    fireEvent.click(screen.getByRole('button', { name: 'Yes, book it' }))
    expect(onSend).toHaveBeenCalledWith('Yes, book it')
    rerender(<AssistantMessage {...props} latest={false} />)
    expect(screen.queryByRole('button', { name: 'Yes, book it' })).toBeNull()
  })
})
