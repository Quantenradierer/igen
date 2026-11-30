import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState, type ReactNode } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router'
import AssetPicker from '../components/AssetPicker'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import { announceJob as announce, useJob } from '../lib/hooks'
import { shortenTokens, splitPrompt } from '../lib/prompt'
import { isOpen, jobImageId, type Asset, type Job } from '../lib/types'
import type { CreateState } from './CreatePage'

const TABS = ['blend', 'describe', 'shorten', 'show'] as const
type Tab = (typeof TABS)[number]


function JobState({ job }: { job: Job }) {
  if (job.status === 'failed') {
    return (
      <p className="text-sm text-red-400">
        {job.error_title}
        {job.error_message && <span className="block text-xs text-muted">{job.error_message}</span>}
      </p>
    )
  }
  if (!isOpen(job)) return null
  return (
    <div className="text-sm text-muted" role="status">
      {job.status === 'queued' ? t.jobs.queued(job.queue_position) : job.mj_queued ? t.jobs.mjQueued : t.tools.working}
      <div className="mt-1 h-1 overflow-hidden rounded bg-bg" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}>
        <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(job.progress, 3)}%` }} />
      </div>
    </div>
  )
}

/** Hand a prompt suggestion to the create page, on top of the user's defaults. */
function useUsePrompt() {
  const navigate = useNavigate()
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  return (prompt: string) => {
    const { text, params } = splitPrompt(prompt)
    navigate('/profi', { state: { text, params: { ...settings.data?.defaults, ...params } } satisfies CreateState })
  }
}

function Options({ options }: { options: string[] }) {
  const use = useUsePrompt()
  return (
    <ol className="flex flex-col gap-2">
      {options.map((o, i) => (
        <li key={i} className="flex items-start gap-3 rounded-lg border border-line bg-bg p-2 text-sm">
          <span className="font-semibold text-accent">{i + 1}</span>
          <span className="flex-1 break-words">{o}</span>
          <button className="btn btn-sm shrink-0" onClick={() => use(o)}>{t.tools.use}</button>
        </li>
      ))}
    </ol>
  )
}

function Recent({ kind, current, render }: { kind: Job['kind']; current: number | null; render: (j: Job) => ReactNode }) {
  const { data } = useQuery({ queryKey: ['jobs', kind], queryFn: () => api.jobs(false, kind, 6) })
  const done = (data ?? []).filter((j) => j.id !== current && j.status === 'completed').slice(0, 5)
  if (!done.length) return null
  return (
    <div className="card flex flex-col gap-2">
      <span className="label">{t.tools.recent}</span>
      {done.map((j) => (
        <details key={j.id} className="rounded-lg border border-line p-2 text-sm">
          <summary className="cursor-pointer truncate text-muted">
            {new Date(j.created_at).toLocaleString('de-DE')} · {j.prompt_text || t.kinds[j.kind]}
          </summary>
          <div className="mt-2">{render(j)}</div>
        </details>
      ))}
    </div>
  )
}

function ImageLink({ job }: { job: Job }) {
  const id = jobImageId(job)
  if (job.status !== 'completed' || !id) return null
  return <Link className="btn self-start" to={`/bild/${id}`}>{t.tools.openImage}</Link>
}

// --- tools ------------------------------------------------------------------------

function BlendTool() {
  const [assets, setAssets] = useState<Asset[]>([])
  const [ar, setAr] = useState('')
  const [jobId, setJobId] = useState<number | null>(null)
  const job = useJob(jobId).data
  const onStarted = (j: Job) => { setJobId(j.id); announce() }
  const submit = useMutation({ mutationFn: () => api.blend(assets.map((a) => a.id), ar || undefined), onSuccess: onStarted })
  return (
    <div className="card flex flex-col gap-4">
      <p className="text-sm text-muted">{t.tools.blendHint}</p>
      <AssetPicker label={t.tools.blendImages} assets={assets} onChange={setAssets} max={5} />
      <label className="max-w-xs">
        <span className="label">{t.tools.dimensions}</span>
        <select className="input" value={ar} onChange={(e) => setAr(e.target.value)}>
          <option value="">{t.tools.dimensionsDefault}</option>
          {['2:3', '1:1', '3:2'].map((v) => <option key={v}>{v}</option>)}
        </select>
      </label>
      <button className="btn-primary self-start" disabled={assets.length < 2 || submit.isPending || (job && isOpen(job))} onClick={() => submit.mutate()}>
        {t.tools.blendSubmit}
      </button>
      {submit.error && <p className="text-sm text-red-400">{submit.error.message}</p>}
      {job && <JobState job={job} />}
      {job && <ImageLink job={job} />}
    </div>
  )
}

function DescribeResult({ job }: { job: Job }) {
  const qc = useQueryClient()
  const options = job.text_result?.options ?? []
  const [started, setStarted] = useState(0)
  const all = useMutation({
    mutationFn: () => Promise.all(options.map((o) => api.imagine({
      text: splitPrompt(o).text, prompt_original: o, prompt_translated: '', prompt_improved: '',
      params: splitPrompt(o).params, image_asset_ids: [], sref_asset_ids: [], oref_asset_id: null,
    }))),
    onSuccess: (jobs) => { setStarted(jobs.length); qc.invalidateQueries({ queryKey: ['jobs'] }); announce() },
  })
  return (
    <div className="flex flex-col gap-2">
      <Options options={options} />
      <div className="flex items-center gap-3">
        <button className="btn btn-sm" disabled={all.isPending || started > 0} onClick={() => confirm(t.tools.confirmAll(options.length)) && all.mutate()}>{t.tools.imagineAll}</button>
        {started > 0 && <span className="text-xs text-muted">{t.tools.started(started)}</span>}
        {all.error && <span className="text-xs text-red-400">{all.error.message}</span>}
      </div>
    </div>
  )
}

function DescribeTool() {
  const [assets, setAssets] = useState<Asset[]>([])
  const [jobId, setJobId] = useState<number | null>(null)
  const job = useJob(jobId).data
  const onStarted = (j: Job) => { setJobId(j.id); announce() }
  const submit = useMutation({ mutationFn: () => api.describe(assets[0].id), onSuccess: onStarted })
  const busy = submit.isPending || (job && isOpen(job))
  return (
    <>
      <div className="card flex flex-col gap-4">
        <p className="text-sm text-muted">{t.tools.describeHint}</p>
        <AssetPicker label={t.tools.describeImage} assets={assets} onChange={(a) => { setAssets(a); setJobId(null) }} max={1} />
        <button className="btn-primary self-start" disabled={!assets.length || busy} onClick={() => submit.mutate()}>
          {job?.status === 'completed' ? t.tools.describeAgain : t.tools.describeSubmit}
        </button>
        {submit.error && <p className="text-sm text-red-400">{submit.error.message}</p>}
        {job && <JobState job={job} />}
        {job?.status === 'completed' && <DescribeResult job={job} />}
      </div>
      <Recent kind="describe" current={jobId} render={(j) => <DescribeResult job={j} />} />
    </>
  )
}

function ShortenResult({ job }: { job: Job }) {
  const tokens = shortenTokens(job.text_result?.description ?? '')
  return (
    <div className="flex flex-col gap-3">
      {tokens.length > 0 && (
        <div>
          <span className="label">{t.tools.tokens}</span>
          <p className="text-sm">
            {tokens.map((tok, i) =>
              tok.kind === 'important' ? <b key={i} className="text-accent">{tok.text}</b>
                : tok.kind === 'dropped' ? <s key={i} className="text-muted">{tok.text}</s>
                  : <span key={i}>{tok.text}</span>,
            )}
          </p>
        </div>
      )}
      <Options options={job.text_result?.options ?? []} />
    </div>
  )
}

function ShortenTool() {
  const [text, setText] = useState('')
  const [jobId, setJobId] = useState<number | null>(null)
  const job = useJob(jobId).data
  const onStarted = (j: Job) => { setJobId(j.id); announce() }
  const submit = useMutation({ mutationFn: () => api.shorten(text), onSuccess: onStarted })
  return (
    <>
      <div className="card flex flex-col gap-4">
        <p className="text-sm text-muted">{t.tools.shortenHint}</p>
        <textarea
          className="input min-h-28"
          aria-label={t.create.prompt}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          value={text}
          placeholder={t.create.placeholder}
          onChange={(e) => setText(e.target.value)}
        />
        <button className="btn-primary self-start" disabled={!text.trim() || submit.isPending || (job && isOpen(job))} onClick={() => submit.mutate()}>
          {t.tools.shortenSubmit}
        </button>
        {submit.error && <p className="text-sm text-red-400">{submit.error.message}</p>}
        {job && <JobState job={job} />}
        {job?.status === 'completed' && <ShortenResult job={job} />}
      </div>
      <Recent kind="shorten" current={jobId} render={(j) => <ShortenResult job={j} />} />
    </>
  )
}

function ShowTool() {
  const [value, setValue] = useState('')
  const [jobId, setJobId] = useState<number | null>(null)
  const job = useJob(jobId).data
  const onStarted = (j: Job) => { setJobId(j.id); announce() }
  const submit = useMutation({ mutationFn: () => api.show({ mj_job_id: value }), onSuccess: onStarted })
  return (
    <form className="card flex flex-col gap-4" onSubmit={(e) => { e.preventDefault(); submit.mutate() }}>
      <p className="text-sm text-muted">{t.tools.showHint}</p>
      <input
        className="input"
        aria-label={t.tools.showPlaceholder}
        autoCapitalize="none"
        autoCorrect="off"
        spellCheck={false}
        value={value}
        placeholder={t.tools.showPlaceholder}
        onChange={(e) => setValue(e.target.value)}
      />
      <button className="btn-primary self-start" disabled={!value.trim() || submit.isPending || (job && isOpen(job))}>{t.tools.showSubmit}</button>
      {submit.error && <p className="text-sm text-red-400">{submit.error.message}</p>}
      {job && <JobState job={job} />}
      {job && <ImageLink job={job} />}
    </form>
  )
}

export default function ToolsPage() {
  const [search, setSearch] = useSearchParams()
  const tab = (TABS.find((x) => x === search.get('tab')) ?? 'blend') as Tab
  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <div className="grid grid-cols-4 gap-1" role="tablist">
        {TABS.map((x) => (
          <button
            key={x}
            role="tab"
            aria-selected={tab === x}
            className={`btn min-h-11 px-1 max-sm:text-[11px] ${tab === x ? 'border-accent text-accent' : ''}`}
            onClick={() => setSearch({ tab: x }, { replace: true })}
          >
            {t.tools[x]}
          </button>
        ))}
      </div>
      {tab === 'blend' && <BlendTool />}
      {tab === 'describe' && <DescribeTool />}
      {tab === 'shorten' && <ShortenTool />}
      {tab === 'show' && <ShowTool />}
    </div>
  )
}
