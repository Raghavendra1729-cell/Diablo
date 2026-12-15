import { useEffect, useState } from 'react'
import { getReady } from '@/api/status'

export type Readiness = 'checking' | 'starting' | 'online' | 'unreachable'

export interface ReadinessState {
  state: Readiness
  // Known only once /ready has answered; until then nothing booking-related is offered.
  booking: boolean
}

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
      timer = setTimeout(() => void check(), report?.ready ? 60_000 : 5_000)
    }
    void check()

    const recheck = () => {
      clearTimeout(timer)
      void check()
    }
    window.addEventListener('online', recheck)
    window.addEventListener('offline', recheck)

    return () => {
      controller.abort()
      clearTimeout(timer)
      window.removeEventListener('online', recheck)
      window.removeEventListener('offline', recheck)
    }
  }, [])

  return value
}
