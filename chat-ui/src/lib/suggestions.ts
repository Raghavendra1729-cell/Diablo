export interface Suggestion {
  text: string
  booking?: boolean
}

// In the order a recruiter tends to ask. Phones show the first three.
export const SUGGESTIONS: Suggestion[] = [
  { text: 'Who is he and what has he built?' },
  { text: 'Explain how his llm-gateway project works' },
  { text: 'What is he building right now?' },
  { text: 'What are his current competitive programming ratings?' },
  { text: "I'd like to book a call with him", booking: true },
]

export function suggestionsFor({ booking, asked = [] }: { booking: boolean; asked?: string[] }): Suggestion[] {
  const seen = new Set(asked.map((q) => q.trim().toLowerCase()))
  return SUGGESTIONS.filter((s) => (booking || !s.booking) && !seen.has(s.text.toLowerCase()))
}
