import { useCallback, useEffect, useRef, useState } from 'react'
import { getSlots } from '@/api/calendar'
import { ApiError, isAbort } from '@/api/client'

export function useCalendar(initialSlots: string[] = []) {
  const [slots, setSlots] = useState<string[]>(initialSlots)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const controllerRef = useRef<AbortController | null>(null)

  useEffect(() => () => controllerRef.current?.abort(), [])

  const fetchSlots = useCallback(async (date: string) => {
    controllerRef.current?.abort()
    setSlots([])
    setError('')
    if (!date) {
      setLoading(false)
      return
    }
    const controller = new AbortController()
    controllerRef.current = controller
    setLoading(true)
    try {
      const result = await getSlots(date, controller.signal)
      if (!controller.signal.aborted) setSlots(result)
    } catch (err) {
      if (isAbort(err)) return
      setError(err instanceof ApiError ? err.message : 'Failed to fetch slots.')
    } finally {
      if (controllerRef.current === controller) setLoading(false)
    }
  }, [])

  return { slots, loading, error, fetchSlots }
}
