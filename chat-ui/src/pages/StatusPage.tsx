import { useEffect, useState } from 'react'
import { ExternalLink } from '@/components/ExternalLink'
import { AnswersSection } from '@/components/status/AnswersSection'
import { FreshnessSection } from '@/components/status/FreshnessSection'
import { Headline } from '@/components/status/Headline'
import { HowItFits } from '@/components/status/HowItFits'
import { LiveSection } from '@/components/status/LiveSection'
import { ProvidersSection } from '@/components/status/ProvidersSection'
import { SearchSection } from '@/components/status/SearchSection'
import { SpeedSection } from '@/components/status/SpeedSection'
import { ToolsSection } from '@/components/status/ToolsSection'
import { UsageSection } from '@/components/status/UsageSection'
import { useDocumentTitle } from '@/hooks/useDocumentTitle'
import { useIndexStatus } from '@/hooks/useIndexStatus'
import { useLive } from '@/hooks/useLive'
import { useStatusReport } from '@/hooks/useStatusReport'
import { secondsAgo } from '@/lib/format'
import { STATUS_POLL_MS } from '@/lib/polling'
import { STATUS_TITLE } from '@/lib/titles'
import { safeUrl } from '@/lib/urls'

function UpdatedAgo({ since }: { since: number }) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [])
  return <>Updated {secondsAgo(since, now)}.</>
}

export default function StatusPage() {
  useDocumentTitle(STATUS_TITLE)
  const status = useStatusReport(STATUS_POLL_MS)
  const index = useIndexStatus()
  const live = useLive()
  const refreshAll = () => {
    status.reload()
    index.reload()
    live.reload()
  }
  // Stays hidden until the server is given an address (LIVE_METRICS_URL).
  const dashboard = safeUrl(status.data?.features.live_metrics_url ?? '')

  return (
    <main className="relative flex-1 overflow-y-auto">
      <div className="mx-auto max-w-[960px] px-4 py-8 sm:px-6 sm:py-12">
        <h1 className="text-display font-bold tracking-[-0.04em] text-balance text-ink">
          How Diablo is doing.
          <span className="block text-muted">Refreshed every minute.</span>
        </h1>
        <p className="mt-4 max-w-[72ch] text-base text-pretty text-muted">Diablo is a chat and voice agent that answers questions about Linga's work, with sources.</p>
        <p className="mt-2 flex min-h-8 flex-wrap items-center gap-x-4 text-sm text-muted">
          {status.loading && <span>Loading the numbers</span>}
          {!status.loading && !status.data && <span className="font-medium text-danger">The numbers cannot be read right now.</span>}
          {status.data && (
            <span>
              {status.updatedAt !== null && <UpdatedAgo since={status.updatedAt} />}
              {status.failed && ' The last refresh failed.'}
            </span>
          )}
          {!status.loading && (
            <button type="button" onClick={refreshAll} className="min-h-8 cursor-pointer rounded-control font-medium text-accent hover:underline">
              Refresh
            </button>
          )}
          {dashboard && <ExternalLink href={dashboard}>Live metrics</ExternalLink>}
        </p>
        <Headline status={status.data} />
        <HowItFits status={status.data} />
        {status.data && (
          <>
            <AnswersSection status={status.data} />
            <SpeedSection status={status.data} />
            <UsageSection status={status.data} />
            <ToolsSection status={status.data} />
            <SearchSection status={status.data} />
            <FreshnessSection status={status.data} index={index.data} />
            <ProvidersSection status={status.data} />
          </>
        )}
        <LiveSection live={live.data} failed={live.failed} />
      </div>
    </main>
  )
}
