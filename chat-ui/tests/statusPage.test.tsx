// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import StatusPage from '@/pages/StatusPage'
import { AnswersSection } from '@/components/status/AnswersSection'
import { ColumnChart } from '@/components/status/ColumnChart'
import { FreshnessSection } from '@/components/status/FreshnessSection'
import { Headline } from '@/components/status/Headline'
import { HowItFits } from '@/components/status/HowItFits'
import { LiveSection } from '@/components/status/LiveSection'
import { ProvidersSection } from '@/components/status/ProvidersSection'
import { SearchSection } from '@/components/status/SearchSection'
import { secondColumns, SpeedSection } from '@/components/status/SpeedSection'
import { ToolsSection } from '@/components/status/ToolsSection'
import { dayColumns, UsageSection } from '@/components/status/UsageSection'
import type { IndexRepo, LiveReport, ServiceStatus } from '@/api/types'
import { NOT_MEASURED } from '@/lib/format'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const hoursAgo = (h: number) => new Date(Date.now() - h * 3_600_000).toISOString()

// A new or older backend: no answers yet, no database, none of the optional fields.
const bare: ServiceStatus = {
  version: 'abc1234',
  index: { repos: null, last_indexed_at: null, push_to_searchable_s: { p50: null, p95: null, n: 0 } },
  eval: null,
  latency_ms: { first_token: { p50: null, p95: null }, total: { p50: null, p95: null }, n: 0 },
  providers: { gateway: { url_configured: true, state: 'down', providers: null }, fallbacks_24h: null },
  features: { booking: false, voice: true },
}

const days = Array.from({ length: 14 }, (_, i) => ({ day: `2026-12-${String(13 + i)}`, answers: i === 13 ? 22 : i % 2 }))

const full: ServiceStatus = {
  ...bare,
  index: { repos: 29, last_indexed_at: hoursAgo(2), push_to_searchable_s: { p50: 6, p95: 57.7, n: 33 } },
  eval: { git_sha: 'f679359', run_at: '2026-12-15T06:40:29Z', k: 6, holdout_n: 32, holdout_hit_rate: 0.71875, holdout_mrr: 0.5046875, code_read_n: 20, code_read_hit_rate: 0.45 },
  latency_ms: { first_token: { p50: 1944, p95: 5770 }, total: { p50: 3649, p95: 10227 }, n: 22 },
  providers: {
    gateway: { url_configured: true, state: 'up', providers: [{ name: 'hf', healthy: true, last_seen: hoursAgo(1) }, { name: 'sim-a', healthy: false, last_seen: null }] },
    fallbacks_24h: 0,
    errors_24h: { model_unavailable: 3, model_busy: 7, rate_limited: 1 },
  },
  usage: { answers_24h: 22, answers_7d: 25, answers_total: 144 },
  history: { kept_days: 30, answers_by_day: days, answers_by_second: [4, 2, 5, 6, 1, 1, 0, 0, 1, 0, 2] },
  tools: { calls_7d: 11, ok_7d: 10, success_rate_7d: 0.909, by_tool: [{ name: 'check_availability', calls: 10, ok: 9 }, { name: 'list_my_repos', calls: 1, ok: 1 }] },
  answer_eval: {
    right: 72,
    n: 78,
    groups: { right_tool: { right: 12, n: 12 }, no_tool: { right: 8, n: 10 }, new_group: { right: 1, n: 2 } },
    lookup_only: 4,
    run_at: '2026-12-28T09:30:28Z',
    server_version: '2b368e0',
  },
  match_eval: null,
  webhooks: { enabled: true, last_received_at: hoursAgo(2), received_7d: 34 },
}

const MATCH = {
  right: 30,
  n: 35,
  groups: { none: { right: 9, n: 10 }, ask: { right: 2, n: 5 } },
  lookup_only: 0,
  run_at: '2026-12-29T09:00:00Z',
  server_version: 'abc1234',
}

const figures = (container: HTMLElement) => [...container.querySelectorAll('dd.order-1')].map((d) => d.textContent?.replace(/\u00a0/g, ' '))

