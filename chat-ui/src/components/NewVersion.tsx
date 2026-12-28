import { reloadPage } from '@/lib/page'

// Shown in place of a part whose file could not be loaded.
export function NewVersion() {
  return (
    <div role="status" className="flex flex-col items-start gap-3 text-sm">
      <p className="font-semibold text-ink">This part could not be loaded.</p>
      <p className="max-w-[60ch] text-muted">
        Either a new version of Diablo is out, or the server cannot be reached right now. Reload to try again. Your chat is kept.
      </p>
      <button type="button" onClick={reloadPage} className="min-h-9 cursor-pointer rounded-control bg-accent px-4 font-medium text-accent-ink">
        Reload
      </button>
    </div>
  )
}
