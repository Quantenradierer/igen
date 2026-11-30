import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { useMe } from '../App'
import Icon from '../components/Icon'
import ParamForm from '../components/ParamForm'
import { t } from '../i18n/de'
import { api } from '../lib/api'
import { cleanParams } from '../lib/params'
import type { Params, Preset } from '../lib/types'

function PresetRow({ preset, onSaved }: { preset: Preset | null; onSaved: () => void }) {
  const [name, setName] = useState(preset?.name ?? '')
  const [params, setParams] = useState(preset?.params ?? '')
  const save = useMutation({
    mutationFn: () => (preset ? api.updatePreset({ ...preset, name, params }) : api.createPreset({ name, params })),
    onSuccess: () => { onSaved(); if (!preset) { setName(''); setParams('') } },
  })
  const remove = useMutation({ mutationFn: () => api.deletePreset(preset!.id), onSuccess: onSaved })
  const noAuto = { autoCapitalize: 'none', autoCorrect: 'off', spellCheck: false } as const
  const dirty = !preset || name !== preset.name || params !== preset.params
  return (
    <div>
      <div className="flex flex-wrap gap-2 sm:flex-nowrap">
        <input className="input w-full sm:w-32" aria-label={t.settings.name} {...noAuto} value={name} placeholder={t.settings.name} onChange={(e) => setName(e.target.value)} />
        <input className="input min-w-0 flex-1" aria-label={t.settings.presetParams} {...noAuto} value={params} placeholder="--ar 16:9 --s 400" onChange={(e) => setParams(e.target.value)} />
        {dirty && <button className="btn" disabled={!name || !params} onClick={() => save.mutate()}>{preset ? t.settings.save : t.settings.add}</button>}
        {preset && (
          <button
            className="btn text-red-300"
            aria-label={t.settings.deletePreset(preset.name)}
            title={t.settings.deletePreset(preset.name)}
            onClick={() => confirm(t.settings.confirmDeletePreset(preset.name)) && remove.mutate()}
          >
            ✕
          </button>
        )}
      </div>
      {save.error && <p className="text-xs text-red-400">{save.error.message}</p>}
    </div>
  )
}

export default function SettingsPage() {
  const me = useMe()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const settings = useQuery({ queryKey: ['settings'], queryFn: api.settings })
  const presets = useQuery({ queryKey: ['presets'], queryFn: api.presets })
  const [defaults, setDefaults] = useState<Params>({})
  const [suffix, setSuffix] = useState('')
  const [translate, setTranslate] = useState(false)
  const [improve, setImprove] = useState(false)

  useEffect(() => {
    if (!settings.data) return
    setDefaults(settings.data.defaults)
    setSuffix(settings.data.suffix)
    setTranslate(settings.data.translate_default)
    setImprove(settings.data.improve_default)
  }, [settings.data])

  const save = useMutation({
    mutationFn: () => api.saveSettings({ defaults: cleanParams(defaults), suffix, translate_default: translate, improve_default: improve }),
    onSuccess: (data) => qc.setQueryData(['settings'], data),
  })
  const stored = settings.data
  const dirty = Boolean(stored) && (
    JSON.stringify(cleanParams(defaults)) !== JSON.stringify(cleanParams(stored!.defaults))
    || suffix !== stored!.suffix || translate !== stored!.translate_default || improve !== stored!.improve_default
  )
  const logout = useMutation({
    mutationFn: api.logout,
    onSuccess: () => { qc.clear(); navigate('/anmelden', { replace: true }) },
  })

  return (
    <div className="mx-auto flex max-w-3xl flex-col gap-4">
      <h1 className="sr-only">{t.nav.settings}</h1>
      <Link to="/info" className="card flex items-center justify-between gap-3 hover:border-accent/60">
        <span>
          <span className="block font-semibold">{t.nav.info}</span>
          <span className="text-xs text-muted">{t.settings.info}</span>
        </span>
        <span aria-hidden="true" className="text-muted">›</span>
      </Link>
      {settings.isPending && <p className="text-muted" aria-busy="true">{t.common.loading}</p>}
      {settings.isError && (
        <div className="card flex flex-col items-start gap-3">
          <p className="text-red-400" role="alert">{settings.error.message}</p>
          <button className="btn" onClick={() => settings.refetch()}>{t.common.retry}</button>
        </div>
      )}
      {/* Only once loaded: edits made before the stored values arrive would be overwritten. */}
      {settings.isSuccess && <div className="card flex flex-col gap-4">
        <div>
          <h2 className="font-semibold">{t.settings.defaults}</h2>
          <p className="text-xs text-muted">{t.settings.defaultsHint}</p>
        </div>
        <ParamForm params={defaults} onChange={setDefaults} canTurbo={Boolean(me.data?.can_turbo)} />
        <label>
          <span className="label">{t.settings.suffix}</span>
          <input className="input" autoCapitalize="none" autoCorrect="off" spellCheck={false} value={suffix} onChange={(e) => setSuffix(e.target.value)} />
          <span className="text-xs text-muted">{t.settings.suffixHint}</span>
        </label>
        <label className="flex items-center gap-2 text-sm pointer-coarse:min-h-11">
          <input type="checkbox" className="accent-accent" checked={translate} onChange={(e) => setTranslate(e.target.checked)} />
          {t.settings.translateDefault}
        </label>
        <label className="flex items-center gap-2 text-sm pointer-coarse:min-h-11">
          <input type="checkbox" className="accent-accent" checked={improve} onChange={(e) => setImprove(e.target.checked)} />
          {t.settings.improveDefault}
        </label>
        <div className="flex items-center gap-3">
          <button className="btn-primary" disabled={save.isPending || !dirty} onClick={() => save.mutate()}>{t.settings.save}</button>
          {dirty ? <span className="text-sm text-amber-400">{t.settings.unsaved}</span>
            : save.isSuccess && <span className="text-sm text-muted" role="status">✓ {t.settings.saved}</span>}
          {save.error && <span className="text-sm text-red-400" role="alert">{save.error.message}</span>}
        </div>
      </div>}

      <div className="card flex flex-col gap-2">
        <h2 className="font-semibold">{t.settings.presets}</h2>
        <p className="text-xs text-muted">{t.settings.presetsHint}</p>
        {presets.data?.map((p) => <PresetRow key={`${p.id}-${p.name}-${p.params}`} preset={p} onSaved={() => presets.refetch()} />)}
        <PresetRow preset={null} onSaved={() => presets.refetch()} />
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link className="btn" to="/papierkorb"><Icon name="trash" className="h-4 w-4" /> {t.nav.trash}</Link>
        <button className="btn" disabled={logout.isPending} onClick={() => logout.mutate()}>{t.settings.logout} ({me.data?.username})</button>
        {logout.error && <p className="w-full text-sm text-red-400" role="alert">{logout.error.message}</p>}
      </div>
    </div>
  )
}
