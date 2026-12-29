// @vitest-environment jsdom
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import App from '@/App'
import MatchPage from '@/pages/MatchPage'
import { EXAMPLE_JOB } from '@/lib/exampleJob'
import { BOOK_A_CALL } from '@/lib/suggestions'
import { frame, sseBody } from './helpers'

const FILE = 'https://github.com/o/Diablo/blob/a1b2c3d/backend/main.py#L1-L9'
const source = { kind: 'code', repo: 'o/Diablo', path: 'backend/main.py', sha: 'a1b2c3d', start_line: 1, end_line: 9, url: FILE, score: 1 }
const RESULT = {
  message: null,
  points: [
    { point: 'APIs in Python', verdict: 'backed', reason: 'Diablo is a FastAPI service.', sources: [source] },
    { point: 'Redis cache', verdict: 'partly', reason: 'It is named in a list of skills.', sources: [source] },
    { point: 'Kafka', verdict: 'none', reason: 'Nothing in the files that were found shows this.', sources: [] },
  ],
  not_checked: [],
  ask: ['Two years of experience', 'Notice period of 30 days'],
  searched_repos: 30,
  latency_ms: { read: 900, retrieve: 80, check: 4000, total: 4980 },
}

interface Server {
  // One entry for each check, in order. The last one also answers every later check.
  matches?: string[][]
  hang?: boolean
  booking?: boolean
}

function serve({ matches = [[frame('done', RESULT)]], hang = false, booking = false }: Server = {}) {
  const checks: { text: string; signal: AbortSignal }[] = []
  const chats: string[] = []
  vi.stubGlobal(
    'fetch',
    vi.fn(async (url: string, init?: RequestInit) => {
      if (url === '/ready') return new Response(JSON.stringify({ ready: true, features: { booking } }))
      if (url === '/v1/match/stream') {
        checks.push({ ...JSON.parse(String(init?.body)), signal: init?.signal })
        return new Response(sseBody(matches[Math.min(checks.length, matches.length) - 1]!, hang))
      }
      if (url === '/v1/chat/stream') {
        chats.push(JSON.parse(String(init?.body)).message)
        return new Response(sseBody([frame('done', { response: 'Which day suits you?', ui: null, booking_confirmed: false })]))
      }
      return new Response('{}', { status: 500 })
    }),
  )
  return { checks, chats }
}

const open = () => render(<MatchPage />, { wrapper: MemoryRouter })
const box = () => screen.getByLabelText<HTMLTextAreaElement>('Job description')
const button = (name: string) => screen.getByRole<HTMLButtonElement>('button', { name })
const check = (text = 'Python, Redis and Kafka') => {
  fireEvent.change(box(), { target: { value: text } })
  fireEvent.click(button('Check it against his work'))
}

beforeEach(() => {
  Element.prototype.scrollIntoView = vi.fn()
})

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  sessionStorage.clear()
})

