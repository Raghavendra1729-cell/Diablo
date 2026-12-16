export interface Suggestion {
  text: string
  booking?: boolean
}

export const SUGGESTIONS: Suggestion[] = [
  { text: 'What are his current competitive programming ratings?' },
  { text: 'What problems has he solved recently?' },
  { text: 'What is he building right now?' },
  { text: 'Explain how his llm-gateway project works' },
  { text: "I'd like to book a call with him", booking: true },
]

export function suggestionsFor({ booking, asked = [] }: { booking: boolean; asked?: string[] }): Suggestion[] {
  const seen = new Set(asked.map((q) => q.trim().toLowerCase()))
  return SUGGESTIONS.filter((s) => (booking || !s.booking) && !seen.has(s.text.toLowerCase()))
}
