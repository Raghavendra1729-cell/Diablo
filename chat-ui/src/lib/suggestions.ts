export interface Suggestion {
  text: string
  // What the answer is drawn from, so a visitor sees the range of what can be asked.
  from: string
  booking?: boolean
}

export const SUGGESTIONS: Suggestion[] = [
  { text: 'Where does Linga study, and what are his grades?', from: 'resume' },
  { text: 'Which of his projects use FastAPI?', from: 'repositories' },
  { text: 'How does his HTTP server limit how many requests it handles at once?', from: 'readme' },
  { text: 'What is his LeetCode rating?', from: 'notes' },
  { text: 'Book an interview with Linga', from: 'calendar', booking: true },
]

export function suggestionsFor({ booking, asked = [] }: { booking: boolean; asked?: string[] }): Suggestion[] {
  const seen = new Set(asked.map((q) => q.trim().toLowerCase()))
  return SUGGESTIONS.filter((s) => (booking || !s.booking) && !seen.has(s.text.toLowerCase()))
}
