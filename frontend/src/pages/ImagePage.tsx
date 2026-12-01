import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import Dialog, { DialogFooter } from '../components/Dialog'
import Icon from '../components/Icon'
import RegionEditor from '../components/RegionEditor'
import { t } from '../i18n/de'
import { api, ApiError } from '../lib/api'
import type { Action, ImageDetail } from '../lib/types'
import type { CreateState } from './CreatePage'

const ROWS = ['upsample', 'variation', 'reroll', 'upscale', 'vary', 'zoom', 'pan', 'other'] as const

/** MJ's "pick" group holds U1–4, V1–4 and reroll; show them as separate labelled rows. */
function rowOf(a: Action): (typeof ROWS)[number] {
  if (a.group !== 'pick') return a.group
  if (a.custom_id.includes('::upsample::')) return 'upsample'
  if (a.custom_id.includes('::variation::')) return 'variation'
  return 'reroll'
}

/** U1 / V3 show only the number under their group label, pan buttons only an arrow: give them a readable name. */
function actionAria(row: (typeof ROWS)[number], a: Action): string | undefined {
  const used = a.used ? ` (${t.detail.used})` : ''
  if (row === 'upsample' || row === 'variation') return `${t.chat.actionLabel(a.label)}${used}`
  if (row === 'pan' && t.detail.pan[a.label]) return `${t.detail.groups.pan}: ${t.detail.pan[a.label]}${used}`
  return a.used ? `${a.label}${used}` : undefined
}

const ZOOM_FORMATS = ['1:1', '4:3', '3:4', '16:9', '9:16', '3:2', '2:3'] as const
const PARAM_RE = (name: string) => new RegExp(`\\s--${name}\\s+\\S+`, 'g')

/** Custom zoom without Midjourney syntax: a slider for the amount and buttons for the format. */
function ZoomForm({ prompt, pending, error, onCancel, onSubmit }: {
  prompt: string
  pending: boolean
  error: string
  onCancel: () => void
  onSubmit: (text: string) => void
}) {
  const currentAr = /--ar\s+(\S+)/.exec(prompt)?.[1] ?? null
  const [zoom, setZoom] = useState(2)
  const [ar, setAr] = useState<string | null>(null) // null = keep the current format
  const [text, setText] = useState(prompt.replace(PARAM_RE('zoom'), '').replace(PARAM_RE('ar'), '').trim())
  const build = () => {
    const format = ar ?? currentAr
    return `${text.trim()}${format ? ` --ar ${format}` : ''} --zoom ${zoom}`
  }
  return (
    <form className="flex flex-1 flex-col gap-4" onSubmit={(e) => { e.preventDefault(); onSubmit(build()) }}>
      <label className="flex flex-col gap-2 text-sm">
        <span className="flex justify-between">
          <span>{t.detail.zoomAmount}</span>
          <span className="text-accent">{t.detail.zoomValue(zoom)}</span>
        </span>
        <input type="range" min={1} max={2} step={0.1} value={zoom} onChange={(e) => setZoom(Number(e.target.value))} className="h-11 accent-[var(--color-accent)]" />
      </label>
      <fieldset className="flex flex-col gap-2 text-sm">
        <legend className="mb-2">{t.detail.zoomFormat}</legend>
        <div className="flex flex-wrap gap-2">
          <button type="button" className={`btn btn-sm ${ar === null ? 'border-accent text-accent' : ''}`} aria-pressed={ar === null} onClick={() => setAr(null)}>
            {t.detail.zoomKeep}{currentAr ? ` (${currentAr})` : ''}
          </button>
          {ZOOM_FORMATS.filter((f) => f !== currentAr).map((f) => (
            <button key={f} type="button" className={`btn btn-sm ${ar === f ? 'border-accent text-accent' : ''}`} aria-pressed={ar === f} onClick={() => setAr(f)}>{f}</button>
          ))}
        </div>
      </fieldset>
      <details className="text-sm">
        <summary className="cursor-pointer text-muted">{t.detail.zoomPrompt}</summary>
        <textarea className="input mt-2 min-h-24" value={text} autoCapitalize="none" autoCorrect="off" spellCheck={false} onChange={(e) => setText(e.target.value)} />
      </details>
      <p className="text-xs text-muted">{t.detail.zoomHint}</p>
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
      <DialogFooter>
        <button type="button" className="btn" onClick={onCancel}>{t.detail.cancel}</button>
        <button className="btn-primary" disabled={pending || (zoom <= 1 && ar === null)}>{pending ? t.create.sending : t.detail.send}</button>
      </DialogFooter>
    </form>
  )
}

