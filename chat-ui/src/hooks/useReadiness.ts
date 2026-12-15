import { useEffect, useState } from 'react'
import { getReady } from '@/api/status'

export type Readiness = 'checking' | 'starting' | 'online'

export function useReadiness(): Readiness {
  const [state, setState] = useState<Readiness>('checking')

  useEffect(() => {
    const controller = new AbortController()
    let timer: ReturnType<typeof setTimeout>

    const check = async () => {
      const ready = await getReady(controller.signal).catch(() => false)
      if (controller.signal.aborted) return
      setState(ready ? 'online' : 'starting')
      timer = setTimeout(() => void check(), ready ? 60_000 : 5_000)
    }
    void check()

    return () => {
      controller.abort()
      clearTimeout(timer)
    }
  }, [])

  return state
}
