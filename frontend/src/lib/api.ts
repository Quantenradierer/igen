import { t } from '../i18n/de'
import type {
  Asset, ChatDetail, ChatMessage, ChatSummary, ImageDetail, ImageItem, Info, Job, Me, Page, Params, Preset, Preview, UserSettings,
} from './types'

export class ApiError extends Error {
  status: number
  constructor(status: number, message: string) {
    super(message)
    this.status = status
  }
}

function csrfToken(): string {
  return document.cookie.split('; ').find((c) => c.startsWith('csrftoken='))?.split('=')[1] ?? ''
}

async function ensureCsrf(): Promise<string> {
  let token = csrfToken()
  if (!token) {
    await fetch('/api/auth/csrf', { credentials: 'same-origin' }).catch(() => {
      throw new ApiError(0, t.common.network)
    })
    token = csrfToken()
  }
  return token
}

async function request<T>(method: string, url: string, body?: unknown): Promise<T> {
  const headers: Record<string, string> = {}
  let payload: BodyInit | undefined
  if (method !== 'GET') headers['X-CSRFToken'] = await ensureCsrf()
  if (body instanceof FormData) payload = body
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json'
    payload = JSON.stringify(body)
  }
  let res: Response
  try {
    res = await fetch(`/api${url}`, { method, headers, body: payload, credentials: 'same-origin' })
  } catch {
    // fetch only rejects on network failure; its messages are English and browser-specific.
    throw new ApiError(0, t.common.network)
  }
  if (!res.ok) {
    let message = `Fehler ${res.status}`
    try {
      const data = await res.json()
      if (typeof data.detail === 'string') message = data.detail
      else if (Array.isArray(data.detail)) message = data.detail.map((d: { msg: string }) => d.msg).join('; ')
    } catch {
      /* keep generic message */
    }
    // Django's default 404 text is English ("Not Found: No Image matches …").
    if (res.status === 404 && message.startsWith('Not Found')) message = t.common.notFound
    throw new ApiError(res.status, message)
  }
  return res.status === 204 ? (undefined as T) : res.json()
}

const get = <T>(url: string) => request<T>('GET', url)
const post = <T>(url: string, body: unknown = {}) => request<T>('POST', url, body)

export type ImageFilters = {
  search?: string
  favorite?: boolean
  kind?: string
  ar?: string
  version?: string
  trash?: boolean
  page?: number
}

function query(params: Record<string, unknown>): string {
  const q = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) if (v !== undefined && v !== '' && v !== false) q.set(k, String(v))
  const s = q.toString()
  return s ? `?${s}` : ''
}

export const api = {
  me: () => get<Me>('/auth/me'),
  login: (username: string, password: string) => post<Me>('/auth/login', { username, password }),
  logout: () => post('/auth/logout'),

  settings: () => get<UserSettings>('/settings'),
  saveSettings: (s: Omit<UserSettings, 'can_turbo'>) => request<UserSettings>('PUT', '/settings', s),
  presets: () => get<Preset[]>('/presets'),
  createPreset: (p: Omit<Preset, 'id'>) => post<Preset>('/presets', p),
  updatePreset: (p: Preset) => request<Preset>('PUT', `/presets/${p.id}`, p),
  deletePreset: (id: number) => request('DELETE', `/presets/${id}`),

  uploadAsset: (file: File) => {
    const form = new FormData()
    form.append('file', file)
    return post<Asset>('/assets', form)
  },
  assetFromUrl: (url: string) => post<Asset>('/assets/url', { url }),
  assetFromImage: (image_id: number, quadrant?: number) => post<Asset>('/assets/from-image', { image_id, quadrant }),
  assets: () => get<Asset[]>('/assets'),

  preview: (body: { text: string; params: Params; image_count: number; sref_count: number; oref: boolean }) =>
    post<Preview>('/prompt/preview', body),
  translate: (text: string) => post<{ text: string }>('/prompt/translate', { text }),
  improve: (text: string) => post<{ text: string }>('/prompt/improve', { text }),

  imagine: (body: {
    text: string
    prompt_original: string
    prompt_translated: string
    prompt_improved: string
    params: Params
    image_asset_ids: number[]
    sref_asset_ids: number[]
    oref_asset_id: number | null
  }) => post<Job>('/jobs/imagine', body),
  blend: (asset_ids: number[], ar?: string) => post<Job>('/jobs/blend', { asset_ids, ar }),
  describe: (asset_id: number) => post<Job>('/jobs/describe', { asset_id }),
  shorten: (text: string) => post<Job>('/jobs/shorten', { text }),
  show: (body: { mj_job_id?: string; image_id?: number }) => post<Job>('/jobs/show', body),
  jobs: (active = false, kind?: Job['kind'], limit?: number) => get<Job[]>(`/jobs${query({ active, kind, limit })}`),
  job: (id: number) => get<Job>(`/jobs/${id}`),
  cancelJob: (id: number) => post<Job>(`/jobs/${id}/cancel`),
  retryJob: (id: number) => post<Job>(`/jobs/${id}/retry`),
  dismissJob: (id: number) => post<Job>(`/jobs/${id}/dismiss`),

  images: (f: ImageFilters) => get<Page<ImageItem>>(`/images${query(f)}`),
  image: (id: number) => get<ImageDetail>(`/images/${id}`),
  setFavorite: (id: number, favorite: boolean) => request<ImageDetail>('PATCH', `/images/${id}`, { favorite }),
  trash: (id: number) => request('DELETE', `/images/${id}`),
  restore: (id: number) => post<ImageDetail>(`/images/${id}/restore`),
  deleteForever: (id: number) => request('DELETE', `/images/${id}/permanent`),
  emptyTrash: () => post<{ deleted: number }>('/trash/empty'),
  action: (id: number, custom_id: string, remix_prompt?: string | null, mask?: string) =>
    post<Job>(`/images/${id}/actions`, { custom_id, remix_prompt, mask }),

  chats: () => get<ChatSummary[]>('/chats'),
  createChat: () => post<ChatSummary>('/chats'),
  chat: (id: number) => get<ChatDetail>(`/chats/${id}`),
  deleteChat: (id: number) => request('DELETE', `/chats/${id}`),
  sendChat: (id: number, text: string) => post<ChatMessage[]>(`/chats/${id}/messages`, { text }),
  createFromProposal: (chatId: number, messageId: number) => post<ChatMessage>(`/chats/${chatId}/messages/${messageId}/create`),
  chatAction: (chatId: number, image_id: number, custom_id: string) => post<ChatMessage>(`/chats/${chatId}/actions`, { image_id, custom_id }),

  info: () => get<Info>('/info'),
  refreshInfo: () => post<Info>('/info/refresh'),
  refreshPersonalize: () => post<Info>('/info/personalize'),
}
