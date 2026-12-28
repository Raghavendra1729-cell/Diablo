import { useCallback, useEffect, useRef, useState } from 'react'
import { isAbort } from '@/api/client'
import { requestMatch, type MatchStage } from '@/api/match'
import { requestFailure, type Failure } from '@/lib/failures'
import type { MatchResult } from '@/lib/jobMatch'
import { loadMatch, saveMatch } from '@/lib/matchStorage'
import { recheckReadiness } from './useReadiness'

// `carried` is a text that came along from the chat. It takes the place of the saved one.
export function useJobMatch(carried?: string) {
  const [saved] = useState(() => (carried ? { text: carried, result: null } : loadMatch()))
  const [text, setText] = useState(saved.text)
  const [result, setResult] = useState<MatchResult | null>(saved.result)
  const [failure, setFailure] = useState<Failure | null>(null)
  // Null while nothing is being checked.
  const [stage, setStage] = useState<MatchStage | null>(null)
  const running = useRef<AbortController | null>(null)

  useEffect(() => saveMatch({ text, result }), [text, result])

  useEffect(() => () => running.current?.abort(), [])

  const check = useCallback(async () => {
    if (running.current) return
    const controller = new AbortController()
    running.current = controller
    setStage('reading')
    setResult(null)
    setFailure(null)
    try {
      setResult(await requestMatch(text.trim(), setStage, controller.signal))
    } catch (err) {
      if (!isAbort(err)) {
        setFailure(requestFailure(err))
        recheckReadiness()
      }
    } finally {
      running.current = null
      setStage(null)
    }
  }, [text])

  const cancel = useCallback(() => running.current?.abort(), [])

  const clear = useCallback(() => {
    setText('')
    setResult(null)
    setFailure(null)
  }, [])

  return { text, setText, result, failure, stage, check, cancel, clear }
}
