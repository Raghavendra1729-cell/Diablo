import { getLive } from '@/api/status'
import { LIVE_POLL_MS } from '@/lib/polling'
import { useFetched } from './useFetched'

export const useLive = () => useFetched(getLive, LIVE_POLL_MS)
