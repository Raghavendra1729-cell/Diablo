// @vitest-environment jsdom
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import StatusPage from '@/pages/StatusPage'
import { FeaturesSection, FreshnessSection, ProvidersSection, QualitySection, ToolsSection, UsageSection } from '@/components/status/StatusSections'
import { GlanceStrip, LiveSection, ReposSection } from '@/components/status/LiveSections'
import type { IndexRepo, LiveReport, ServiceStatus } from '@/api/types'
import { NOT_MEASURED } from '@/lib/format'

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

const status: ServiceStatus = {
  version: 'abc1234',
  index: { repos: null, last_indexed_at: null, push_to_searchable_s: { p50: null, p95: null, n: 0 } },
  eval: { git_sha: 'abc1234', run_at: '2026-12-14T08:00:00Z', k: 6, holdout_n: 32, holdout_hit_rate: 0.688, holdout_mrr: 0.511, code_read_n: 20, code_read_hit_rate: 0.3 },
  latency_ms: { first_token: { p50: null, p95: null }, total: { p50: null, p95: null }, n: 0 },
  providers: { gateway: { url_configured: true, state: 'up', providers: [{ name: 'sasta', healthy: false, last_seen: null }] }, fallbacks_24h: null },
  features: { booking: false, voice: true },
}

it('shows not measured when the database gave no repo count', () => {
  render(<FreshnessSection status={status} index={null} />)
  expect(screen.getAllByText(NOT_MEASURED).length).toBeGreaterThan(0)
})

it('shows the held-out hit rate and the code read rate from the eval block', () => {
  render(<QualitySection status={status} />)
  expect(screen.getByText('Hit rate@6')).toBeTruthy()
  expect(screen.getByText('0.69')).toBeTruthy()
  expect(screen.getByText('Code read')).toBeTruthy()
  expect(screen.getByText('0.30')).toBeTruthy()
})

it('shows one row per gateway provider', () => {
  render(<ProvidersSection status={status} />)
  expect(screen.getByText('sasta')).toBeTruthy()
  expect(screen.getByText('down')).toBeTruthy()
})

it('shows the model error counts only when the status has them', () => {
  const { rerender } = render(<ProvidersSection status={status} />)
  expect(screen.queryByText('Model down errors in 24 h')).toBeNull()
  const errors_24h = { model_unavailable: 3, model_busy: 7, rate_limited: 1 }
  rerender(<ProvidersSection status={{ ...status, providers: { ...status.providers, errors_24h } }} />)
  expect(screen.getByText('Model down errors in 24 h')).toBeTruthy()
  expect(screen.getByText('3')).toBeTruthy()
  expect(screen.getByText('7')).toBeTruthy()
})

it('shows the voice number and muted not-configured features', () => {
  render(<FeaturesSection status={{ ...status, features: { booking: false, voice: true, voice_number: '+1 555 0100' } }} />)
  expect(screen.getByText('available, +1 555 0100')).toBeTruthy()
  expect(screen.getByText('not available').className).toContain('text-muted')
})

const liveReport: LiveReport = { fetched_at: '2026-12-17T10:00:00Z', cp: [], github: null }

const respond = (url: string) =>
  new Response(
    JSON.stringify(url.includes('index') ? { repos: [], jobs: { queued: 0, running: 0, failed: 0 } } : url.includes('/v1/live') ? liveReport : status),
    { status: 200 },
  )

it('loads, fails, then refreshes the status page', async () => {
  const fetchMock = vi.fn().mockRejectedValue(new Error('down'))
  vi.stubGlobal('fetch', fetchMock)
  render(<StatusPage />)
  expect(screen.getByText(/Loading status/)).toBeTruthy()
  await waitFor(() => expect(screen.getByText(/The status report is not available right now/)).toBeTruthy())
  const before = fetchMock.mock.calls.length
  fetchMock.mockImplementation(async (url: string) => respond(String(url)))
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  await waitFor(() => expect(screen.getByText(/Version abc1234\./)).toBeTruthy())
  expect(fetchMock.mock.calls.length).toBeGreaterThan(before)
  expect(screen.getByText(/Updated \d+ seconds? ago/)).toBeTruthy()
})

it('renders one h1 then h2 sections, and notes a failed refresh', async () => {
  const fetchMock = vi.fn(async (url: string) => respond(String(url)))
  vi.stubGlobal('fetch', fetchMock)
  render(<StatusPage />)
  await waitFor(() => expect(screen.getByText(/Version abc1234/)).toBeTruthy())
  expect(screen.getAllByRole('heading', { level: 1 })).toHaveLength(1)
  expect(screen.getAllByRole('heading', { level: 2 }).map((h) => h.textContent)).toEqual([
    'Usage',
    'Live sources',
    'Tools',
    'Freshness',
    'Quality',
    'Speed',
    'Model providers',
    'Features',
  ])
  fetchMock.mockRejectedValue(new Error('down'))
  fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
  await waitFor(() => expect(screen.getByText(/The last refresh failed/)).toBeTruthy())
})

