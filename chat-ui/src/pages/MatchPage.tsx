import { useEffect, useRef } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { JobForm } from '@/components/match/JobForm'
import { MatchProgress, STAGE_TEXT } from '@/components/match/MatchProgress'
import { MatchReport } from '@/components/match/MatchReport'
import { FailureNotice } from '@/components/notices/FailureNotice'
import { useDocumentTitle } from '@/hooks/useDocumentTitle'
import { useJobMatch } from '@/hooks/useJobMatch'
import { useReadiness } from '@/hooks/useReadiness'
import { EXAMPLE_JOB } from '@/lib/exampleJob'
import { headline } from '@/lib/jobMatch'
import { MATCH_TITLE } from '@/lib/titles'

export default function MatchPage() {
  useDocumentTitle(MATCH_TITLE)
  const { state } = useLocation()
  const navigate = useNavigate()
  const carried = (state as { text?: string } | null)?.text
  const { text, setText, result, failure, stage, check, cancel, clear } = useJobMatch(carried)
  const { booking } = useReadiness()
  const output = useRef<HTMLDivElement>(null)
  const running = stage !== null
  const wasRunning = useRef(false)

  // The text is in the box now. Left in the history entry, it would come back over later changes on a reload.
  useEffect(() => {
    if (carried) void navigate('/match', { replace: true })
  }, [carried, navigate])

  // The progress and the result come below the box, on a phone below the fold.
  useEffect(() => {
    if (running || wasRunning.current) output.current?.scrollIntoView()
    wasRunning.current = running
  }, [running])

  const announcement = stage ? STAGE_TEXT[stage] : (failure?.text ?? (result && (result.message ?? headline(result.points))))

  return (
    <main className="relative flex-1 overflow-y-auto motion-safe:scroll-smooth">
      <div className="mx-auto max-w-[768px] px-4 py-8 sm:px-6 sm:py-12">
        <h1 className="text-display font-bold tracking-[-0.04em] text-balance text-ink">
          Check a job description.
          <span className="block text-muted">Point by point, with links.</span>
        </h1>
        <p className="mt-4 max-w-[64ch] text-base text-pretty text-muted">
          Diablo takes up to 8 points out of the text, searches Linga's repositories and notes for each one, and throws away every claim
          that has no real source.
        </p>
        <JobForm
          text={text}
          running={running}
          onText={setText}
          onExample={() => setText(EXAMPLE_JOB)}
          onClear={clear}
          onCheck={() => void check()}
        />
        <div aria-live="polite" className="sr-only">
          {announcement}
        </div>
        <div ref={output} className="scroll-mt-6 pt-10 empty:hidden">
          {stage && <MatchProgress stage={stage} onCancel={cancel} />}
          {failure && <FailureNotice failure={failure} canRetry onRetry={() => void check()} />}
          {result && <MatchReport result={result} booking={booking} />}
        </div>
      </div>
    </main>
  )
}
