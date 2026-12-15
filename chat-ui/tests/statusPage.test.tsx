// @vitest-environment jsdom
import { afterEach, expect, it, vi } from 'vitest'
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import StatusPage from '@/pages/StatusPage'
import { FeaturesSection, FreshnessSection, ProvidersSection, QualitySection } from '@/components/status/StatusSections'
import type { ServiceStatus } from '@/api/types'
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

const respond = (url: string) =>
  new Response(JSON.stringify(url.includes('index') ? { jobs: { queued: 0, running: 0, failed: 0 } } : status), { status: 200 })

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
