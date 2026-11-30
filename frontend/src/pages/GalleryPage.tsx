import { useInfiniteQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { Link, useSearchParams } from 'react-router'
import Icon from '../components/Icon'
import { t } from '../i18n/de'
import { api, type ImageFilters } from '../lib/api'
import { ASPECT_RATIOS } from '../lib/params'

const PAGE_SIZE = 40

export default function GalleryPage({ trash = false }: { trash?: boolean }) {
  // Filters live in the URL so "back" from an image restores them.
  const [params, setParams] = useSearchParams()
  const filters: ImageFilters = {
    search: params.get('q') ?? undefined,
    favorite: params.get('fav') === '1' || undefined,
    kind: params.get('kind') ?? undefined,
    ar: params.get('ar') ?? undefined,
    version: params.get('v') ?? undefined,
  }
  const [search, setSearch] = useState(filters.search ?? '')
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
  const set = (patch: ImageFilters) => {
    const next = { ...filters, ...patch }
    const q: Record<string, string> = {}
    if (next.search) q.q = next.search
    if (next.favorite) q.fav = '1'
    if (next.kind) q.kind = next.kind
    if (next.ar) q.ar = next.ar
    if (next.version) q.v = next.version
    setParams(q, { replace: true })
  }

  const filtered = Boolean(filters.search || filters.favorite || filters.kind || filters.ar || filters.version)

  // Load the next page automatically when the end of the list scrolls into view (the button stays as fallback).
  const sentinel = useRef<HTMLDivElement>(null)
  const { hasNextPage, isFetchingNextPage, fetchNextPage } = query
  useEffect(() => {
    const el = sentinel.current
    if (!el || !hasNextPage) return
    const observer = new IntersectionObserver(
      ([entry]) => { if (entry.isIntersecting && !isFetchingNextPage) fetchNextPage() },
      { rootMargin: '600px' },
    )
    observer.observe(el)
    return () => observer.disconnect()
  }, [hasNextPage, isFetchingNextPage, fetchNextPage])

  // URL changed from outside (e.g. nav link without ?q): follow it.
  useEffect(() => setSearch(filters.search ?? ''), [filters.search])

  // Search as you type (debounced).
  useEffect(() => {
    if (search === (filters.search ?? '')) return
    const id = setTimeout(() => set({ search: search || undefined }), 400)
    return () => clearTimeout(id)
  }, [search, filters.search])

  return (
    <div className="flex flex-col gap-4">
      {trash ? (
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h1 className="text-lg font-semibold">{t.nav.trash}</h1>
          <div className="flex flex-wrap items-center gap-3">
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
          <form role="search" className="min-w-full flex-1 sm:min-w-48" onSubmit={(e) => { e.preventDefault(); set({ search: search || undefined }) }}>
            <input
              className="input"
              type="search"
              aria-label={t.gallery.search}
              enterKeyHint="search"
              autoCapitalize="none"
              autoCorrect="off"
              value={search}
              placeholder={t.gallery.search}
              onChange={(e) => setSearch(e.target.value)}
            />
          </form>
          <button aria-pressed={Boolean(filters.favorite)} className={`btn ${filters.favorite ? 'border-accent text-accent' : ''}`} onClick={() => set({ favorite: !filters.favorite || undefined })}>
            ★ {t.gallery.favorites}
          </button>
          <select aria-label={t.gallery.type} className="input w-auto" value={filters.kind ?? ''} onChange={(e) => set({ kind: e.target.value || undefined })}>
            <option value="">{t.gallery.all}</option>
            <option value="grid">{t.gallery.grids}</option>
            <option value="single">{t.gallery.singles}</option>
          </select>
          <select aria-label={t.gallery.format} className="input w-auto" value={filters.ar ?? ''} onChange={(e) => set({ ar: e.target.value || undefined })}>
            <option value="">{t.gallery.anyFormat}</option>
            {ASPECT_RATIOS.map((a) => <option key={a}>{a}</option>)}
          </select>
          <select aria-label={t.gallery.version} className="input w-auto" value={filters.version ?? ''} onChange={(e) => set({ version: e.target.value || undefined })}>
            <option value="">{t.gallery.anyVersion}</option>
            {['7', '6.1', '6', 'niji 6'].map((v) => <option key={v}>{v}</option>)}
          </select>
          <Link className="btn" to="/papierkorb" aria-label={t.nav.trash} title={t.nav.trash}><Icon name="trash" /></Link>
        </div>
      )}

      {query.isPending && (
        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4" aria-busy="true" aria-label={t.common.loading}>
          {Array.from({ length: 8 }, (_, i) => <div key={i} className="aspect-square animate-pulse rounded-lg bg-panel" />)}
        </div>
      )}
      {query.isError && (
        <div className="flex items-center gap-3">
          <p className="text-red-400">{query.error.message}</p>
          <button className="btn btn-sm" onClick={() => query.refetch()}>{t.common.retry}</button>
        </div>
      )}
      {query.isSuccess && !images.length && (
        <div className="flex flex-col items-start gap-3 py-6">
          <p className="text-muted">{trash ? t.trash.empty : filtered ? t.gallery.noMatch : t.gallery.empty}</p>
          {!trash && (filtered
            ? <button className="btn" onClick={() => { setSearch(''); setParams({}, { replace: true }) }}>{t.gallery.resetFilters}</button>
            : <Link className="btn-primary" to="/">{t.gallery.createFirst}</Link>)}
        </div>
      )}

      <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">
        {images.map((img) => (
          <div key={img.id} className="group relative overflow-hidden rounded-lg bg-panel">
            <Link to={`/bild/${img.id}`}>
              <img src={img.thumbnail} alt={img.prompt} loading="lazy" className="aspect-square w-full object-cover transition group-hover:scale-[1.02]" />
            </Link>
            {img.favorite && <span className="pointer-events-none absolute top-1 left-1 text-amber-300 drop-shadow" title={t.gallery.favorites} aria-hidden="true">★</span>}
            {img.kind === 'single' && <span className="pointer-events-none absolute top-1 right-1 rounded bg-black/60 px-1 text-[10px]" title={t.gallery.singles} aria-hidden="true">1×</span>}
            {trash && (
              <button className="btn btn-sm absolute right-1 bottom-1" onClick={() => restore.mutate(img.id)}>{t.detail.restore}</button>
            )}
          </div>
        ))}
      </div>

      {hasNextPage && (
        <div ref={sentinel} className="self-center">
          <button className="btn" disabled={isFetchingNextPage} onClick={() => fetchNextPage()}>
            {isFetchingNextPage ? t.common.loading : t.gallery.more}
          </button>
        </div>
      )}
    </div>
  )
}
