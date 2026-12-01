import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import { isOpen, jobImageId, type Job } from '../lib/types'

export function useActiveJobs() {
  const qc = useQueryClient()
  const seen = useRef(new Set<number>())
  const query = useQuery({
    queryKey: ['jobs', 'active'],
    queryFn: () => api.jobs(true),
    refetchInterval: (q) => (q.state.data?.some(isOpen) ? 2500 : 20_000),
    staleTime: 0,
  })
  // When a job finishes, refresh the gallery and the parent image (new children / button states).
  useEffect(() => {
    for (const job of query.data ?? []) {
      if (!isOpen(job) && !seen.current.has(job.id)) {
        seen.current.add(job.id)
        qc.invalidateQueries({ queryKey: ['images'] })
        if (job.parent_image_id) qc.invalidateQueries({ queryKey: ['image', job.parent_image_id] })
        const imageId = jobImageId(job)
        if (imageId) qc.invalidateQueries({ queryKey: ['image', imageId] })
        if (job.kind === 'info' || job.kind === 'personalize') qc.invalidateQueries({ queryKey: ['info'] })
        if (job.kind === 'describe' || job.kind === 'shorten') qc.invalidateQueries({ queryKey: ['jobs', job.kind] })
      }
    }
  }, [query.data, qc])
  return query
}

function JobRow({ job }: { job: Job }) {
  const qc = useQueryClient()
  const cancel = useMutation({ mutationFn: () => api.cancelJob(job.id), onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }) })
  const retry = useMutation({ mutationFn: () => api.retryJob(job.id), onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }) })
  const dismiss = useMutation({ mutationFn: () => api.dismissJob(job.id), onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }) })
  const title = job.action_label || job.prompt_text || t.kinds[job.kind]
  const imageId = jobImageId(job)
  const toolTab = job.kind === 'describe' || job.kind === 'shorten' ? job.kind : null
  const status =
    job.status === 'queued' ? t.jobs.queued(job.queue_position) : job.mj_queued ? t.jobs.mjQueued : job.status_label

  return (
    <div className="flex gap-3 rounded-lg border border-line bg-panel p-2">
      <div className="h-14 w-14 shrink-0 overflow-hidden rounded bg-bg">
        {job.preview && <img src={job.preview} alt="" className="h-full w-full object-cover" />}
      </div>
      <div className="min-w-0 flex-1 text-xs">
        <div className="truncate font-medium">{title}</div>
        <div className={job.status === 'failed' ? 'text-red-400' : 'text-muted'}>
          {job.status === 'failed' ? job.error_title : status}
          {job.status === 'running' && ` · ${job.progress}%`}
        </div>
        {job.status === 'failed' && job.error_message && (
          <div className="line-clamp-2 text-muted" title={job.error_message}>{job.error_message}</div>
        )}
        {isOpen(job) && (
          <div
            className="mt-1 h-1 overflow-hidden rounded bg-bg"
            role="progressbar"
            aria-label={title}
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={job.progress}
          >
            <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(job.progress, 3)}%` }} />
          </div>
        )}
        <div className="mt-1 flex flex-wrap gap-2">
          {job.status === 'queued' && <button className="btn btn-sm" disabled={cancel.isPending} onClick={() => cancel.mutate()}>{t.jobs.cancel}</button>}
          {job.status === 'failed' && <button className="btn btn-sm" disabled={retry.isPending || dismiss.isPending} onClick={() => retry.mutate()}>{t.jobs.retry}</button>}
          {job.status === 'failed' && <button className="btn btn-sm" disabled={retry.isPending || dismiss.isPending} onClick={() => dismiss.mutate()}>{t.jobs.dismiss}</button>}
          {job.status === 'completed' && imageId && <Link className="btn btn-sm text-accent" to={`/bild/${imageId}`}>{t.jobs.open}</Link>}
          {job.status === 'completed' && toolTab && <Link className="btn btn-sm text-accent" to={`/werkzeuge?tab=${toolTab}`}>{t.jobs.open}</Link>}
        </div>
      </div>
    </div>
  )
}

export default function ActiveJobs({ compact = false }: { compact?: boolean }) {
  const { data = [] } = useActiveJobs()
  const [expanded, setExpanded] = useState(false)
  const userOpened = useRef(false)
  const open = data.filter(isOpen)
  const failedCount = data.filter((j) => j.status === 'failed').length

  // Pages fire this after starting a job: show the tray briefly so the start is visible.
  useEffect(() => {
    if (!compact) return
    let timer: ReturnType<typeof setTimeout>
    const onStart = () => {
      if (userOpened.current) return // the user opened it: leave it alone
      setExpanded(true)
      clearTimeout(timer)
      timer = setTimeout(() => setExpanded(false), 4000)
    }
    window.addEventListener('igen:job-started', onStart)
    return () => {
      window.removeEventListener('igen:job-started', onStart)
      clearTimeout(timer)
    }
  }, [compact])

  if (compact) {
    if (!data.length) return null
    return (
      <div className="border-t border-line bg-bg/95 px-3 backdrop-blur">
        <button className="flex min-h-11 w-full items-center justify-between text-sm" aria-expanded={expanded} onClick={() => { userOpened.current = !expanded; setExpanded(!expanded) }}>
          <span>
            {t.jobs.title}: {open.length ? t.jobs.active(open.length) : failedCount ? '' : t.jobs.done}
            {open[0]?.status === 'running' && ` · ${open[0].progress}%`}
            {/* A failure must not read as "fertig". */}
            {failedCount > 0 && <span className="text-red-400">{open.length ? ' · ' : ''}{t.jobs.failed(failedCount)}</span>}
          </span>
          <span aria-hidden="true">{expanded ? '▾' : '▴'}</span>
        </button>
        {expanded && <div className="mb-2 flex max-h-[50dvh] flex-col gap-2 overflow-y-auto">{data.map((j) => <JobRow key={j.id} job={j} />)}</div>}
      </div>
    )
  }

  return (
    <div>
      <h2 className="label">{t.jobs.title}</h2>
      <div className="flex flex-col gap-2">
        {data.length ? data.map((j) => <JobRow key={j.id} job={j} />) : <p className="text-sm text-muted">{t.jobs.none}</p>}
      </div>
    </div>
  )
}
