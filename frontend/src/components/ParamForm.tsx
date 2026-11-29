import { useState } from 'react'
import { t } from '../i18n/de'
import { ADVANCED_FIELDS, BASIC_FIELDS, displayValue, type Field } from '../lib/params'
import type { Params } from '../lib/types'

function FieldInput({ field, params, onChange }: { field: Field; params: Params; onChange: (p: Params) => void }) {
  const value = displayValue(params, field.key)
  const set = (v: unknown) => onChange({ ...params, [field.key]: v })
  if (field.type === 'bool') {
    return (
      <label className="flex items-center gap-2 text-sm">
        <input type="checkbox" checked={Boolean(value)} onChange={(e) => set(e.target.checked)} className="accent-accent" />
        {field.label}
      </label>
    )
  }
  return (
    <label className="block">
      <span className="label">{field.label}</span>
      {field.type === 'select' ? (
        <select className="input" value={String(value)} onChange={(e) => set(e.target.value)}>
          {field.options.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
        </select>
      ) : field.type === 'number' ? (
        <input
          className="input"
          type="number"
          inputMode="decimal"
          min={field.min}
          max={field.max}
          step={field.step ?? 1}
          value={String(value)}
          placeholder={field.hint}
          onChange={(e) => set(e.target.value === '' ? '' : Number(e.target.value))}
        />
      ) : (
        <input className="input" value={String(value)} placeholder={field.placeholder} onChange={(e) => set(e.target.value)} />
      )}
    </label>
  )
}

export default function ParamForm({
  params,
  onChange,
  canTurbo,
  showMode = true,
}: {
  params: Params
  onChange: (p: Params) => void
  canTurbo: boolean
  showMode?: boolean
}) {
  const [advanced, setAdvanced] = useState(false)
  const modes: ('fast' | 'turbo')[] = canTurbo ? ['fast', 'turbo'] : ['fast']
  return (
    <div className="flex flex-col gap-3">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {BASIC_FIELDS.filter((f) => f.type !== 'bool').map((f) => <FieldInput key={f.key} field={f} params={params} onChange={onChange} />)}
      </div>
      <div className="flex flex-wrap items-center gap-4">
        {BASIC_FIELDS.filter((f) => f.type === 'bool').map((f) => <FieldInput key={f.key} field={f} params={params} onChange={onChange} />)}
        {showMode && (
          <div className="flex items-center gap-1 text-sm">
            <span className="text-muted">{t.create.mode}:</span>
            {[{ v: '', l: 'Standard' }, ...modes.map((m) => ({ v: m, l: t.modes[m] }))].map(({ v, l }) => (
              <button
                key={v}
                type="button"
                className={`btn btn-sm ${(params.mode ?? '') === v ? 'border-accent text-accent' : ''}`}
                onClick={() => onChange({ ...params, mode: (v || undefined) as Params['mode'] })}
              >
                {l}
              </button>
            ))}
          </div>
        )}
        <button type="button" className="ml-auto text-sm text-accent" onClick={() => setAdvanced(!advanced)}>
          {t.create.advanced} {advanced ? '▾' : '▸'}
        </button>
      </div>
      {advanced && (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
          {ADVANCED_FIELDS.map((f) => <FieldInput key={f.key} field={f} params={params} onChange={onChange} />)}
        </div>
      )}
    </div>
  )
}
