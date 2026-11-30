import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useLayoutEffect, useRef, useState } from 'react'
import { Link, NavLink, useNavigate, useSearchParams } from 'react-router'
import Icon from '../components/Icon'
import { t } from '../i18n/de'
import { api, ApiError } from '../lib/api'
import { announceJob, useJob } from '../lib/hooks'
import { isOpen, jobImageId, type Action, type ChatDetail, type ChatMessage, type ChatSummary, type Job, type Proposal } from '../lib/types'
import type { CreateState } from './CreatePage'

/** Same limit as the backend (chat_api.MAX_MESSAGE). */
const MAX_MESSAGE = 2000
/** Unsent text survives navigation and the PWA being closed (per device). */
const DRAFT_KEY = 'igen:chat-draft'

function loadDraft(): string {
  try {
    return localStorage.getItem(DRAFT_KEY) ?? ''
  } catch {
    return ''
  }
}

function saveDraft(text: string) {
  try {
    if (text) localStorage.setItem(DRAFT_KEY, text)
    else localStorage.removeItem(DRAFT_KEY)
  } catch {
    /* private mode etc.: the draft just isn't kept */
  }
}

/** "Einfach | Profi" switch shown on top of both create pages. */
export function ModeSwitch() {
  const cls = ({ isActive }: { isActive: boolean }) =>
    `flex-1 rounded-md px-4 py-2 text-center text-sm ${isActive ? 'bg-accent font-semibold text-black' : 'text-muted hover:text-white'}`
  return (
    <nav aria-label={`${t.chat.simple} / ${t.chat.pro}`} className="flex rounded-lg border border-line bg-panel p-1 sm:w-64">
      <NavLink to="/" end className={cls}>{t.chat.simple}</NavLink>
      <NavLink to="/profi" className={cls}>{t.chat.pro}</NavLink>
    </nav>
  )
}

/** Append messages to the cached chat (server returns only the new ones). */
function useAppend(chatId: number | null) {
  const qc = useQueryClient()
  return (messages: ChatMessage[], id = chatId) => {
    qc.setQueryData<ChatDetail>(['chat', id], (old) => {
      if (!old) return old
      const ids = new Set(messages.map((m) => m.id))
      return { ...old, messages: [...old.messages.filter((m) => !ids.has(m.id)), ...messages] }
    })
    qc.invalidateQueries({ queryKey: ['chats'] })
  }
}

const failed = (job: Job) => job.status === 'failed' || job.status === 'cancelled'

// --- results ----------------------------------------------------------------------

function ChatImage({ chatId, imageId }: { chatId: number; imageId: number }) {
  const { data: image } = useQuery({ queryKey: ['image', imageId], queryFn: () => api.image(imageId) })
  const append = useAppend(chatId)
  const [started, setStarted] = useState('')
  const run = useMutation({
    mutationFn: (a: Action) => api.chatAction(chatId, imageId, a.custom_id),
    onSuccess: (msg, a) => { append([msg]); setStarted(t.chat.actionLabel(a.label)); announceJob() },
  })
  if (!image) return <div className="aspect-square w-full max-w-md animate-pulse rounded-lg bg-bg" />

  const ofKind = (kind: string) => image.actions.filter((a) => a.available && a.custom_id.includes(`::${kind}::`))
  const rows = [
    { label: t.chat.pickBig, actions: ofKind('upsample') },
    { label: t.chat.pickSimilar, actions: ofKind('variation') },
  ].filter((r) => r.actions.length)

  return (
    <div className="flex flex-col gap-3">
      <Link to={`/bild/${image.id}`} className="relative block w-full max-w-md overflow-hidden rounded-lg">
        <img src={image.url} alt={image.prompt} className="w-full" style={{ aspectRatio: `${image.width} / ${image.height}` }} />
        {image.kind === 'grid' && (
          <div className="pointer-events-none absolute inset-0 grid grid-cols-2 grid-rows-2" aria-hidden="true">
            {[1, 2, 3, 4].map((n) => (
              <span key={n} className="p-1.5"><span className="rounded bg-black/60 px-1.5 text-xs text-white/90">{n}</span></span>
            ))}
          </div>
        )}
      </Link>
      {rows.map((r) => (
        <div key={r.label} role="group" aria-label={r.label}>
          <div className="mb-1 text-xs text-muted">{r.label}</div>
          <div className="flex max-w-md gap-2">
            {r.actions.map((a) => (
              <button
                key={a.custom_id}
                className={`btn min-h-11 min-w-12 flex-1 sm:flex-none ${a.used ? 'border-accent/60 text-accent' : ''}`}
                aria-label={t.chat.pickAria(r.label, a.label.slice(1))}
                aria-pressed={a.used || undefined}
                disabled={run.isPending || Boolean(started)}
                onClick={() => run.mutate(a)}
              >
                {a.label.slice(1)}{a.used && ' ✓'}
              </button>
            ))}
          </div>
        </div>
      ))}
      {image.kind === 'single' && <Link className="btn btn-sm self-start" to={`/bild/${image.id}`}>{t.chat.open}</Link>}
      {started && <p className="text-sm text-accent" role="status">✓ {t.chat.actionStarted(started)}</p>}
      {run.error && <p className="text-sm text-red-400" role="alert">{run.error.message}</p>}
    </div>
  )
}

