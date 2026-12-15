import { useCallback, useEffect, useState } from 'react'

// `load` must be stable (a module-level function), or it refetches on every render.
export function useFetched<T>(load: (signal: AbortSignal) => Promise<T>, intervalMs?: number) {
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
    void run()
    const timer = intervalMs ? setInterval(() => void run(), intervalMs) : undefined
    return () => {
      controller.abort()
      clearInterval(timer)
    }
  }, [load, intervalMs, round])

  return { data, failed, loading, updatedAt, reload }
}
