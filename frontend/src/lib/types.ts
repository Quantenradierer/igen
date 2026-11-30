export type Params = {
  version?: string
  ar?: string
  stylize?: number
  chaos?: number
  weird?: number
  quality?: string
  exp?: number
  seed?: number
  iw?: number
  sw?: number
  ow?: number
  style_raw?: boolean
  tile?: boolean
  draft?: boolean
  personalize?: boolean | string
  no?: string
  sref_codes?: string
  raw?: string
  mode?: 'fast' | 'turbo' | 'relax'
}

export type Me = { username: string; can_turbo: boolean }

export type UserSettings = {
  defaults: Params
  suffix: string
  translate_default: boolean
  improve_default: boolean
  can_turbo: boolean
}

export type Preset = { id: number; name: string; params: string }

export type Asset = { id: number; url: string; width: number | null; height: number | null; source: string }

export type JobStatus = 'queued' | 'submitting' | 'submitted' | 'running' | 'completed' | 'failed' | 'cancelled'

export type Job = {
  id: number
  kind: 'imagine' | 'blend' | 'describe' | 'shorten' | 'action' | 'info' | 'show' | 'personalize'
  status: JobStatus
  status_label: string
  progress: number
  mj_queued: boolean
  preview: string | null
  prompt_text: string
  prompt_final: string
  action_label: string
  parent_image_id: number | null
  image_ids: number[]
  text_result: TextResult | null
  error_title: string
  error_message: string
  queue_position: number | null
  created_at: string
  finished_at: string | null
}

export type TextResult = {
  kind: 'describe' | 'shorten' | 'info' | 'personalize' | 'show'
  title?: string
  description?: string
  options?: string[]
  image_url?: string | null
  image_id?: number
}

export type ImageItem = {
  id: number
  kind: 'grid' | 'single'
  url: string
  thumbnail: string
  quadrants: string[]
  width: number
  height: number
  prompt: string
  favorite: boolean
  job_id: number
  created_at: string
}

export type Action = {
  custom_id: string
  label: string
  group: 'pick' | 'vary' | 'upscale' | 'zoom' | 'pan' | 'other'
  remix: boolean
  needs_input: boolean
  needs_mask: boolean
  available: boolean
  used: boolean
}

export type LineageImage = { id: number; thumbnail: string; label: string }

export type ImageDetail = ImageItem & {
  actions: Action[]
  parent: LineageImage | null
  children: LineageImage[]
  prompt_original: string
  prompt_translated: string
  prompt_improved: string
  params: Params
  deleted: boolean
}

export type Page<T> = { items: T[]; count: number }

export type Preview = { prompt: string; errors: string[]; warnings: string[] }

export type Info = {
  text: string | null
  fetched_at: string | null
  refreshing: boolean
  personalize_text: string | null
  personalize_fetched_at: string | null
  personalize_refreshing: boolean
  active_jobs: number
  queued_jobs: number
}

export const OPEN_STATUSES: JobStatus[] = ['queued', 'submitting', 'submitted', 'running']
export const isOpen = (job: Job) => OPEN_STATUSES.includes(job.status)

/** The image a finished job produced (or refreshed, for /show). */
export const jobImageId = (job: Job): number | undefined => job.image_ids[0] ?? job.text_result?.image_id

export type Proposal = {
  prompt: string
  summary: string
  ar: string | null
  style_raw: boolean
  stylize: number | null
  chaos: number | null
  weird: number | null
  no: string | null
}

export type ChatSummary = { id: number; title: string; updated_at: string }

export type ChatMessage = {
  id: number
  role: 'user' | 'assistant' | 'result'
  text: string
  proposal: Proposal | null
  ideas: string[]
  job: Job | null
  created_at: string
}

export type ChatDetail = ChatSummary & { messages: ChatMessage[] }
