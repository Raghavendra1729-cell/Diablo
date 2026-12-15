import type { HistoryItem } from '@/api/types'
import type { ChatMessage } from '@/lib/chatMessage'

export type HistorySource = Pick<ChatMessage, 'role' | 'content'> &
  Partial<Pick<ChatMessage, 'state' | 'bookingDetails'>>

export function buildChatHistory(messages: HistorySource[]): HistoryItem[] {
  return messages
    .filter((m) => m.state === undefined || m.state === 'done')
    .map((m) => ({
      role: m.role,
      content: m.bookingDetails
        ? `${m.content}\n[Booking ID: ${m.bookingDetails.booking_id}]`
        : m.content,
    }))
    .slice(-20)
}
