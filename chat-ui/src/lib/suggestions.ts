export interface Suggestion {
  text: string
  booking?: boolean
  // Opens this page. The others are sent into the chat as a question.
  to?: string
}

export const BOOK_A_CALL = "I'd like to book a call with him"

// In the order a recruiter tends to ask. Phones show the first three.
export const SUGGESTIONS: Suggestion[] = [
  { text: 'Who is he and what has he built?' },
  { text: 'Check a job description against his work', to: '/match' },
  { text: 'Explain how his llm-gateway project works' },
  { text: 'What is he building right now?' },
  { text: 'What are his current competitive programming ratings?' },
  { text: BOOK_A_CALL, booking: true },
]

export function suggestionsFor({ booking, asked = [] }: { booking: boolean; asked?: string[] }): Suggestion[] {
  const seen = new Set(asked.map((q) => q.trim().toLowerCase()))
  return SUGGESTIONS.filter((s) => (booking || !s.booking) && !seen.has(s.text.toLowerCase()))
}