describe('headline numbers', () => {
  it('shows the four numbers with what they are measured on', () => {
    const { container } = render(<Headline status={full} />)
    expect(figures(container)).toEqual(['72 of 78', '1.9 s', '6.0 s', '144'])
    for (const note of ["the project's own questions, on the live site, 28 Dec 2026", '22 answers in 24 h', '33 pushes', "last 30 days, test questions included"]) {
      expect(container.textContent).toContain(note)
    }
  })

  it('shows dashes while loading and when nothing is known, never a zero', () => {
    const { container, rerender } = render(<Headline status={null} />)
    expect(figures(container)).toEqual(['—', '—', '—', '—'])
    rerender(<Headline status={bare} />)
    expect(figures(container)).toEqual(['—', '—', '—', '—'])
    expect(container.textContent).toContain('no answers in the last 24 h')
  })
})

describe('charts', () => {
  it('names the highest column, shows another on hover, and has every value in a table', () => {
    const { container } = render(<ColumnChart title="Answers a day" heading="Day" columns={dayColumns(days)} />)
    const caption = container.querySelector('figcaption')!
    expect(caption.textContent).toContain('Most: 26 Dec 2026, 22')
    const first = container.querySelector('[role="img"] > div > div')!
    fireEvent.pointerEnter(first)
    expect(caption.textContent).toContain('13 Dec 2026, 0')
    expect(container.querySelectorAll('tbody tr')).toHaveLength(14)
  })

  it('draws no bar for zero and no chart without data', () => {
    const { container, rerender } = render(<ColumnChart title="T" heading="H" columns={[{ label: 'a', value: 0 }, { label: 'b', value: 2 }]} />)
    expect(container.querySelectorAll('.bg-accent')).toHaveLength(1)
    rerender(<ColumnChart title="T" heading="H" columns={[{ label: 'a', value: 0 }]} />)
    expect(container.textContent).toBe('T: nothing to draw yet.')
    rerender(<ColumnChart title="T" heading="H" columns={[]} />)
    expect(container.textContent).toBe('T: nothing to draw yet.')
  })

  it('labels the groups of seconds and puts a tick on today', () => {
    expect(secondColumns([1, 2, 3]).map((c) => c.label)).toEqual(['0 to 1 s', '1 to 2 s', '2 s or more'])
    const ticks = dayColumns(days).map((c) => c.tick)
    expect(ticks[13]).toBe('26')
    expect(ticks.filter(Boolean)).toHaveLength(5)
  })
})

