import { useQuery } from '@tanstack/react-query'
import { api } from './api'
import { isOpen } from './types'

/** Poll one job while it is open. */
export function useJob(id: number | null) {
  return useQuery({
    queryKey: ['job', id],
    queryFn: () => api.job(id!),
    enabled: id !== null,
    refetchInterval: (q) => (q.state.data && !isOpen(q.state.data) ? false : 2000),
  })
}

/** Tell the job tray that a job was started (it opens briefly). */
export function announceJob() {
  window.dispatchEvent(new Event('igen:job-started'))
}
