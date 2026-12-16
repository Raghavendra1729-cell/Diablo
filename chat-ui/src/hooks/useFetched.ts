import { useCallback, useEffect, useState } from 'react'
import { MIN_POLL_MS } from '@/lib/polling'

// While the tab is hidden the timer skips its refresh, and one refresh runs when the tab is shown again.
// `load` must be stable (a module-level function), or it refetches on every render.
export function useFetched<T>(load: (signal: AbortSignal) => Promise<T>, requestedMs?: number) {
  const intervalMs = requestedMs ? Math.max(requestedMs, MIN_POLL_MS) : undefined
  const [data, setData] = useState<T | null>(null)
  const [failed, setFailed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [updatedAt, setUpdatedAt] = useState<number | null>(null)
  const [round, setRound] = useState(0)
  const reload = useCallback(() => setRound((n) => n + 1), [])

  useEffect(() => {
    const controller = new AbortController()
    const run = () =>
      load(controller.signal)
        .then((value) => {
          if (controller.signal.aborted) return
          setData(value)
          setFailed(false)
          setUpdatedAt(Date.now())
        })
        .catch(() => {
          if (!controller.signal.aborted) setFailed(true)
        })
        .finally(() => {
          if (!controller.signal.aborted) setLoading(false)
        })
    let skipped = false
    const tick = () => {
      if (document.hidden) skipped = true
      else void run()
    }
    const onVisible = () => {
      if (!document.hidden && skipped) {
        skipped = false
        void run()
      }
    }
    void run()
    const timer = intervalMs ? setInterval(tick, intervalMs) : undefined
    if (intervalMs) document.addEventListener('visibilitychange', onVisible)
    return () => {
      controller.abort()
      clearInterval(timer)
      document.removeEventListener('visibilitychange', onVisible)
    }
  }, [load, intervalMs, round])

  return { data, failed, loading, updatedAt, reload }
}