describe('sections', () => {
  it('says the medians in one sentence, or that there are none', () => {
    const { rerender } = render(<SpeedSection status={full} />)
    expect(screen.getByText('Half of the answers start within 1.9 s, and half are finished within 3.6 s.')).toBeTruthy()
    rerender(<SpeedSection status={bare} />)
    expect(screen.getByText(/No answers in the last 24 hours/)).toBeTruthy()
  })

  it('counts answers, not visitors, and explains the limits', () => {
    const { container } = render(<UsageSection status={full} />)
    expect(screen.getByText('25 answers in the last 7 days.')).toBeTruthy()
    expect(container.textContent).toContain('These are answers, not visitors')
    expect(screen.getByText('Answers, last 30 days')).toBeTruthy()
    expect(container.textContent).toContain('The LLM gateway counts both.')
  })

  it('shows each tool with its share, and no list without calls', () => {
    const { rerender } = render(<ToolsSection status={full} />)
    expect(screen.getByText('10 of 11 live lookups worked in the last 7 days.')).toBeTruthy()
    expect(screen.getByText('9 of 10')).toBeTruthy()
    rerender(<ToolsSection status={{ ...full, tools: { calls_7d: 0, ok_7d: 0, success_rate_7d: null, by_tool: [] } }} />)
    expect(screen.getByText('No live lookups in the last 7 days.')).toBeTruthy()
    expect(screen.queryByRole('list')).toBeNull()
  })

  it('leads the answer test with its result, and says when it ran, on what, and what passed means', () => {
    const { container } = render(<AnswersSection status={full} />)
    expect(screen.getByText('72 of 78 test questions passed every check on the live site.')).toBeTruthy()
    expect(container.textContent).toContain('One run on 28 Dec 2026, version 2b368e0.')
    expect(container.textContent).toContain('None come from visitors.')
    expect(container.textContent).toContain('These are simple checks, so a weak answer can still pass.')
    expect(container.textContent).toContain('In 4 of the 6 misses the answer was right')
    const href = (name: RegExp) => screen.getByRole('link', { name }).getAttribute('href')
    expect(href(/How this is measured/)).toMatch(/docs\/TESTING\.md$/)
    expect(href(/Every question/)).toMatch(/results\/cases_holdout\.json$/)
  })

  it('lists the answer test by kind of question, in the order of the file', () => {
    const { container } = render(<AnswersSection status={full} />)
    const rows = [...container.querySelectorAll('dl > div')].map((row) => row.textContent)
    expect(rows).toEqual(['Needs a live lookup, such as his latest pushes12 of 12', 'Needs no live lookup8 of 10', 'new_group1 of 2'])
  })

  it('shows the job match test only when it was run', () => {
    const { container, rerender } = render(<AnswersSection status={full} />)
    expect(container.textContent).not.toContain('Job match')
    rerender(<AnswersSection status={{ ...full, match_eval: MATCH }} />)
    expect(screen.getByText('30 of 35')).toBeTruthy()
    expect(container.textContent).toContain('9 of 10 things that are nowhere in his files got "No proof found".')
    expect(container.textContent).toContain('2 of 5 things that only he can answer were listed as questions for him.')
    expect(container.textContent).toContain('One run on 29 Dec 2026, version abc1234.')
  })

  it('gives every search score with its sample size and date', () => {
    const { container } = render(<SearchSection status={full} />)
    expect(screen.getByText('For 23 of 32 test questions, search finds a right source. Code is harder: 9 of 20.')).toBeTruthy()
    expect(screen.getByText('0.72')).toBeTruthy()
    expect(screen.getByText('0.45')).toBeTruthy()
    expect(container.textContent).toContain('32 questions, never used for tuning, 15 Dec 2026')
    expect(container.textContent).toContain('20 questions about code, 15 Dec 2026')
    expect(screen.getByRole('link', { name: /How this is measured/ }).getAttribute('href')).toMatch(/docs\/TESTING\.md$/)
  })

  it('names the providers and says which ones only serve the demo', () => {
    const { container } = render(<ProvidersSection status={full} />)
    expect(screen.getByText('Hugging Face')).toBeTruthy()
    expect(screen.getByText('up, seen 1 h ago')).toBeTruthy()
    expect(container.textContent).toContain('never answer Diablo')
    expect(screen.getByText('7')).toBeTruthy()
  })

  it('shows not measured, never a crash, on a bare status', () => {
    render(
      <>
        <SpeedSection status={bare} />
        <UsageSection status={bare} />
        <ToolsSection status={bare} />
        <AnswersSection status={bare} />
        <SearchSection status={bare} />
        <FreshnessSection status={bare} index={null} />
        <ProvidersSection status={bare} />
      </>,
    )
    expect(screen.getAllByText(NOT_MEASURED).length).toBeGreaterThan(10)
    expect(screen.getAllByText('No test run is stored yet.')).toHaveLength(2)
  })

  it('lists every repository, a failed one first and then the newest', () => {
    const repo = (name: string, at: string | null, state: IndexRepo['status'] = 'ok'): IndexRepo => ({ full_name: `o/${name}`, indexed_sha: at ? 'abcdef123456' : null, indexed_at: at, status: state })
    const repos = [repo('old', '2026-01-01T00:00:00Z'), repo('bad', null, 'failed'), repo('new', '2026-06-01T00:00:00Z')]
    render(<FreshnessSection status={full} index={{ repos, jobs: { queued: 0, running: 1, failed: 0 }, chunks: 5 }} />)
    const list = screen.getByText('All 3 repositories, 1 failed').closest('details')!
    expect([...list.querySelectorAll('dt')].map((d) => d.textContent)).toEqual(['bad', 'new', 'old'])
    expect(screen.getByText('0 waiting, 1 running, 0 failed')).toBeTruthy()
  })
})

describe('how it fits', () => {
  it('links the projects in the order of a question, and never calls Sasta Ollama deployed', () => {
    const { container } = render(<HowItFits status={full} />, { wrapper: MemoryRouter })
    expect([...container.querySelectorAll('h3')].map((h) => h.textContent)).toEqual(['You', 'Diablo, version abc1234', 'LLM gateway, up', 'Hugging Face, up'])
    expect(screen.getByRole('link', { name: /^Open/ }).getAttribute('href')).toBe('https://gateway-raghav.duckdns.org')
    expect(container.textContent).toContain('It runs only on Linga\'s Mac')
  })
})