function ActionButtons({ image, busy, pressed, onAction }: {
  image: ImageDetail
  busy: boolean
  pressed: string | null
  onAction: (a: Action) => void
}) {
  const rows = ROWS.map((r) => ({ row: r, actions: image.actions.filter((a) => rowOf(a) === r) })).filter((r) => r.actions.length)
  return (
    <div className="flex flex-col gap-3">
      {rows.map(({ row, actions }) => (
        <div key={row} role="group" aria-label={t.detail.groups[row]}>
          {rows.length > 1 && row !== 'reroll' && (
            <div className="mb-1 text-xs">
              <span>{t.detail.groups[row]}</span>
              {t.detail.groupHints[row] && <span className="block text-muted">{t.detail.groupHints[row]}</span>}
            </div>
          )}
          <div className="flex flex-wrap gap-2">
            {actions.map((a) => (
              <button
                key={a.custom_id}
                aria-label={actionAria(row, a)}
                className={`btn min-w-12 ${a.used ? 'border-accent/60 text-accent' : ''}`}
                disabled={!a.available || image.deleted || busy}
                aria-busy={pressed === a.custom_id}
                title={!a.available ? t.detail.soon : a.used ? t.detail.used : undefined}
                onClick={() => onAction(a)}
              >
                {pressed === a.custom_id ? '…' : row === 'upsample' || row === 'variation' ? a.label.slice(1) : a.label}
                {a.used && pressed !== a.custom_id && <span aria-hidden="true">✓</span>}
              </button>
            ))}
          </div>
        </div>
      ))}
    </div>
  )
}

/** Clipboard API needs a secure context (missing over plain-HTTP LAN); fall back to execCommand. */
async function copyText(text: string): Promise<boolean> {
  try {
    if (navigator.clipboard) {
      await navigator.clipboard.writeText(text)
      return true
    }
  } catch {
    /* fall through */
  }
  const area = document.createElement('textarea')
  area.value = text
  area.style.position = 'fixed'
  area.style.opacity = '0'
  document.body.appendChild(area)
  area.select()
  const ok = document.execCommand('copy')
  area.remove()
  return ok
}

const coarsePointer = () => window.matchMedia('(pointer: coarse)').matches

