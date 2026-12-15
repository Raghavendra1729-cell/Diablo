import { getIndexStatus } from '@/api/status'
import { useFetched } from './useFetched'

export const useIndexStatus = () => useFetched(getIndexStatus, 30_000)
