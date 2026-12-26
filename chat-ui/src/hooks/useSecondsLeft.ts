import { useEffect, useState } from 'react'

const secondsTo = (until: number | null) => (until === null ? 0 : Math.max(0, Math.ceil((until - Date.now()) / 1000)))

// Counts down to a moment and stops at 0. It reads the clock each time, so a tab that slept is right again at once.
export function useSecondsLeft(until: number | null): number {
  const [left, setLeft] = useState(() => secondsTo(until))

  useEffect(() => {
    if (secondsTo(until) === 0) return
    const timer = setInterval(() => {
      const now = secondsTo(until)
      setLeft(now)
      if (now === 0) clearInterval(timer)
    }, 1000)
    return () => clearInterval(timer)
  }, [until])

  return left
}
