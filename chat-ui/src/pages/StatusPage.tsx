import { useEffect, useState } from 'react'
import { FeaturesSection, FreshnessSection, ProvidersSection, QualitySection, SpeedSection } from '@/components/status/StatusSections'
import { useDocumentTitle } from '@/hooks/useDocumentTitle'
import { useIndexStatus } from '@/hooks/useIndexStatus'
import { useStatusReport } from '@/hooks/useStatusReport'
import { secondsAgo } from '@/lib/format'
import { STATUS_TITLE } from '@/lib/titles'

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
  const status = useStatusReport(30_000)
  const index = useIndexStatus()
  const refreshAll = () => {
    status.reload()
    index.reload()
  }
  const refresh = (
    <button type="button" onClick={refreshAll} className="cursor-pointer rounded-control py-1 text-accent hover:underline">
      Refresh
    </button>
  )
  const unavailable = !status.loading && !status.data

  return (
    <main className="flex-1 overflow-y-auto">
      <div className="max-w-[760px] mx-auto px-4 sm:px-6 py-8">
        <h1 className="text-xl font-semibold">Status</h1>
        <p className="text-sm text-muted mt-2">
          {status.loading && 'Loading status'}
          {unavailable && <>The status report is not available right now. {refresh}</>}
          {status.data && (
            <>
              Version {status.data.version}.{' '}
              {status.updatedAt !== null && <UpdatedAgo since={status.updatedAt} />}{status.failed && ' The last refresh failed.'} {refresh}
            </>
          )}
        </p>
        {status.data && (
          <>
            <FreshnessSection status={status.data} index={index.data} />
            <QualitySection status={status.data} />
            <SpeedSection status={status.data} />
            <ProvidersSection status={status.data} />
            <FeaturesSection status={status.data} />
          </>
        )}
      </div>
    </main>
  )
}