describe('live sources', () => {
  const profile = { handle: 'h', fetched_at: '2026-12-17T10:00:00Z', rank: null }
  const live: LiveReport = {
    fetched_at: '2026-12-17T10:00:00Z',
    cp: [
      { ...profile, site: 'codeforces', label: 'Codeforces', url: 'https://codeforces.com/profile/h', ok: true, rating: 1150, max_rating: 1190, solved: null },
      { ...profile, site: 'codechef', label: 'CodeChef', url: 'https://www.codechef.com/users/h', ok: false, rating: null, max_rating: null, solved: null },
    ],
    github: { public_repos: 49, latest_push: { repo: 'llm-gateway', url: 'https://github.com/o/llm-gateway', pushed_at: hoursAgo(3) } },
  }

  it('lists each source with its value, link and time', () => {
    render(<LiveSection live={live} failed={false} />)
    expect(screen.getByText("Linga's latest push was to llm-gateway, 3 h ago.")).toBeTruthy()
    expect(screen.getByRole('link', { name: /Codeforces/ }).getAttribute('href')).toBe('https://codeforces.com/profile/h')
    expect(screen.getByText('rating 1150, max 1190')).toBeTruthy()
    expect(screen.getByText('unavailable')).toBeTruthy()
    expect(screen.getByText('49 public repositories')).toBeTruthy()
  })

  it('says so when they could not be read', () => {
    render(<LiveSection live={null} failed />)
    expect(screen.getByText('The public profiles could not be read right now.')).toBeTruthy()
  })
})

describe('StatusPage', () => {
  const liveReport: LiveReport = { fetched_at: '2026-12-17T10:00:00Z', cp: [], github: null }
  const serve = (status: ServiceStatus) =>
    vi.fn(async (url: string) => {
      const body = url.includes('index') ? { repos: [], jobs: { queued: 0, running: 0, failed: 0 } } : url.includes('/v1/live') ? liveReport : status
      return new Response(JSON.stringify(body), { status: 200 })
    })

  it('loads, fails, then works after Refresh, and keeps the numbers when a later refresh fails', async () => {
    const fetchMock = vi.fn().mockRejectedValue(new Error('down'))
    vi.stubGlobal('fetch', fetchMock)
    render(<StatusPage />, { wrapper: MemoryRouter })
    expect(screen.getByText('Loading the numbers')).toBeTruthy()
    await screen.findByText('The numbers cannot be read right now.')
    expect(screen.getByRole('heading', { name: 'How it fits together' })).toBeTruthy()
    fetchMock.mockImplementation(serve(full))
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    await screen.findByText(/Updated just now/)
    fetchMock.mockRejectedValue(new Error('down'))
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    await screen.findByText(/The last refresh failed/)
    expect(screen.getByText('25 answers in the last 7 days.')).toBeTruthy()
  })

  it('has one h1 and the sections in reading order', async () => {
    vi.stubGlobal('fetch', serve(full))
    render(<StatusPage />, { wrapper: MemoryRouter })
    await screen.findByRole('heading', { name: 'Speed' })
    expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
    expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
      'How it fits together',
      'Answer quality',
      'Speed',
      'Usage and limits',
      'Live lookups',
      'Search quality',
      'Freshness',
      'Model providers',
      'Public profiles',
    ])
  })

  it('shows the live metrics link only when the server has an address for it', async () => {
    vi.stubGlobal('fetch', serve(full))
    const { unmount } = render(<StatusPage />, { wrapper: MemoryRouter })
    await screen.findByRole('heading', { name: 'Speed' })
    expect(screen.queryByRole('link', { name: /Live metrics/ })).toBeNull()
    unmount()
    vi.stubGlobal('fetch', serve({ ...full, features: { ...full.features, live_metrics_url: 'https://metrics.example.com/d/1' } }))
    render(<StatusPage />, { wrapper: MemoryRouter })
    await waitFor(() => expect(screen.getByRole('link', { name: /Live metrics/ }).getAttribute('href')).toBe('https://metrics.example.com/d/1'))
  })
})
