import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { t } from '../i18n/de'
import { api, type ImageFilters } from '../lib/api'
import { ASPECT_RATIOS } from '../lib/params'

const PAGE_SIZE = 40

export default function GalleryPage({ trash = false }: { trash?: boolean }) {
  const [filters, setFilters] = useState<ImageFilters>({})
  const [search, setSearch] = useState('')
  const qc = useQueryClient()
  const query = useInfiniteQuery({
    queryKey: ['images', { ...filters, trash }],
    queryFn: ({ pageParam }) => api.images({ ...filters, trash, page: pageParam }),
    initialPageParam: 1,
    getNextPageParam: (last, pages) => (pages.length * PAGE_SIZE < last.count ? pages.length + 1 : undefined),
  })
  const restore = useMutation({
    mutationFn: api.restore,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['images'] }),
  })
  const empty = useMutation({
    mutationFn: api.emptyTrash,
    onSuccess: () => qc.invalidateQueries({ queryKey: ['images'] }),
  })
  const images = query.data?.pages.flatMap((p) => p.items) ?? []
  const set = (patch: ImageFilters) => setFilters({ ...filters, ...patch })

  return (
    <div className="flex flex-col gap-4">
      {trash ? (
        <div className="flex items-center justify-between">
          <h1 className="text-lg font-semibold">{t.nav.trash}</h1>
          <div className="flex items-center gap-3">
            <span className="text-xs text-muted">{t.trash.hint}</span>
            {images.length > 0 && (
              <button className="btn btn-sm text-red-300" disabled={empty.isPending} onClick={() => confirm(t.trash.confirmEmpty) && empty.mutate()}>
                {t.trash.emptyNow}
              </button>
            )}
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          <form className="min-w-48 flex-1" onSubmit={(e) => { e.preventDefault(); set({ search }) }}>
            <input className="input" type="search" value={search} placeholder={t.gallery.search} onChange={(e) => setSearch(e.target.value)} onBlur={() => set({ search })} />
          </form>
          <button className={`btn ${filters.favorite ? 'border-accent text-accent' : ''}`} onClick={() => set({ favorite: !filters.favorite })}>
            ★ {t.gallery.favorites}
          </button>
          <select className="input w-auto" value={filters.kind ?? ''} onChange={(e) => set({ kind: e.target.value || undefined })}>
            <option value="">{t.gallery.all}</option>
            <option value="grid">{t.gallery.grids}</option>
            <option value="single">{t.gallery.singles}</option>
          </select>
          <select className="input w-auto" value={filters.ar ?? ''} onChange={(e) => set({ ar: e.target.value || undefined })}>
            <option value="">--ar</option>
            {ASPECT_RATIOS.map((a) => <option key={a}>{a}</option>)}
          </select>
          <select className="input w-auto" value={filters.version ?? ''} onChange={(e) => set({ version: e.target.value || undefined })}>
            <option value="">--v</option>
            {['7', '6.1', '6', 'niji 6'].map((v) => <option key={v}>{v}</option>)}
          </select>
          <Link className="btn" to="/papierkorb">🗑</Link>
        </div>
      )}

      {query.isSuccess && !images.length && <p className="text-muted">{trash ? t.trash.empty : t.gallery.empty}</p>}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
        {images.map((img) => (
          <div key={img.id} className="group relative overflow-hidden rounded-lg bg-panel">
            <Link to={`/bild/${img.id}`}>
              <img src={img.thumbnail} alt={img.prompt} loading="lazy" className="aspect-square w-full object-cover transition group-hover:scale-[1.02]" />
            </Link>
            {img.favorite && <span className="absolute top-1 left-1 text-amber-300">★</span>}
            {img.kind === 'single' && <span className="absolute top-1 right-1 rounded bg-black/60 px-1 text-[10px]">1×</span>}
            {trash && (
              <button className="btn btn-sm absolute right-1 bottom-1" onClick={() => restore.mutate(img.id)}>{t.detail.restore}</button>
            )}
          </div>
        ))}
      </div>

      {query.hasNextPage && (
        <button className="btn self-center" disabled={query.isFetchingNextPage} onClick={() => query.fetchNextPage()}>
          {t.gallery.more}
        </button>
      )}
    </div>
  )
}