describe('a job match', () => {
  it('checks the example and lists every point with its verdict, reason and links', async () => {
    const { checks } = serve()
    open()
    expect(button('Check it against his work').disabled).toBe(true)
    fireEvent.click(button('Use an example'))
    expect(box().value).toBe(EXAMPLE_JOB)
    fireEvent.click(button('Check it against his work'))

    expect(await screen.findByRole('heading', { name: '1 of 3 points is backed by his work' })).toBeTruthy()
    expect(checks.map((c) => c.text)).toEqual([EXAMPLE_JOB.trim()])
    expect(screen.getByText('1 partly, 1 without proof. Searched 30 repositories and his notes.')).toBeTruthy()
    const rows = [...screen.getByRole('list', { name: 'Points of the job description' }).children] as HTMLElement[]
    expect(rows.map((row) => within(row).getByRole('heading').textContent)).toEqual(['APIs in Python', 'Redis cache', 'Kafka'])
    expect(within(rows[0]!).getByText('Backed by his work')).toBeTruthy()
    expect(within(rows[0]!).getByText('Diablo is a FastAPI service.')).toBeTruthy()
    expect(within(rows[0]!).getByRole('link').getAttribute('href')).toBe(FILE)
    expect(within(rows[1]!).getByText('Partly')).toBeTruthy()
    expect(within(rows[2]!).getByText('No proof found')).toBeTruthy()
    expect(within(rows[2]!).queryByRole('link')).toBeNull()
    expect(screen.getByText(/A model wrote this/)).toBeTruthy()
  })

  it('shows the step it is at, and Cancel stops the request and keeps the text', async () => {
    const { checks } = serve({ matches: [[frame('status', { stage: 'reading' }), frame('status', { stage: 'searching' })]], hang: true })
    open()
    check()
    const step = await screen.findByText('Searching his repositories and notes', { selector: 'li' })
    expect(step.getAttribute('aria-current')).toBe('step')
    expect(box().readOnly).toBe(true)
    expect(button('Check it against his work').disabled).toBe(true)

    fireEvent.click(button('Cancel'))
    await waitFor(() => expect(screen.queryByRole('list', { name: 'Progress' })).toBeNull())
    expect(checks[0]!.signal.aborted).toBe(true)
    expect(box().value).toBe('Python, Redis and Kafka')
    expect(screen.queryByText(/could not/)).toBeNull()
  })

  it('starts one check on a double click', async () => {
    const { checks } = serve()
    open()
    fireEvent.change(box(), { target: { value: 'Python' } })
    const form = box().closest('form')!
    fireEvent.submit(form)
    fireEvent.submit(form)
    await screen.findByRole('heading', { name: /backed by his work/ })
    expect(checks).toHaveLength(1)
  })

  it('stops the request when the visitor leaves the page', async () => {
    const { checks } = serve({ matches: [[frame('status', { stage: 'reading' })]], hang: true })
    const { unmount } = open()
    check()
    await waitFor(() => expect(checks).toHaveLength(1))
    unmount()
    expect(checks[0]!.signal.aborted).toBe(true)
  })

  it('names the points that came after the first 8', async () => {
    serve({ matches: [[frame('done', { ...RESULT, not_checked: ['Go', 'Kubernetes'] })]] })
    open()
    check()
    expect(await screen.findByText('Not checked, because one check takes up to 8 points: Go; Kubernetes.')).toBeTruthy()
  })

  it('shows the friendly sentence for a text with nothing to check', async () => {
    const message = 'There is nothing in this text that his files could show.'
    serve({ matches: [[frame('done', { message, points: [], not_checked: [], ask: [], searched_repos: null })]] })
    open()
    check('Two eggs, flour and milk')
    expect(await screen.findByText(message, { selector: 'p' })).toBeTruthy()
    expect(screen.queryByRole('button', { name: 'Copy result' })).toBeNull()
  })
})

describe('the text box', () => {
  it('never cuts a long text and says how much is too much', () => {
    serve()
    open()
    expect(box().maxLength).toBe(-1)
    fireEvent.change(box(), { target: { value: 'x'.repeat(8000) } })
    expect(document.getElementById('job-length')!.textContent).toBe('8,000 of 8,000 characters')
    expect(button('Check it against his work').disabled).toBe(false)
    fireEvent.change(box(), { target: { value: 'x'.repeat(9234) } })
    expect(document.getElementById('job-length')!.textContent).toBe('9,234 of 8,000 characters, please shorten it by 1,234')
    expect(box().value).toHaveLength(9234)
    expect(button('Check it against his work').disabled).toBe(true)
  })

  it('is emptied by Clear, together with the result', async () => {
    serve()
    open()
    check()
    await screen.findByRole('heading', { name: /backed by his work/ })
    fireEvent.click(button('Clear'))
    expect(box().value).toBe('')
    expect(screen.queryByRole('heading', { name: /backed by his work/ })).toBeNull()
    expect(sessionStorage.getItem('diablo.match')).toBeNull()
  })
})