function JobResult({ chatId, initial }: { chatId: number; initial: Job }) {
  const job = useJob(initial.id).data ?? initial
  if (failed(job)) {
    return (
      <p className="text-sm text-red-400" role="alert">
        {job.error_title || job.status_label}
        {job.error_message && <span className="block text-xs text-muted">{job.error_message}</span>}
      </p>
    )
  }
  if (isOpen(job)) {
    const label = job.status === 'queued' || job.mj_queued ? t.chat.queued : t.chat.working
    return (
      // Not a live region: the percentage changes every 2 s and would flood screen readers.
      <div className="flex w-full max-w-md flex-col gap-2">
        {job.preview ? <img src={job.preview} alt="" className="w-full rounded-lg opacity-80" /> : <div className="aspect-square w-full animate-pulse rounded-lg bg-bg" />}
        <span className="text-sm text-muted">{label} {job.progress > 0 && `${job.progress}%`}</span>
        <div className="h-1 overflow-hidden rounded bg-bg" role="progressbar" aria-label={label} aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}>
          <div className="h-full bg-accent transition-all" style={{ width: `${Math.max(job.progress, 3)}%` }} />
        </div>
      </div>
    )
  }
  const imageId = jobImageId(job)
  return imageId ? <ChatImage chatId={chatId} imageId={imageId} /> : null
}

// --- proposal ---------------------------------------------------------------------

function chips(p: Proposal): string[] {
  const out: string[] = []
  if (p.ar) out.push(t.chat.format(p.ar))
  if (p.style_raw) out.push(t.chat.raw)
  if (p.stylize !== null) out.push(t.chat.stylize(p.stylize))
  if (p.chaos) out.push(t.chat.chaos)
  if (p.weird) out.push(t.chat.weird)
  if (p.no) out.push(t.chat.without(p.no))
  return out
}

function proposalParams(p: Proposal): CreateState['params'] {
  return {
    ar: p.ar ?? undefined,
    style_raw: p.style_raw || undefined,
    stylize: p.stylize ?? undefined,
    chaos: p.chaos ?? undefined,
    weird: p.weird ?? undefined,
    no: p.no ?? undefined,
  }
}

