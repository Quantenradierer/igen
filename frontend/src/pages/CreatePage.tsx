import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useMe } from '../App'
import AssetPicker from '../components/AssetPicker'
import ParamForm from '../components/ParamForm'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import { cleanParams } from '../lib/params'
import type { Asset, Params } from '../lib/types'

/** State another page can hand over via navigate('/', { state }). */
export type CreateState = { text?: string; params?: Params; images?: Asset[]; srefs?: Asset[] }

type Suggestion = { kind: 'translate' | 'improve'; text: string }

function useDebounced<T>(value: T, ms: number): T {
  const [debounced, setDebounced] = useState(value)
  useEffect(() => {
    const id = setTimeout(() => setDebounced(value), ms)
    return () => clearTimeout(id)
  }, [value, ms])
  return debounced
}

export default function CreatePage() {
  const me = useMe()
  const qc = useQueryClient()
  const location = useLocation()
  const navigate = useNavigate()
  const handed = (location.state ?? {}) as CreateState
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const presets = useQuery({ queryKey: ['presets'], queryFn: api.presets })

  const [text, setText] = useState(handed.text ?? '')
  const [original, setOriginal] = useState('')
  const [translated, setTranslated] = useState('')
  const [improved, setImproved] = useState('')
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null)
  const [params, setParams] = useState<Params>(handed.params ?? {})
  const [images, setImages] = useState<Asset[]>(handed.images ?? [])
  const [srefs, setSrefs] = useState<Asset[]>(handed.srefs ?? [])
  const [oref, setOref] = useState<Asset[]>([])
  const [error, setError] = useState('')
  const initialised = useRef(Boolean(handed.params))

  // Start from the user's defaults once they are loaded.
  useEffect(() => {
    if (!initialised.current && settings.data) {
      setParams(settings.data.defaults)
      initialised.current = true
    }
  }, [settings.data])

  // Clear handed-over state so a reload starts fresh.
  useEffect(() => {
    if (location.state) navigate('.', { replace: true, state: null })
  }, [location.state, navigate])

  const previewInput = useDebounced(
    { text, params: cleanParams(params), image_count: images.length, sref_count: srefs.length, oref: oref.length > 0 },
    300,
  )
  const preview = useQuery({
    queryKey: ['preview', previewInput],
    queryFn: () => api.preview(previewInput),
    enabled: Boolean(previewInput.text.trim() || previewInput.image_count),
    placeholderData: (prev) => prev,
  })

  const llm = useMutation({
    mutationFn: async (kind: Suggestion['kind']) => {
      const res = kind === 'translate' ? await api.translate(text) : await api.improve(text)
      return { kind, text: res.text }
    },
    onSuccess: setSuggestion,
    onError: (e) => setError(e.message),
  })

  const submit = useMutation({
    mutationFn: () =>
      api.imagine({
        text,
        prompt_original: original || text,
        prompt_translated: translated,
        prompt_improved: improved,
        params: cleanParams(params),
        image_asset_ids: images.map((a) => a.id),
        sref_asset_ids: srefs.map((a) => a.id),
        oref_asset_id: oref[0]?.id ?? null,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['jobs'] })
      setOriginal('')
      setTranslated('')
      setImproved('')
    },
    onError: (e) => setError(e.message),
  })

  function accept() {
    if (!suggestion) return
    if (!original) setOriginal(text)
    if (suggestion.kind === 'translate') setTranslated(suggestion.text)
    else setImproved(suggestion.text)
    setText(suggestion.text)
    setSuggestion(null)
  }

  function onSubmit() {
    setError('')
    if (suggestion) return setError(t.create.needsSuggestion)
    const s = settings.data
    // Defaults "translate"/"improve" mean: produce a suggestion first, the user then decides.
    if (s?.translate_default && !translated) return llm.mutate('translate')
    if (s?.improve_default && !improved) return llm.mutate('improve')
    submit.mutate()
  }

  const canSubmit = Boolean(text.trim() || images.length) && !submit.isPending && !preview.data?.errors.length

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <div className="card flex flex-col gap-3">
        <label>
          <span className="label">{t.create.prompt}</span>
          <textarea
            className="input min-h-28 resize-y"
            value={text}
            placeholder={t.create.placeholder}
            onChange={(e) => { setText(e.target.value); setTranslated(''); setImproved('') }}
            onKeyDown={(e) => { if (e.key === 'Enter' && (e.metaKey || e.ctrlKey)) onSubmit() }}
          />
        </label>
        <div className="flex flex-wrap gap-2">
          <button className="btn btn-sm" disabled={!text.trim() || llm.isPending} onClick={() => llm.mutate('translate')}>
            🌐 {t.create.translate}
          </button>
          <button className="btn btn-sm" disabled={!text.trim() || llm.isPending} onClick={() => llm.mutate('improve')}>
            ✨ {t.create.improve}
          </button>
          {llm.isPending && <span className="text-xs text-muted">…</span>}
          {!!presets.data?.length && (
            <select
              className="input w-auto py-1 text-xs"
              value=""
              onChange={(e) => e.target.value && setText(`${text.trimEnd()} --${e.target.value}`)}
            >
              <option value="">{t.create.preset}</option>
              {presets.data.map((p) => <option key={p.id} value={p.name}>--{p.name}</option>)}
            </select>
          )}
        </div>
        {suggestion && (
          <div className="rounded-lg border border-accent/50 bg-bg p-3 text-sm">
            <div className="label">{t.create.suggestion}</div>
            <textarea
              className="input min-h-20"
              value={suggestion.text}
              onChange={(e) => setSuggestion({ ...suggestion, text: e.target.value })}
            />
            <div className="mt-2 flex gap-2">
              <button className="btn-primary btn-sm" onClick={accept}>{t.create.accept}</button>
              <button className="btn btn-sm" onClick={() => {
                if (suggestion.kind === 'translate') setTranslated(text)
                else setImproved(text)
                setSuggestion(null)
              }}>
                {t.create.discard}
              </button>
            </div>
          </div>
        )}
      </div>

      <div className="card grid gap-4 sm:grid-cols-3">
        <AssetPicker label={t.create.images} assets={images} onChange={setImages} max={5} />
        <AssetPicker label={t.create.sref} assets={srefs} onChange={setSrefs} max={5} />
        <AssetPicker label={t.create.oref} assets={oref} onChange={setOref} max={1} />
      </div>

      <div className="card">
        <span className="label">{t.create.params}</span>
        <ParamForm params={params} onChange={setParams} canTurbo={Boolean(me.data?.can_turbo)} />
      </div>

      <div className="card flex flex-col gap-3">
        <div>
          <span className="label">{t.create.finalPrompt}</span>
          <code className="block min-h-6 text-sm break-words whitespace-pre-wrap text-accent">{preview.data?.prompt}</code>
          {preview.data?.errors.map((e) => <p key={e} className="text-sm text-red-400">{e}</p>)}
          {preview.data?.warnings.map((w) => <p key={w} className="text-sm text-amber-400">⚠ {w}</p>)}
        </div>
        {error && <p className="text-sm text-red-400">{error}</p>}
        <button className="btn-primary py-3" disabled={!canSubmit} onClick={onSubmit}>
          {submit.isPending ? t.create.sending : t.create.submit}
        </button>
      </div>
    </div>
  )
}
