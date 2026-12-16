import { getIndexStatus } from '@/api/status'
import { STATUS_POLL_MS } from '@/lib/polling'
import { useFetched } from './useFetched'

export const useIndexStatus = () => useFetched(getIndexStatus, STATUS_POLL_MS)
