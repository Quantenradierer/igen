import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, NavLink, useNavigate, useSearchParams } from 'react-router'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import { announceJob, useJob } from '../lib/hooks'
import { isOpen, jobImageId, type Action, type ChatDetail, type ChatMessage, type Job, type Proposal } from '../lib/types'
import type { CreateState } from './CreatePage'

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
  return (messages: ChatMessage[]) => {
    qc.setQueryData<ChatDetail>(['chat', chatId], (old) => {
      if (!old) return old
      const ids = new Set(messages.map((m) => m.id))
      return { ...old, messages: [...old.messages.filter((m) => !ids.has(m.id)), ...messages] }
    })
    qc.invalidateQueries({ queryKey: ['chats'] })
  }
}

// --- results ----------------------------------------------------------------------

function ChatImage({ chatId, imageId }: { chatId: number; imageId: number }) {
  const { data: image } = useQuery({ queryKey: ['image', imageId], queryFn: () => api.image(imageId) })
  const append = useAppend(chatId)
  const [started, setStarted] = useState('')
  const run = useMutation({
    mutationFn: (a: Action) => api.chatAction(chatId, imageId, a.custom_id),
    onSuccess: (msg, a) => { append([msg]); setStarted(a.label); announceJob() },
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
          <div className="flex gap-2">
            {r.actions.map((a) => (
              <button
                key={a.custom_id}
                className={`btn min-w-12 flex-1 sm:flex-none ${a.used ? 'border-accent/60 text-accent' : ''}`}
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
  if (job.status === 'failed' || job.status === 'cancelled') {
    return (
      <p className="text-sm text-red-400">
        {job.error_title || job.status_label}
        {job.error_message && <span className="block text-xs text-muted">{job.error_message}</span>}
      </p>
    )
  }
  if (isOpen(job)) {
    return (
      <div className="flex w-full max-w-md flex-col gap-2" role="status">
        {job.preview ? <img src={job.preview} alt="" className="w-full rounded-lg opacity-80" /> : <div className="aspect-square w-full animate-pulse rounded-lg bg-bg" />}
        <span className="text-sm text-muted">{job.status === 'queued' || job.mj_queued ? t.chat.queued : t.chat.working} {job.progress > 0 && `${job.progress}%`}</span>
        <div className="h-1 overflow-hidden rounded bg-bg" role="progressbar" aria-valuemin={0} aria-valuemax={100} aria-valuenow={job.progress}>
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
  const append = useAppend(chatId)
  const navigate = useNavigate()
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const create = useMutation({
    mutationFn: () => api.createFromProposal(chatId, message.id),
    onSuccess: (msg) => { append([msg]); announceJob() },
  })
  return (
    <div className="flex flex-col gap-3 rounded-xl border border-accent/40 bg-bg p-3">
      <p className="text-sm font-medium">{p.summary}</p>
      {chips(p).length > 0 && (
        <div className="flex flex-wrap gap-1">
          {chips(p).map((c) => <span key={c} className="rounded-full border border-line px-2 py-0.5 text-xs text-muted">{c}</span>)}
        </div>
      )}
      <details className="text-xs text-muted">
        <summary className="cursor-pointer">{t.chat.prompt}</summary>
        <p className="mt-1 break-words">{p.prompt}</p>
      </details>
      {message.job ? (
        <JobResult chatId={chatId} initial={message.job} />
      ) : (
        <div className="flex flex-wrap items-center gap-2">
          <button className="btn-primary px-5 py-2.5" disabled={create.isPending} onClick={() => create.mutate()}>
            {create.isPending ? t.create.sending : `✦ ${t.chat.create}`}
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

function Message({ chatId, message, last, onIdea }: { chatId: number; message: ChatMessage; last: boolean; onIdea: (s: string) => void }) {
  if (message.role === 'user') {
    return <div className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-accent/20 px-3 py-2 text-sm whitespace-pre-wrap">{message.text}</div>
  }
  if (message.role === 'result') {
    return (
      <div className="flex w-full flex-col gap-2 self-start">
        <span className="text-xs text-muted">{message.text}</span>
        {message.job && <JobResult chatId={chatId} initial={message.job} />}
      </div>
    )
  }
  return (
    <div className="flex w-full max-w-xl flex-col gap-2 self-start">
      {message.text && <p className="text-sm whitespace-pre-wrap">{message.text}</p>}
      {message.proposal && <ProposalCard chatId={chatId} message={message} />}
      {last && message.ideas.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {message.ideas.map((idea) => (
            <button key={idea} className="btn btn-sm rounded-full" onClick={() => onIdea(idea)}>{idea}</button>
          ))}
        </div>
      )}
    </div>
  )
}

export default function ChatPage() {
  const qc = useQueryClient()
  const [search, setSearch] = useSearchParams()
  const chats = useQuery({ queryKey: ['chats'], queryFn: api.chats })
  const param = Number(search.get('c')) || null
  const chatId = param ?? chats.data?.[0]?.id ?? null
  const chat = useQuery({ queryKey: ['chat', chatId], queryFn: () => api.chat(chatId!), enabled: chatId !== null })
  const [text, setText] = useState('')
  const [pending, setPending] = useState<string | null>(null)
  const bottom = useRef<HTMLDivElement>(null)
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
    onMutate: (message) => { setPending(message); setText('') },
    onSuccess: ({ id, messages }) => {
      qc.setQueryData<ChatDetail>(['chat', id], (old) => {
        if (!old) return old
        const ids = new Set(messages.map((m) => m.id))
        return { ...old, messages: [...old.messages.filter((m) => !ids.has(m.id)), ...messages] }
      })
      qc.invalidateQueries({ queryKey: ['chats'] })
    },
    onError: (_e, message) => setText(message), // nothing was stored: give the text back
    onSettled: () => setPending(null),
  })
  const remove = useMutation({
    mutationFn: () => api.deleteChat(chatId!),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['chats'] }); setSearch({}, { replace: true }) },
  })

  const fresh = Boolean(search.get('new'))
  const messages = fresh ? [] : chat.data?.messages ?? []
  const submit = (value: string) => { if (value.trim() && !send.isPending) send.mutate(value.trim()) }

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: 'smooth', block: 'end' })
  }, [messages.length, pending])

  const lastAssistant = [...messages].reverse().find((m) => m.role === 'assistant')?.id

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <ModeSwitch />
        <div className="ml-auto flex items-center gap-2">
          {!!chats.data?.length && (
            <select
              aria-label={t.chat.history}
              className="input w-auto max-w-44 py-1.5 md:text-xs"
              value={fresh ? '' : chatId ?? ''}
              onChange={(e) => setSearch(e.target.value ? { c: e.target.value } : { new: '1' }, { replace: true })}
            >
              {fresh && <option value="">{t.chat.newChat}</option>}
              {chats.data.map((c) => <option key={c.id} value={c.id}>{c.title || t.chat.newChat}</option>)}
            </select>
          )}
          <button className="btn btn-sm" disabled={fresh || !messages.length} onClick={() => setSearch({ new: '1' }, { replace: true })}>
            ＋ {t.chat.newChat}
          </button>
          {!fresh && messages.length > 0 && (
            <button className="btn btn-sm text-red-300" aria-label={t.chat.deleteChat} title={t.chat.deleteChat}
              onClick={() => confirm(t.chat.confirmDelete) && remove.mutate()}>✕</button>
          )}
        </div>
      </div>

      {chatId !== null && !fresh && chat.isPending ? (
        <p className="text-muted" aria-busy="true">{t.common.loading}</p>
      ) : messages.length === 0 && !pending ? (
        <div className="flex flex-col gap-4 py-6">
          <div>
            <h1 className="text-2xl font-semibold">{t.chat.greeting}</h1>
            <p className="mt-1 text-sm text-muted">{t.chat.greetingHint}</p>
          </div>
          <div className="grid gap-2 sm:grid-cols-2">
            {t.chat.starters.map((s) => (
              <button key={s} className="btn justify-start py-3 text-left" disabled={send.isPending} onClick={() => submit(s)}>{s}</button>
            ))}
          </div>
        </div>
      ) : (
        <div className="flex flex-col gap-4" aria-live="polite">
          {messages.map((m) => (
            <Message key={m.id} chatId={chatId!} message={m} last={m.id === lastAssistant && !pending} onIdea={submit} />
          ))}
          {pending && (
            <>
              <div className="max-w-[85%] self-end rounded-2xl rounded-br-md bg-accent/20 px-3 py-2 text-sm whitespace-pre-wrap">{pending}</div>
              <p className="animate-pulse self-start text-sm text-muted" role="status">{t.chat.thinking}</p>
            </>
          )}
        </div>
      )}
      {send.error && <p className="text-sm text-red-400" role="alert">{send.error.message}</p>}
      <div ref={bottom} />

      <form
        className="sticky bottom-[calc(var(--footer-h,0px)+0.5rem)] z-10 flex items-end gap-2 rounded-xl border border-line bg-panel/95 p-2 shadow-lg shadow-black/40 backdrop-blur lg:bottom-4"
        onSubmit={(e) => { e.preventDefault(); submit(text) }}
      >
        <textarea
          className="input max-h-40 min-h-11 flex-1 resize-none border-0 bg-transparent"
          rows={Math.min(5, Math.max(1, text.split('\n').length))}
          aria-label={t.chat.placeholder}
          placeholder={t.chat.placeholder}
          enterKeyHint="send"
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            // Desktop: Enter sends, Shift+Enter is a new line. Phones keep Enter for new lines.
            if (e.key === 'Enter' && !e.shiftKey && !coarse) { e.preventDefault(); submit(text) }
          }}
        />
        <button className="btn-primary h-11 px-4" disabled={!text.trim() || send.isPending} aria-label={t.chat.send}>➤</button>
      </form>
    </div>
  )
}
