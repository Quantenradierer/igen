import { useQuery } from '@tanstack/react-query'
import { useRef, useState } from 'react'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import type { Asset } from '../lib/types'
import Dialog from './Dialog'

/** A list of input images with upload / URL / gallery sources. */
export default function AssetPicker({ label, assets, onChange, max }: {
  label: string
  assets: Asset[]
  onChange: (a: Asset[]) => void
  max: number
}) {
  const fileRef = useRef<HTMLInputElement>(null)
  const [url, setUrl] = useState('')
  const [showUrl, setShowUrl] = useState(false)
  const [picking, setPicking] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const full = assets.length >= max

  async function add(promise: Promise<Asset | Asset[]>) {
    setBusy(true)
    setError('')
    try {
      const result = await promise
      onChange([...assets, ...(Array.isArray(result) ? result : [result])].slice(0, max))
    } catch (e) {
      setError((e as Error).message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div>
      <span className="label">{label}</span>
      <div className="flex flex-wrap items-center gap-2">
        {assets.map((a) => (
          <div key={a.id} className="group relative h-16 w-16 overflow-hidden rounded-lg border border-line">
            <img src={a.url} alt="" className="h-full w-full object-cover" />
            <button
              type="button"
              title={t.assets.remove}
              className="absolute top-0 right-0 bg-black/70 px-1 text-xs"
              onClick={() => onChange(assets.filter((x) => x.id !== a.id))}
            >
              ✕
            </button>
          </div>
        ))}
        {!full && (
          <>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => fileRef.current?.click()}>⬆ {t.assets.upload}</button>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setShowUrl(!showUrl)}>🔗 {t.assets.url}</button>
            <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setPicking(true)}>▦ {t.assets.gallery}</button>
          </>
        )}
        {busy && <span className="text-xs text-muted">…</span>}
      </div>
      {showUrl && !full && (
        <div className="mt-2 flex gap-2">
          <input className="input" value={url} placeholder={t.assets.urlPlaceholder} onChange={(e) => setUrl(e.target.value)} />
          <button
            type="button"
            className="btn"
            disabled={!url}
            onClick={() => { add(api.assetFromUrl(url)); setUrl(''); setShowUrl(false) }}
          >
            {t.assets.add}
          </button>
        </div>
      )}
      {error && <p className="mt-1 text-xs text-red-400">{error}</p>}
      <input
        ref={fileRef}
        type="file"
        accept="image/*"
        multiple
        hidden
        onChange={(e) => {
          const files = Array.from(e.target.files ?? []).slice(0, max - assets.length)
          if (files.length) add(Promise.all(files.map(api.uploadAsset)))
          e.target.value = ''
        }}
      />
      <GalleryPicker
        open={picking}
        onClose={() => setPicking(false)}
        onPick={(imageId, quadrant) => { setPicking(false); add(api.assetFromImage(imageId, quadrant)) }}
      />
    </div>
  )
}

function GalleryPicker({ open, onClose, onPick }: {
  open: boolean
  onClose: () => void
  onPick: (imageId: number, quadrant?: number) => void
}) {
  const { data } = useQuery({ queryKey: ['images', 'picker'], queryFn: () => api.images({}), enabled: open })
  return (
    <Dialog open={open} onClose={onClose} title={t.assets.pickTitle}>
      <div className="grid max-h-[60vh] grid-cols-3 gap-2 overflow-y-auto sm:grid-cols-4">
        {data?.items.map((img) =>
          img.kind === 'grid' && img.quadrants.length === 4 ? (
            <div key={img.id} className="grid grid-cols-2 gap-px overflow-hidden rounded-lg">
              {img.quadrants.map((q, i) => (
                <button key={q} type="button" onClick={() => onPick(img.id, i + 1)}>
                  <img src={q} alt="" className="aspect-square w-full object-cover hover:opacity-80" />
                </button>
              ))}
            </div>
          ) : (
            <button key={img.id} type="button" onClick={() => onPick(img.id)}>
              <img src={img.thumbnail} alt="" className="aspect-square w-full rounded-lg object-cover hover:opacity-80" />
            </button>
          ),
        )}
      </div>
    </Dialog>
  )
}
