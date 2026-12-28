import { parseMatchResult, type MatchResult } from '@/lib/jobMatch'
import { StreamFailed } from './client'
import { frameData, postForEvents, toStreamError } from './stream'

// The server refuses a longer text (backend/src/schemas.py).
export const MAX_JOB_CHARS = 8000

export type MatchStage = 'reading' | 'searching' | 'checking'

export async function requestMatch(
  text: string,
  onStage: (stage: MatchStage) => void,
  signal: AbortSignal,
): Promise<MatchResult> {
  for await (const frame of postForEvents('/v1/match/stream', { text }, signal)) {
    if (frame.event === 'status') {
      const { stage } = frameData(frame)
      if (stage === 'reading' || stage === 'searching' || stage === 'checking') onStage(stage)
    }
    if (frame.event === 'error') throw new StreamFailed(toStreamError(frame))
    if (frame.event === 'done') return parseMatchResult(JSON.parse(frame.data))
  }
  throw new Error('The stream ended early.')
}
