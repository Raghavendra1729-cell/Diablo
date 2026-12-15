import { Component, type ReactNode } from 'react'

export class ErrorBoundary extends Component<{ children: ReactNode }, { failed: boolean }> {
  state = { failed: false }

  static getDerivedStateFromError() {
    return { failed: true }
  }

  componentDidCatch(error: Error) {
    console.error('ErrorBoundary caught an error', error)
  }

  render() {
    if (!this.state.failed) return this.props.children
    return (
      <main className="h-full flex items-center justify-center p-6">
        <div className="max-w-md p-6 rounded-box bg-surface border border-line">
          <h1 className="text-xl font-semibold">The page hit an unexpected error.</h1>
          <p className="mt-2 text-sm">Reload and try again.</p>
          <button
            type="button"
            onClick={() => window.location.reload()}
            className="mt-4 px-4 py-2 rounded-control text-sm font-semibold bg-accent text-accent-ink"
          >
            Reload
          </button>
        </div>
      </main>
    )
  }
}