const full: ServiceStatus = {
  ...status,
  index: { repos: 29, last_indexed_at: new Date(Date.now() - 2 * 3_600_000).toISOString(), push_to_searchable_s: { p50: 12.3, p95: 30.1, n: 4 } },
  latency_ms: { first_token: { p50: 900, p95: 2100 }, total: { p50: 2500, p95: 6000 }, n: 40 },
  usage: { answers_24h: 12, answers_7d: 80, answers_total: 300 },
  tools: { calls_7d: 25, ok_7d: 24, success_rate_7d: 0.96, by_tool: [{ name: 'get_cp_profiles', calls: 10, ok: 9 }] },
  tool_eval: { run_at: new Date().toISOString(), git_sha: 'abc1234def', n: 20, tool_selection_accuracy: 0.9, live_fact_rate: 0.85, latency_p50_ms: 3000, latency_p95_ms: 7000 },
  webhooks: { enabled: true, last_received_at: new Date(Date.now() - 600_000).toISOString(), received_7d: 5 },
}

it('shows usage, tool calls with one row per tool, and the tool-use eval', () => {
  const { container } = render(
    <>
      <UsageSection status={full} />
      <ToolsSection status={full} />
      <QualitySection status={full} />
    </>,
  )
  const text = container.textContent ?? ''
  expect(text).toContain('300')
  expect(text).toContain('96%')
  expect(screen.getByText('get_cp_profiles')).toBeTruthy()
  expect(screen.getByText('9 of 10 ok')).toBeTruthy()
  expect(screen.getByText('90%')).toBeTruthy()
  expect(screen.getByText('85%')).toBeTruthy()
  expect(screen.getByRole('link', { name: /How these are measured/ }).getAttribute('href')).toMatch(/docs\/TESTING\.md$/)
})

it('shows not measured, never a crash, when the new status fields are missing', () => {
  const old: ServiceStatus = { ...status }
  render(
    <>
      <UsageSection status={old} />
      <ToolsSection status={old} />
      <FreshnessSection status={old} index={null} />
    </>,
  )
  expect(screen.getAllByText(NOT_MEASURED).length).toBeGreaterThan(6)
})

it('shows the webhook state', () => {
  render(<FreshnessSection status={full} index={null} />)
  expect(screen.getByText('GitHub webhook')).toBeTruthy()
  expect(screen.getByText('on')).toBeTruthy()
  expect(screen.getByText('10 min ago')).toBeTruthy()
})

describe('live sources and repositories', () => {
  const profile = { handle: 'h', fetched_at: '2026-12-17T10:00:00Z', rank: null }
  const live: LiveReport = {
    fetched_at: '2026-12-17T10:00:00Z',
    cp: [
      { ...profile, site: 'codeforces', label: 'Codeforces', url: 'https://codeforces.com/profile/h', ok: true, rating: 1150, max_rating: 1190, solved: null },
      { ...profile, site: 'codechef', label: 'CodeChef', url: 'https://www.codechef.com/users/h', ok: false, rating: null, max_rating: null, solved: null },
    ],
    github: { public_repos: 49, latest_push: { repo: 'llm-gateway', url: 'https://github.com/o/llm-gateway', pushed_at: new Date(Date.now() - 3 * 3_600_000).toISOString() } },
  }

  it('lists each source with its value, link and fetched time', () => {
    render(<LiveSection live={live} failed={false} />)
    expect(screen.getByRole('link', { name: /Codeforces/ }).getAttribute('href')).toBe('https://codeforces.com/profile/h')
    expect(screen.getByText('rating 1150, max 1190')).toBeTruthy()
    expect(screen.getByText('unavailable')).toBeTruthy()
    expect(screen.getAllByText(/Fetched at \d\d:\d\d/).length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: /llm-gateway, 3 h ago/ })).toBeTruthy()
  })

  it('says so when live data failed to load', () => {
    render(<LiveSection live={null} failed />)
    expect(screen.getByText('not available')).toBeTruthy()
  })

  it('lists every repo newest first with its state, and hides when there are none', () => {
    const repo = (name: string, at: string | null, state: IndexRepo['status'] = 'ok'): IndexRepo => ({ full_name: `o/${name}`, indexed_sha: at ? 'abcdef123456' : null, indexed_at: at, status: state })
    const { container } = render(<ReposSection repos={[repo('old', '2026-01-01T00:00:00Z'), repo('bad', null, 'failed'), repo('new', '2026-06-01T00:00:00Z')]} />)
    expect([...container.querySelectorAll('dt')].map((d) => d.textContent)).toEqual(['new', 'old', 'bad'])
    expect(screen.getByText('failed')).toBeTruthy()
    cleanup()
    const empty = render(<ReposSection repos={[]} />)
    expect(empty.container.textContent).toBe('')
  })

  it('shows five repos until asked for all, but never hides a failed one', () => {
    const repos = Array.from({ length: 8 }, (_, i): IndexRepo => ({ full_name: `o/r${i}`, indexed_sha: null, indexed_at: `2026-01-0${8 - i}T00:00:00Z`, status: i === 7 ? 'failed' : 'ok' }))
    const { container } = render(<ReposSection repos={repos} />)
    const names = () => [...container.querySelectorAll('dt')].map((d) => d.textContent)
    expect(names()).toEqual(['r0', 'r1', 'r2', 'r3', 'r4', 'r7'])
    fireEvent.click(screen.getByRole('button', { name: 'Show all 8' }))
    expect(names()).toHaveLength(8)
  })

  it('the glance strip shows dashes for nulls and numbers otherwise', () => {
    const { container, rerender } = render(<GlanceStrip status={status} />)
    expect([...container.querySelectorAll('dd')].map((d) => d.textContent)).toEqual(['—', '—', '—', '0.69'])
    rerender(<GlanceStrip status={full} />)
    expect([...container.querySelectorAll('dd')].map((d) => d.textContent)).toEqual(['29', '300', '12.3 s', '0.69'])
  })
})
