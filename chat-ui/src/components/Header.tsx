import { Link, NavLink } from 'react-router'
import { PanelRight } from 'lucide-react'
import { useReadiness, type Readiness } from '@/hooks/useReadiness'

const READINESS: Record<Readiness, { dot: string; label: string; ariaLabel: string }> = {
  online: {
    dot: 'bg-ok',
    label: 'Ready',
    ariaLabel: 'Diablo is ready',
  },
  starting: {
    dot: 'bg-warn',
    label: 'Starting',
    ariaLabel: 'Diablo is starting up, the first answer can take a minute',
  },
  unreachable: {
    dot: 'bg-danger',
    label: 'Offline',
    ariaLabel: 'Diablo cannot be reached right now',
  },
  checking: {
    dot: 'bg-muted',
    label: 'Checking',
    ariaLabel: 'Checking whether Diablo is up',
  },
}

const navLinkClass = ({ isActive }: { isActive: boolean }) =>
  `flex min-h-8 items-center rounded-full px-2.5 text-sm font-medium transition-colors sm:px-3 ${
    isActive ? 'bg-ink text-paper' : 'text-muted hover:text-ink'
  }`

export function Header({ onOpenPanel }: { onOpenPanel?: () => void }) {
  const { state } = useReadiness()
  const readiness = READINESS[state]

  return (
    <header className="shrink-0 h-14 bg-paper border-b border-line px-4 sm:px-6 z-20">
      <div className="h-full flex items-center justify-between gap-4">
        <div className="flex items-center gap-3 min-w-0">
          <span className="flex shrink-0 items-center gap-2 self-center text-lg font-bold tracking-[-0.03em] text-ink">
            <span className="size-3 rounded-[3px] bg-accent" aria-hidden="true" />
            Diablo
          </span>
          <span className="hidden sm:inline text-sm text-muted truncate">
            answers about Linga's work
          </span>
        </div>
        <div className="flex items-center gap-2 sm:gap-4 shrink-0">
          <nav className="flex items-center gap-0.5" aria-label="Pages">
            <NavLink to="/" end className={navLinkClass}>
              Chat
            </NavLink>
            <NavLink to="/status" className={navLinkClass}>
              Metrics
            </NavLink>
          </nav>
          {onOpenPanel && (
            <button
              type="button"
              onClick={onOpenPanel}
              aria-label="Open what Diablo can do and example questions"
              className="flex min-h-8 cursor-pointer items-center gap-1.5 rounded-full border border-line px-3 text-sm font-medium text-ink hover:border-accent lg:hidden"
            >
              <PanelRight className="hidden size-4 sm:block" aria-hidden="true" />
              Guide
            </button>
          )}
          <Link
            to="/status"
            aria-label={readiness.ariaLabel}
            className="flex min-h-8 items-center gap-2 rounded-full px-1 text-xs font-medium text-muted hover:text-ink md:border md:border-line md:px-3"
          >
            <span className={`size-2 rounded-full shrink-0 ${readiness.dot}`} aria-hidden="true" />
            <span className="hidden md:inline">{readiness.label}</span>
          </Link>
        </div>
      </div>
    </header>
  )
}