export default function ImagePage() {
  const id = Number(useParams().id)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { data: image, error } = useQuery({ queryKey: ['image', id], queryFn: () => api.image(id) })
  const [dialog, setDialog] = useState<{ action: Action; text: string } | null>(null)
  const [region, setRegion] = useState<Action | null>(null)
  const [enlarged, setEnlarged] = useState<number | null>(null)
  const [copied, setCopied] = useState<boolean | null>(null)
  const [actionError, setActionError] = useState('')
  const [pressed, setPressed] = useState<string | null>(null)
  const [started, setStarted] = useState<string | null>(null)
  const [cooldown, setCooldown] = useState(false)

  // After a job started, keep the buttons locked briefly so a double tap can't start a second paid job.
  useEffect(() => {
    if (!cooldown) return
    const id = setTimeout(() => setCooldown(false), 2500)
    return () => clearTimeout(id)
  }, [cooldown])

  const refresh = (data?: ImageDetail) => {
    if (data) qc.setQueryData(['image', id], data)
    qc.invalidateQueries({ queryKey: ['images'] })
  }
  const favorite = useMutation({ mutationFn: (v: boolean) => api.setFavorite(id, v), onSuccess: (data) => refresh(data) })
  const trash = useMutation({ mutationFn: () => api.trash(id), onSuccess: () => { refresh(); navigate('/galerie') } })
  const restore = useMutation({ mutationFn: () => api.restore(id), onSuccess: refresh })
  const forever = useMutation({ mutationFn: () => api.deleteForever(id), onSuccess: () => { refresh(); navigate('/papierkorb') } })
  const reshow = useMutation({
    mutationFn: () => api.show({ image_id: id }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ['jobs'] }); window.dispatchEvent(new Event('igen:job-started')) },
  })
  useEffect(() => {
    if (copied === null) return
    const timer = setTimeout(() => setCopied(null), 2000)
    return () => clearTimeout(timer)
  }, [copied])
  const run = useMutation({
    mutationFn: ({ action, remix, mask }: { action: Action; remix?: string | null; mask?: string }) =>
      api.action(id, action.custom_id, remix, mask),
    onMutate: ({ action }) => setPressed(action.custom_id),
    onSuccess: (_job, { action }) => {
      setDialog(null)
      setRegion(null)
      setActionError('')
      setStarted(t.chat.actionLabel(action.label))
      setCooldown(true)
      qc.invalidateQueries({ queryKey: ['jobs'] })
      window.dispatchEvent(new Event('igen:job-started'))
    },
    onError: (e) => setActionError(e.message),
    onSettled: () => setPressed(null),
  })
  const toAsset = useMutation({
    mutationFn: (role: 'images' | 'srefs') => api.assetFromImage(id, enlarged ?? undefined).then((a) => ({ role, a })),
    onSuccess: ({ role, a }) => navigate('/profi', { state: { [role]: [a] } satisfies CreateState }),
  })

  // In a standalone PWA there is no browser back button; history index 0 means we were opened directly.
  const back = () => ((window.history.state?.idx ?? 0) > 0 ? navigate(-1) : navigate('/galerie'))
  const backButton = (
    <button className="btn btn-sm self-start" onClick={back}>
      <Icon name="back" className="h-4 w-4" /> {t.common.back}
    </button>
  )

  if (error) {
    const gone = error instanceof ApiError && error.status === 404
    return (
      <div className="flex flex-col items-start gap-3">
        {backButton}
        <p className={gone ? 'text-muted' : 'text-red-400'} role="alert">{gone ? error.message : `${t.detail.loadFailed} ${error.message}`}</p>
        {gone
          ? <Link className="btn" to="/galerie">{t.detail.toGallery}</Link>
          : <button className="btn" onClick={() => qc.invalidateQueries({ queryKey: ['image', id] })}>{t.common.retry}</button>}
      </div>
    )
  }
  if (!image) {
    return (
      <div className="mx-auto flex max-w-5xl flex-col gap-3" aria-busy="true" aria-label={t.common.loading}>
        {backButton}
        <div className="aspect-square w-full animate-pulse rounded-xl bg-panel lg:w-3/5" />
      </div>
    )
  }
  // Errors of the smaller buttons (favourite, trash, use as reference …) – otherwise they'd fail silently.
  const sideError = [favorite, trash, restore, forever, toAsset].find((m) => m.error)?.error?.message

  function onAction(action: Action) {
    if (run.isPending || cooldown) return
    setActionError('')
    setStarted(null)
    if (action.needs_mask) return setRegion(action)
    if (action.needs_input) return setDialog({ action, text: image!.prompt })
    if (action.remix) return setDialog({ action, text: image!.prompt })
    run.mutate({ action })
  }

  const shown = enlarged && image.quadrants[enlarged - 1] ? image.quadrants[enlarged - 1] : image.url

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-3">
    {backButton}
    <div className="flex flex-col gap-4 lg:flex-row">
      <div className="lg:w-3/5">
        <div className="relative overflow-hidden rounded-xl bg-panel">
          <img src={shown} alt={image.prompt} className="w-full" style={{ aspectRatio: `${image.width} / ${image.height}` }} />
          {image.kind === 'grid' && enlarged === null && (
            <div className="absolute inset-0 grid grid-cols-2 grid-rows-2">
              {[1, 2, 3, 4].map((n) => (
                <button key={n} className="group flex items-start justify-start p-2 hover:bg-white/5" aria-label={t.detail.quadrant(n)} onClick={() => setEnlarged(n)}>
                  <span className="rounded bg-black/60 px-1.5 text-xs text-white/80 group-hover:text-white">{n}</span>
                </button>
              ))}
            </div>
          )}
        </div>
        {image.kind === 'grid' && (
          <div className="mt-2 flex gap-2">
            <button className={`btn btn-sm ${enlarged === null ? 'text-accent' : ''}`} onClick={() => setEnlarged(null)}>2×2</button>
            {[1, 2, 3, 4].map((n) => (
              <button key={n} className={`btn btn-sm ${enlarged === n ? 'text-accent' : ''}`} onClick={() => setEnlarged(n)}>{n}</button>
            ))}
          </div>
        )}
      </div>

      <div className="flex flex-col gap-4 lg:w-2/5">
        <div className="card flex flex-col gap-2">
          <p className="text-sm break-words">{image.prompt}</p>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-sm" onClick={() => copyText(image.prompt).then(setCopied)}>
              {copied ? t.detail.copied : t.detail.copy}
            </button>
            <button className="btn btn-sm" onClick={() => navigate('/profi', { state: { text: image.prompt_original || image.prompt, params: image.params } satisfies CreateState })}>
              {t.detail.reuse}
            </button>
            <button className="btn btn-sm" aria-pressed={image.favorite} disabled={favorite.isPending} onClick={() => favorite.mutate(!image.favorite)}>
              {image.favorite ? `★ ${t.detail.unfavorite}` : `☆ ${t.detail.favorite}`}
            </button>
            <a className="btn btn-sm" href={`${image.url}?download=1`}>{t.detail.download}</a>
            {image.deleted ? (
              <>
                <button className="btn btn-sm" disabled={restore.isPending} onClick={() => restore.mutate()}>{t.detail.restore}</button>
                <button className="btn btn-sm text-red-300" disabled={forever.isPending} onClick={() => confirm(t.detail.confirmDelete) && forever.mutate()}>{t.detail.deleteForever}</button>
              </>
            ) : (
              <button className="btn btn-sm text-red-300" disabled={trash.isPending} onClick={() => trash.mutate()}>{t.detail.delete}</button>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-sm" disabled={toAsset.isPending} onClick={() => toAsset.mutate('images')}>{t.detail.asImage}{enlarged ? ` (${enlarged})` : ''}</button>
            <button className="btn btn-sm" disabled={toAsset.isPending} onClick={() => toAsset.mutate('srefs')}>{t.detail.asSref}{enlarged ? ` (${enlarged})` : ''}</button>
          </div>
          {copied === false && <p className="text-xs text-red-400">{t.detail.copyFailed}</p>}
          {sideError && <p className="text-sm text-red-400" role="alert">{sideError}</p>}
          {(image.prompt_translated || image.prompt_improved) && (
            <details className="text-xs text-muted">
              <summary className="cursor-pointer">{t.detail.original}</summary>
              <p className="mt-1">{image.prompt_original}</p>
              {image.prompt_translated && <p className="mt-1"><b>{t.detail.translated}:</b> {image.prompt_translated}</p>}
              {image.prompt_improved && <p className="mt-1"><b>{t.detail.improved}:</b> {image.prompt_improved}</p>}
            </details>
          )}
        </div>

        <div className="card max-lg:order-first">
          <span className="label">{t.detail.actions}</span>
          <ActionButtons image={image} busy={run.isPending || cooldown} pressed={pressed} onAction={onAction} />
          {started && <p className="mt-3 text-sm text-accent" role="status">✓ {t.detail.started(started)}</p>}
          {!image.deleted && (
            <button className="btn btn-sm mt-3 text-muted" title={t.detail.refreshHint} disabled={reshow.isPending || reshow.isSuccess} onClick={() => reshow.mutate()}>
              ↻ {t.detail.refreshButtons}
            </button>
          )}
          {reshow.isSuccess && <p className="mt-1 text-xs text-accent" role="status">✓ {t.detail.started(t.detail.refreshButtons)}</p>}
          {reshow.error && <p className="mt-1 text-xs text-red-400">{reshow.error.message}</p>}
          {actionError && !dialog && !region && <p className="mt-2 text-sm text-red-400">{actionError}</p>}
        </div>

        {(image.parent || image.children.length > 0) && (
          <div className="card flex flex-col gap-3">
            {image.parent && (
              <div>
                <span className="label">{t.detail.parent}</span>
                <Link to={`/bild/${image.parent.id}`} className="inline-block w-20" aria-label={t.detail.parent}>
                  <img src={image.parent.thumbnail} alt="" className="rounded" />
                </Link>
              </div>
            )}
            {image.children.length > 0 && (
              <div>
                <span className="label">{t.detail.children}</span>
                <div className="flex flex-wrap gap-2">
                  {image.children.map((c) => (
                    <Link key={c.id} to={`/bild/${c.id}`} className="w-20 text-center text-[10px] text-muted">
                      <img src={c.thumbnail} alt="" className="rounded" />
                      {c.label}
                    </Link>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </div>

      <Dialog open={region !== null} onClose={() => setRegion(null)} title={t.region.title} wide sheet>
        {region && (
          <RegionEditor
            src={image.url}
            width={image.width}
            height={image.height}
            prompt={image.prompt}
            pending={run.isPending}
            error={actionError}
            onCancel={() => setRegion(null)}
            onSubmit={(mask, prompt) => run.mutate({ action: region, remix: prompt.trim() === image.prompt.trim() ? null : prompt, mask })}
          />
        )}
      </Dialog>

      <Dialog
        open={dialog !== null}
        onClose={() => setDialog(null)}
        title={dialog?.action.needs_input ? t.detail.zoomTitle : `${t.detail.remixTitle} – ${t.chat.actionLabel(dialog?.action.label ?? '')}`}
      >
        {dialog?.action.needs_input && (
          <ZoomForm
            prompt={image.prompt}
            pending={run.isPending}
            error={actionError}
            onCancel={() => setDialog(null)}
            onSubmit={(text) => run.mutate({ action: dialog.action, remix: text })}
          />
        )}
        {dialog && !dialog.action.needs_input && (
          <form
            className="flex flex-1 flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              const unchanged = dialog.text.trim() === image.prompt.trim()
              run.mutate({ action: dialog.action, remix: unchanged ? null : dialog.text })
            }}
          >
            <textarea
              className="input min-h-28"
              value={dialog.text}
              autoCapitalize="none"
              autoCorrect="off"
              spellCheck={false}
              onChange={(e) => setDialog({ ...dialog, text: e.target.value })}
              data-autofocus={coarsePointer() ? undefined : true}
            />
            <p className="text-xs text-muted">{t.detail.remixHint}</p>
            {actionError && <p className="text-sm text-red-400" role="alert">{actionError}</p>}
            <DialogFooter>
              <button type="button" className="btn" onClick={() => setDialog(null)}>{t.detail.cancel}</button>
              <button className="btn-primary" disabled={run.isPending}>{run.isPending ? t.create.sending : t.detail.send}</button>
            </DialogFooter>
          </form>
        )}
      </Dialog>
    </div>
  )
}