function ProposalCard({ chatId, message }: { chatId: number; message: ChatMessage }) {
  const p = message.proposal!
  const qc = useQueryClient()
  const append = useAppend(chatId)
  const navigate = useNavigate()
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  // Shares the cache entry JobResult polls, so this adds no requests.
  const job = useJob(message.job?.id ?? null).data ?? message.job
  const create = useMutation({
    mutationFn: () => api.createFromProposal(chatId, message.id),
    onSuccess: (msg) => { append([msg]); announceJob() },
    // e.g. 409 "already created" from another device: show the real state.
    onError: () => qc.invalidateQueries({ queryKey: ['chat', chatId] }),
  })
  const tags = chips(p)
  const canCreate = !job || failed(job)
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-accent/40 bg-bg p-3">
      <p className="text-sm font-medium break-words">{p.summary}</p>
      {tags.length > 0 && (
        <ul className="flex flex-wrap gap-1">
          {tags.map((c) => <li key={c} className="rounded-full border border-line px-2 py-0.5 text-xs text-muted">{c}</li>)}
        </ul>
      )}
      <details className="text-xs text-muted">
        <summary className="-my-1 cursor-pointer py-1">{t.chat.prompt}</summary>
        <p className="mt-1 break-words select-all">{p.prompt}</p>
      </details>
      {message.job && <JobResult key={message.job.id} chatId={chatId} initial={message.job} />}
      {canCreate && (
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-primary min-h-11 px-5 py-2.5" disabled={create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? t.create.sending : `✦ ${job ? t.chat.tryAgain : t.chat.create}`}
          </button>
          <button
            className="btn btn-sm"
            onClick={() => navigate('/profi', { state: { text: p.prompt, params: { ...settings.data?.defaults, ...proposalParams(p) } } satisfies CreateState })}
          >
            {t.chat.editPro}
          </button>
        </div>
      )}
      {create.error && <p className="text-sm text-red-400" role="alert">{create.error.message}</p>}
    </div>
  )
}

// --- page -------------------------------------------------------------------------

function UserBubble({ text }: { text: string }) {
  return <div className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-accent/20 px-3 py-2 text-sm break-words whitespace-pre-wrap">{text}</div>
}

function Message({ chatId, message, last, busy, onIdea }: { chatId: number; message: ChatMessage; last: boolean; busy: boolean; onIdea: (s: string) => void }) {
  if (message.role === 'user') return <UserBubble text={message.text} />
  if (message.role === 'result') {
    return (
      <div className="flex w-full flex-col gap-2 self-start">
        <span className="text-xs text-muted">{t.chat.actionLabel(message.text)}</span>
        {message.job && <JobResult chatId={chatId} initial={message.job} />}
      </div>
    )
  }
  return (
    <div className="flex w-full max-w-xl flex-col gap-2 self-start">
      {message.text && <p className="text-sm break-words whitespace-pre-wrap">{message.text}</p>}
      {message.proposal && <ProposalCard chatId={chatId} message={message} />}
      {last && message.ideas.length > 0 && (
        <div className="flex flex-wrap gap-2" role="group" aria-label={t.chat.ideas}>
          {message.ideas.map((idea) => (
            <button key={idea} className="btn btn-sm rounded-full text-left" disabled={busy} onClick={() => onIdea(idea)}>{idea}</button>
          ))}
        </div>
      )}
    </div>
  )
}

/** Whether the page is scrolled (close to) the bottom. */
const nearBottom = () => window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 120
const toBottom = () => window.scrollTo({ top: document.documentElement.scrollHeight })

