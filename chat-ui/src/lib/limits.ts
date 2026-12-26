// The gateway enforces both limits and never tells Diablo how big they are, so no text here names a number.
export const LIMITS_NOTE =
  'Each visitor can ask a limited number of questions a minute, and all visitors share one model budget a day. The LLM gateway counts both.'

export type LimitReason = 'visitor' | 'budget' | 'shared' | 'busy'

export interface Limit {
  reason: LimitReason
  // When the question can be sent again, in epoch ms. Null when the server did not say.
  until: number | null
}

export const LIMIT_TEXT: Record<LimitReason, { title: string; detail: string }> = {
  visitor: {
    title: 'You reached the limit for one visitor.',
    detail: 'Each visitor can ask a limited number of questions a minute, so that everyone gets a turn.',
  },
  budget: {
    title: "Today's model budget is used up.",
    detail: 'All visitors share one budget a day, and it starts again at midnight UTC.',
  },
  shared: {
    title: 'Too many questions are coming in at once.',
    detail: 'All visitors together reached the limit of the model gateway.',
  },
  busy: {
    title: 'The model is busy with other visitors.',
    detail: 'It did not start answering in time.',
  },
}

export function toLimit(reason: string | undefined, retryAfter: number | null, now: number): Limit {
  const known: Record<string, LimitReason> = {
    user_rate_limit_exceeded: 'visitor',
    budget_exceeded: 'budget',
    model_busy: 'busy',
  }
  return {
    reason: known[reason ?? ''] ?? 'shared',
    until: retryAfter === null ? null : now + Math.ceil(retryAfter) * 1000,
  }
}

export function fmtWait(seconds: number): string {
  if (seconds < 60) return `${seconds} s`
  const minutes = Math.floor(seconds / 60)
  if (minutes < 60) return `${minutes} min ${String(seconds % 60).padStart(2, '0')} s`
  return `${Math.floor(minutes / 60)} h ${minutes % 60} min`
}
