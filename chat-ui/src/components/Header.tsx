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
  `text-sm py-2 rounded-control ${
    isActive
      ? 'text-ink underline decoration-2 underline-offset-[6px] decoration-accent'
      : 'text-muted hover:text-ink'
  }`

export function Header({ onOpenPanel }: { onOpenPanel?: () => void }) {
  const { state } = useReadiness()
  const readiness = READINESS[state]

  return (
    <header className="shrink-0 h-14 bg-paper border-b border-line px-4 sm:px-6 z-20">
      <div className="h-full flex items-center justify-between gap-4">
        <div className="flex items-baseline gap-3 min-w-0">
          <span className="text-base font-semibold text-ink shrink-0">Diablo</span>
          <span className="hidden sm:inline text-sm text-muted truncate">
            answers about Linga's work
          </span>
        </div>
        <div className="flex items-center gap-4 sm:gap-6 shrink-0">
          <nav className="flex items-center gap-4" aria-label="Pages">
            <NavLink to="/" end className={navLinkClass}>
              Chat
            </NavLink>
            <NavLink to="/status" className={navLinkClass}>
              Status
            </NavLink>
          </nav>
          {onOpenPanel && (
            <button
              type="button"
              onClick={onOpenPanel}
              aria-label="Open what Diablo can do and example questions"
              className="flex min-h-9 cursor-pointer items-center gap-1.5 rounded-control border border-line px-2.5 text-sm text-ink hover:border-accent lg:hidden"
            >
              <PanelRight className="size-4" aria-hidden="true" />
              Guide
            </button>
          )}
          <Link
            to="/status"
            aria-label={readiness.ariaLabel}
            className="flex items-center gap-2 py-2 px-1 text-xs text-muted hover:text-ink rounded-control"
          >
            <span className={`size-2 rounded-full shrink-0 ${readiness.dot}`} aria-hidden="true" />
            <span className="hidden md:inline">{readiness.label}</span>
          </Link>
        </div>
      </div>
    </header>
  )
}