export default function ChatPage() {
  const qc = useQueryClient()
  const append = useAppend(null)
  const [search, setSearch] = useSearchParams()
  const chats = useQuery({ queryKey: ['chats'], queryFn: api.chats })
  const param = Number(search.get('c')) || null
  const chatId = param ?? chats.data?.[0]?.id ?? null
  const chat = useQuery({ queryKey: ['chat', chatId], queryFn: () => api.chat(chatId!), enabled: chatId !== null, retry: (n, e) => !(e instanceof ApiError && e.status === 404) && n < 2 })
  const [text, setText] = useState(loadDraft)
  const [pending, setPending] = useState<string | null>(null)
  const content = useRef<HTMLDivElement>(null)
  const input = useRef<HTMLTextAreaElement>(null)
  // Follow new content (messages, images finishing) while the user is at the bottom,
  // but don't yank them down while they scroll back through older messages.
  const stick = useRef(true)
  const coarse = window.matchMedia('(pointer: coarse)').matches

  const send = useMutation({
    mutationFn: async (message: string) => {
      let id = chatId
      if (id === null || search.get('new')) {
        id = (await api.createChat()).id
        qc.setQueryData<ChatDetail>(['chat', id], { id, title: '', updated_at: '', messages: [] })
        setSearch({ c: String(id) }, { replace: true })
      }
      return { id, messages: await api.sendChat(id, message) }
    },
    onMutate: (message) => { stick.current = true; setPending(message); setText('') },
    onSuccess: ({ id, messages }) => {
      append(messages, id)
      // The assistant starts the image itself when the user asked for one.
      if (messages.some((m) => m.job)) announceJob()
    },
    onError: (_e, message) => setText(message), // nothing was stored: give the text back
    onSettled: () => setPending(null),
  })
  const remove = useMutation({
    mutationFn: (id: number) => api.deleteChat(id),
    onSuccess: (_r, id) => {
      // Drop it from the cache right away, otherwise the list still points at the deleted chat.
      qc.setQueryData<ChatSummary[]>(['chats'], (old) => old?.filter((c) => c.id !== id))
      qc.removeQueries({ queryKey: ['chat', id] })
      qc.invalidateQueries({ queryKey: ['chats'] })
      setSearch({}, { replace: true })
    },
  })

  const fresh = Boolean(search.get('new'))
  const missing = !fresh && chat.error instanceof ApiError && chat.error.status === 404
  const messages = fresh || missing ? [] : chat.data?.messages ?? []
  const submit = (value: string) => { if (value.trim() && !send.isPending) send.mutate(value.trim().slice(0, MAX_MESSAGE)) }
  const startNew = () => setSearch({ new: '1' }, { replace: true })

  useEffect(() => saveDraft(text), [text])

  // Grow the input with its content (up to max-h-40, then it scrolls).
  useLayoutEffect(() => {
    const el = input.current
    if (!el) return
    el.style.height = 'auto'
    el.style.height = `${el.scrollHeight}px`
  }, [text])

  useEffect(() => {
    const onScroll = () => { stick.current = nearBottom() }
    window.addEventListener('scroll', onScroll, { passive: true })
    return () => window.removeEventListener('scroll', onScroll)
  }, [])

  // Opening a chat starts at its newest message.
  useEffect(() => { stick.current = true }, [chatId, fresh])

  useEffect(() => {
    const el = content.current
    if (!el) return
    const observer = new ResizeObserver(() => { if (stick.current) toBottom() })
    observer.observe(el)
    return () => observer.disconnect()
  }, [])

  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')?.id
  const remaining = MAX_MESSAGE - text.length

  let body
  if (chatId !== null && !fresh && chat.isPending) {
    body = <p className="text-muted" aria-busy="true">{t.common.loading}</p>
  } else if (!fresh && chat.isError) {
    body = (
      <div className="flex flex-col items-start gap-3 py-6" role="alert">
        <p className={missing ? 'text-muted' : 'text-red-400'}>{missing ? t.chat.missing : chat.error.message}</p>
        {missing
          ? <button className="btn" onClick={startNew}>{t.chat.newChat}</button>
          : <button className="btn" onClick={() => chat.refetch()}>{t.common.retry}</button>}
      </div>
    )
  } else if (messages.length === 0 && !pending) {
    body = (
      <div className="flex flex-col gap-4 py-6">
        <div>
          <h1 className="text-2xl font-semibold">{t.chat.greeting}</h1>
          <p className="mt-1 text-sm text-muted">{t.chat.greetingHint}</p>
        </div>
        <div className="grid gap-2 sm:grid-cols-2" role="group" aria-label={t.chat.startersLabel}>
          {t.chat.starters.map((s) => (
            <button key={s} className="btn min-h-12 justify-start py-3 text-left" disabled={send.isPending} onClick={() => submit(s)}>{s}</button>
          ))}
        </div>
      </div>
    )
  } else {
    body = (
      // role=log: screen readers announce new messages, not every change inside them.
      <div className="flex flex-col gap-4" role="log" aria-relevant="additions">
        {messages.map((m) => (
          <Message key={m.id} chatId={chatId!} message={m} last={m.id === lastAssistant && !pending} busy={send.isPending} onIdea={submit} />
        ))}
        {pending && (
          <>
            <UserBubble text={pending} />
            <p className="flex items-center gap-2 self-start text-sm text-muted" role="status">
              <span className="flex gap-1" aria-hidden="true">
                {[0, 150, 300].map((d) => <span key={d} className="h-1.5 w-1.5 animate-bounce rounded-full bg-muted" style={{ animationDelay: `${d}ms` }} />)}
              </span>
              {t.chat.thinking}
            </p>
          </>
        )}
      </div>
    )
  }

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <ModeSwitch />
        <div className="ml-auto flex min-w-0 items-center gap-2">
          {!!chats.data?.length && (
            <select
              aria-label={t.chat.history}
              className="input w-auto max-w-44 min-w-0 py-1.5 md:text-xs"
              value={fresh ? '' : chatId ?? ''}
              onChange={(e) => setSearch(e.target.value ? { c: e.target.value } : { new: '1' }, { replace: true })}
            >
              {(fresh || missing) && <option value="">{t.chat.newChat}</option>}
              {chats.data.map((c) => <option key={c.id} value={c.id}>{c.title || t.chat.newChat}</option>)}
            </select>
          )}
          <button className="btn btn-sm" disabled={fresh || !messages.length} onClick={startNew}>
            <Icon name="plus" className="h-4 w-4" /> {t.chat.newChat}
          </button>
          {!fresh && messages.length > 0 && (
            <button className="btn btn-sm text-red-300" aria-label={t.chat.deleteChat} title={t.chat.deleteChat} disabled={remove.isPending}
              onClick={() => chatId !== null && confirm(t.chat.confirmDelete) && remove.mutate(chatId)}>
              <Icon name="trash" className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
      {remove.error && <p className="text-sm text-red-400" role="alert">{remove.error.message}</p>}

      <div ref={content} className="flex flex-col gap-4">
        {body}
        {send.error && <p className="text-sm text-red-400" role="alert">{send.error.message}</p>}
      </div>

      <form
        className="sticky bottom-[calc(var(--footer-h,0px)+0.5rem)] z-10 flex flex-col rounded-xl border border-line bg-panel/95 p-2 shadow-lg shadow-black/40 backdrop-blur focus-within:border-accent/70 lg:bottom-4"
        onSubmit={(e) => { e.preventDefault(); submit(text) }}
      >
        <div className="flex items-end gap-2">
          <textarea
            ref={input}
            className="input max-h-40 min-h-11 flex-1 resize-none border-0 bg-transparent"
            rows={1}
            maxLength={MAX_MESSAGE}
            aria-label={t.chat.placeholder}
            placeholder={t.chat.placeholder}
            // Phones keep Enter for new lines, so their key must not promise "send".
            enterKeyHint={coarse ? 'enter' : 'send'}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={(e) => {
              // Desktop: Enter sends, Shift+Enter is a new line. Phones keep Enter for new lines.
              if (e.key === 'Enter' && !e.shiftKey && !coarse && !e.nativeEvent.isComposing) { e.preventDefault(); submit(text) }
            }}
          />
          <button type="submit" className="btn-primary h-11 w-11 shrink-0 px-0" disabled={!text.trim() || send.isPending} aria-label={t.chat.send} title={t.chat.send}>
            <Icon name="send" className="h-5 w-5" />
          </button>
        </div>
        {remaining < 200 && <p className="px-3 pt-1 text-xs text-muted" aria-live="polite">{t.chat.remaining(remaining)}</p>}
      </form>
    </div>
  )
}
