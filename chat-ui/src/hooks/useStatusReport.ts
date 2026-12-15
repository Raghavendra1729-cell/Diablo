import { getStatus } from '@/api/status'
import { useFetched } from './useFetched'

export const useStatusReport = (intervalMs?: number) => useFetched(getStatus, intervalMs)
