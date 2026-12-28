import { useEffect, useState } from 'react'
import { getReady } from '@/api/status'

export type Readiness = 'checking' | 'starting' | 'online' | 'unreachable'

export interface ReadinessState {
  state: Readiness
  // Known only once /ready has answered; until then nothing booking-related is offered.
  booking: boolean
}

const RECHECK = 'diablo.recheck'

// For a request that could not reach the server: the header should not say "Ready" until the next check.
export const recheckReadiness = () => window.dispatchEvent(new Event(RECHECK))

export function useReadiness(): ReadinessState {
  const [value, setValue] = useState<ReadinessState>({ state: 'checking', booking: false })

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>

    const check = async () => {
      const report = await getReady(controller.signal).catch(() => null)
      if (controller.signal.aborted) return
      setValue((prev) =>
        report
          ? { state: report.ready ? 'online' : 'starting', booking: report.booking }
          : { state: 'unreachable', booking: prev.booking },
      )
      clearTimeout(timer)
      timer = setTimeout(() => void check(), report?.ready ? 60_000 : 5_000)
    }
    void check()

    const recheck = () => void check()
    const events = ['online', 'offline', RECHECK]
    events.forEach((name) => window.addEventListener(name, recheck))

    return () => {
      controller.abort()
      clearTimeout(timer)
      events.forEach((name) => window.removeEventListener(name, recheck))
    }
  }, [])

  return value
}
