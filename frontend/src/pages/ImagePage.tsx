import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import Dialog from '../components/Dialog'
import RegionEditor from '../components/RegionEditor'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import type { Action, ImageDetail } from '../lib/types'
import type { CreateState } from './CreatePage'

const GROUP_ORDER: Action['group'][] = ['pick', 'upscale', 'vary', 'zoom', 'pan', 'other']

function ActionButtons({ image, onAction }: { image: ImageDetail; onAction: (a: Action) => void }) {
  const groups = GROUP_ORDER.map((g) => image.actions.filter((a) => a.group === g)).filter((g) => g.length)
  return (
    <div className="flex flex-col gap-2">
      {groups.map((actions) => (
        <div key={actions[0].group} className="flex flex-wrap gap-2">
          {actions.map((a) => (
            <button
              key={a.custom_id}
              className={`btn ${a.used ? 'border-accent/60 text-accent' : ''}`}
              disabled={!a.available || image.deleted}
              title={a.available ? undefined : t.detail.soon}
              onClick={() => onAction(a)}
            >
              {a.label}
            </button>
          ))}
        </div>
      ))}
    </div>
  )
}

export default function ImagePage() {
  const id = Number(useParams().id)
  const qc = useQueryClient()
  const navigate = useNavigate()
  const { data: image, error } = useQuery({ queryKey: ['image', id], queryFn: () => api.image(id) })
  const [dialog, setDialog] = useState<{ action: Action; text: string } | null>(null)
  const [region, setRegion] = useState<Action | null>(null)
  const [enlarged, setEnlarged] = useState<number | null>(null)
  const [copied, setCopied] = useState(false)
  const [actionError, setActionError] = useState('')

  const refresh = (data?: ImageDetail) => {
    if (data) qc.setQueryData(['image', id], data)
    qc.invalidateQueries({ queryKey: ['images'] })
  }
  const favorite = useMutation({ mutationFn: (v: boolean) => api.setFavorite(id, v), onSuccess: refresh })
  const trash = useMutation({ mutationFn: () => api.trash(id), onSuccess: () => { refresh(); navigate('/galerie') } })
  const restore = useMutation({ mutationFn: () => api.restore(id), onSuccess: refresh })
  const forever = useMutation({ mutationFn: () => api.deleteForever(id), onSuccess: () => { refresh(); navigate('/papierkorb') } })
  const reshow = useMutation({ mutationFn: () => api.show({ image_id: id }), onSuccess: () => qc.invalidateQueries({ queryKey: ['jobs'] }) })
  const run = useMutation({
    mutationFn: ({ action, remix, mask }: { action: Action; remix?: string | null; mask?: string }) =>
      api.action(id, action.custom_id, remix, mask),
    onSuccess: () => { setDialog(null); setRegion(null); setActionError(''); qc.invalidateQueries({ queryKey: ['jobs'] }) },
    onError: (e) => setActionError(e.message),
  })
  const toAsset = useMutation({
    mutationFn: (role: 'images' | 'srefs') => api.assetFromImage(id, enlarged ?? undefined).then((a) => ({ role, a })),
    onSuccess: ({ role, a }) => navigate('/', { state: { [role]: [a] } satisfies CreateState }),
  })

  if (error) return <p className="text-red-400">{error.message}</p>
  if (!image) return <p className="text-muted">…</p>

  function onAction(action: Action) {
    setActionError('')
    if (action.needs_mask) return setRegion(action)
    if (action.needs_input) return setDialog({ action, text: `${image!.prompt} --zoom 2` })
    if (action.remix) return setDialog({ action, text: image!.prompt })
    run.mutate({ action })
  }

  const shown = enlarged && image.quadrants[enlarged - 1] ? image.quadrants[enlarged - 1] : image.url

  return (
    <div className="mx-auto flex max-w-5xl flex-col gap-4 lg:flex-row">
      <div className="lg:w-3/5">
        <div className="relative overflow-hidden rounded-xl bg-panel">
          <img src={shown} alt={image.prompt} className="w-full" style={{ aspectRatio: `${image.width} / ${image.height}` }} />
          {image.kind === 'grid' && enlarged === null && (
            <div className="absolute inset-0 grid grid-cols-2 grid-rows-2">
              {[1, 2, 3, 4].map((n) => (
                <button key={n} className="hover:bg-white/5" title={t.detail.quadrant(n)} onClick={() => setEnlarged(n)} />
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
            <button className="btn btn-sm" onClick={() => { navigator.clipboard.writeText(image.prompt); setCopied(true) }}>
              {copied ? t.detail.copied : t.detail.copy}
            </button>
            <button className="btn btn-sm" onClick={() => navigate('/', { state: { text: image.prompt_original || image.prompt, params: image.params } satisfies CreateState })}>
              {t.detail.reuse}
            </button>
            <button className="btn btn-sm" onClick={() => favorite.mutate(!image.favorite)}>
              {image.favorite ? `★ ${t.detail.unfavorite}` : `☆ ${t.detail.favorite}`}
            </button>
            <a className="btn btn-sm" href={`${image.url}?download=1`}>{t.detail.download}</a>
            {image.deleted ? (
              <>
                <button className="btn btn-sm" onClick={() => restore.mutate()}>{t.detail.restore}</button>
                <button className="btn btn-sm text-red-300" onClick={() => confirm(t.detail.confirmDelete) && forever.mutate()}>{t.detail.deleteForever}</button>
              </>
            ) : (
              <button className="btn btn-sm text-red-300" onClick={() => trash.mutate()}>{t.detail.delete}</button>
            )}
          </div>
          <div className="flex flex-wrap gap-2">
            <button className="btn btn-sm" onClick={() => toAsset.mutate('images')}>{t.detail.asImage}{enlarged ? ` (${enlarged})` : ''}</button>
            <button className="btn btn-sm" onClick={() => toAsset.mutate('srefs')}>{t.detail.asSref}{enlarged ? ` (${enlarged})` : ''}</button>
          </div>
          {(image.prompt_translated || image.prompt_improved) && (
            <details className="text-xs text-muted">
              <summary className="cursor-pointer">{t.detail.original}</summary>
              <p className="mt-1">{image.prompt_original}</p>
              {image.prompt_translated && <p className="mt-1"><b>{t.detail.translated}:</b> {image.prompt_translated}</p>}
              {image.prompt_improved && <p className="mt-1"><b>{t.detail.improved}:</b> {image.prompt_improved}</p>}
            </details>
          )}
        </div>

        <div className="card">
          <span className="label">{t.detail.actions}</span>
          <ActionButtons image={image} onAction={onAction} />
          {!image.deleted && (
            <button className="mt-3 text-xs text-muted hover:text-accent" title={t.detail.refreshHint} disabled={reshow.isPending} onClick={() => reshow.mutate()}>
              ↻ {t.detail.refreshButtons}
            </button>
          )}
          {reshow.error && <p className="mt-1 text-xs text-red-400">{reshow.error.message}</p>}
          {run.isPending && <p className="mt-2 text-xs text-muted">…</p>}
          {actionError && !dialog && !region && <p className="mt-2 text-sm text-red-400">{actionError}</p>}
        </div>

        {(image.parent || image.children.length > 0) && (
          <div className="card flex flex-col gap-3">
            {image.parent && (
              <div>
                <span className="label">{t.detail.parent}</span>
                <Link to={`/bild/${image.parent.id}`} className="inline-block w-20">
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

      <Dialog open={region !== null} onClose={() => setRegion(null)} title={t.region.title} wide>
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
        title={dialog?.action.needs_input ? t.detail.zoomTitle : `${t.detail.remixTitle} – ${dialog?.action.label ?? ''}`}
      >
        {dialog && (
          <form
            className="flex flex-col gap-3"
            onSubmit={(e) => {
              e.preventDefault()
              const unchanged = dialog.text.trim() === image.prompt.trim()
              run.mutate({ action: dialog.action, remix: unchanged && !dialog.action.needs_input ? null : dialog.text })
            }}
          >
            <textarea className="input min-h-28" value={dialog.text} onChange={(e) => setDialog({ ...dialog, text: e.target.value })} autoFocus />
            <p className="text-xs text-muted">{dialog.action.needs_input ? t.detail.zoomHint : t.detail.remixHint}</p>
            {actionError && <p className="text-sm text-red-400">{actionError}</p>}
            <div className="flex justify-end gap-2">
              <button type="button" className="btn" onClick={() => setDialog(null)}>{t.detail.cancel}</button>
              <button className="btn-primary" disabled={run.isPending}>{t.detail.send}</button>
            </div>
          </form>
        )}
      </Dialog>
    </div>
  )
}
