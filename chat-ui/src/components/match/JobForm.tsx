import { MAX_JOB_CHARS } from '@/api/match'
import { fmtCount } from '@/lib/format'

interface Props {
  text: string
  running: boolean
  onText: (text: string) => void
  onExample: () => void
  onClear: () => void
  onCheck: () => void
}

export function JobForm({ text, running, onText, onExample, onClear, onCheck }: Props) {
  const length = text.trim().length
  const over = length - MAX_JOB_CHARS
  return (
    <form
      className="mt-8"
      onSubmit={(e) => {
        e.preventDefault()
        onCheck()
      }}
    >
      <div className="flex min-h-8 items-center justify-between gap-4">
        <label htmlFor="job" className="text-sm font-semibold text-ink">
          Job description
        </label>
        {!running && (
          <button
            type="button"
            onClick={text ? onClear : onExample}
            className="min-h-8 cursor-pointer rounded-control text-sm font-medium text-accent underline-offset-4 hover:underline"
          >
            {text ? 'Clear' : 'Use an example'}
          </button>
        )}
      </div>
      <textarea
        id="job"
        value={text}
        onChange={(e) => onText(e.target.value)}
        readOnly={running}
        rows={10}
        placeholder="Paste the text of a job post, or a list of the skills you are looking for"
        aria-describedby="job-length job-privacy"
        aria-invalid={over > 0 || undefined}
        className="mt-1.5 block w-full resize-y rounded-box border border-edge bg-surface px-4 py-3 text-base text-ink placeholder:text-muted read-only:text-muted aria-invalid:border-danger"
      />
      <div className="mt-2 flex flex-col gap-x-4 gap-y-3 sm:flex-row sm:items-center sm:justify-between">
        <p id="job-length" className={`text-sm tabular-nums ${over > 0 ? 'font-medium text-danger' : 'text-muted'}`}>
          {fmtCount(length)} of {fmtCount(MAX_JOB_CHARS)} characters
          <span role="status">{over > 0 && `, please shorten it by ${fmtCount(over)}`}</span>
        </p>
        <button
          type="submit"
          disabled={running || length === 0 || over > 0}
          className="min-h-11 shrink-0 cursor-pointer rounded-control bg-accent px-4 text-sm font-medium text-accent-ink disabled:cursor-not-allowed disabled:bg-sunken disabled:text-muted sm:min-h-10"
        >
          Check it against his work
        </button>
      </div>
      <p id="job-privacy" className="mt-3 max-w-[72ch] text-xs text-muted">
        The text goes through Linga's LLM gateway to a hosted model. Diablo does not save it. It keeps how long each step took and
        which files it found. Diablo is told to leave out age, religion, family and health.
      </p>
    </form>
  )
}