describe('a match that fails', () => {
  const error = { retryable: true, retry_after: null }

  it('says why, keeps the text and checks the same text again', async () => {
    const timeout = frame('error', { ...error, code: 'timeout', message: 'Checking took longer than a minute, so it was stopped.' })
    const { checks } = serve({ matches: [[timeout], [frame('done', RESULT)]] })
    open()
    check()
    expect(await screen.findByText('Checking took longer than a minute, so it was stopped.', { selector: 'p' })).toBeTruthy()
    fireEvent.click(button('Retry'))
    await screen.findByRole('heading', { name: '1 of 3 points is backed by his work' })
    expect(checks.map((c) => c.text)).toEqual(['Python, Redis and Kafka', 'Python, Redis and Kafka'])
  })

  it('counts down to the end of a limit of the gateway, as the chat does', async () => {
    serve({ matches: [[frame('error', { ...error, code: 'rate_limited', message: 'x', retry_after: 30, reason: 'user_rate_limit_exceeded' })]] })
    open()
    check()
    expect((await screen.findByText(/^Try again in/)).textContent).toMatch(/^Try again in (30|29) s/)
    expect(button('Try again').disabled).toBe(true)
  })

  it('says that Diablo cannot be reached when the stream ends early', async () => {
    serve({ matches: [[frame('status', { stage: 'checking' })]] })
    open()
    check()
    expect(await screen.findByRole('button', { name: 'Retry' })).toBeTruthy()
    expect(screen.queryByRole('list', { name: 'Progress' })).toBeNull()
  })
})

describe('what stays in the tab', () => {
  it('brings text and result back after a refresh', async () => {
    serve()
    const { unmount } = open()
    check()
    await screen.findByRole('heading', { name: /backed by his work/ })
    unmount()
    open()
    expect(screen.getByRole('heading', { name: '1 of 3 points is backed by his work' })).toBeTruthy()
    expect(box().value).toBe('Python, Redis and Kafka')
    expect(Element.prototype.scrollIntoView).toHaveBeenCalledTimes(2) // For the check, not for the refresh.
  })

  it('drops a saved result it cannot read and keeps the text', () => {
    serve()
    sessionStorage.setItem('diablo.match', JSON.stringify({ text: 'Python', result: { points: 'none' } }))
    open()
    expect(box().value).toBe('Python')
    expect(screen.queryByRole('button', { name: 'Copy result' })).toBeNull()
  })
})

describe('what to do with the result', () => {
  it('copies it as plain text', async () => {
    serve()
    const writeText = vi.fn().mockResolvedValue(undefined)
    vi.stubGlobal('navigator', { onLine: true, clipboard: { writeText } })
    open()
    check()
    fireEvent.click(await screen.findByRole('button', { name: 'Copy result' }))
    expect(await screen.findByRole('button', { name: 'Copied' })).toBeTruthy()
    expect(writeText.mock.calls[0]![0]).toMatch(/^Job match for Linga Raghavendra\n1 of 3 points is backed by his work\./)
  })

  it('lists what files cannot show, with LinkedIn while booking is off', async () => {
    serve()
    open()
    check()
    const ask = await screen.findByRole('region', { name: 'Ask him' })
    expect(within(ask).getAllByRole('listitem').map((li) => li.textContent)).toEqual(RESULT.ask)
    expect(within(ask).getByRole('link').getAttribute('href')).toContain('linkedin.com')
  })

  it('says what to ask him when the model lists nothing', async () => {
    serve({ matches: [[frame('done', { ...RESULT, ask: [] })]] })
    open()
    check()
    const ask = await screen.findByRole('region', { name: 'Ask him' })
    expect(ask.textContent).toContain('Years of experience, place of work, start date and salary are questions for him, not for his files.')
    expect(within(ask).queryByRole('list')).toBeNull()
  })
})

describe('between the chat and the job match', () => {
  it('takes a text that is too long for a question along, whole and without starting', async () => {
    const { checks, chats } = serve()
    render(<App />, { wrapper: MemoryRouter })
    const job = `Backend engineer\n${'Python. '.repeat(400)}`
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: job } })
    fireEvent.click(button('Check it as a job description'))
    await screen.findByRole('heading', { level: 1, name: /Check a job description/ })
    expect(box().value).toBe(job)
    expect([checks, chats]).toEqual([[], []])
  })

  it('starts a booking in the chat, once', async () => {
    const { chats } = serve({ booking: true })
    render(<App />, { wrapper: ({ children }) => <MemoryRouter initialEntries={['/match']}>{children}</MemoryRouter> })
    await screen.findByRole('heading', { level: 1, name: /Check a job description/ })
    check()
    fireEvent.click(await screen.findByRole('link', { name: 'Book a call with him' }))
    expect(await screen.findByText('Which day suits you?')).toBeTruthy()
    expect(chats).toEqual([BOOK_A_CALL])
  })
})
