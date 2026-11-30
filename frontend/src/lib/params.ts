import type { Params } from './types'

export type Field =
  | { key: keyof Params; label: string; type: 'select'; options: { value: string; label: string }[]; hint?: string }
  | { key: keyof Params; label: string; type: 'number'; min: number; max: number; step?: number; hint?: string }
  | { key: keyof Params; label: string; type: 'bool'; hint?: string }
  | { key: keyof Params; label: string; type: 'text'; placeholder?: string; hint?: string }

const opt = (values: string[], empty = 'Standard') => [
  { value: '', label: empty },
  ...values.map((v) => ({ value: v, label: v })),
]

export const ASPECT_RATIOS = ['1:1', '2:3', '3:2', '3:4', '4:3', '4:5', '5:4', '9:16', '16:9', '21:9']

export const BASIC_FIELDS: Field[] = [
  { key: 'version', label: 'Version', type: 'select', options: opt(['7', '6.1', '6', '5.2', 'niji 6', 'niji 5']) },
  { key: 'ar', label: 'Seitenverhältnis', type: 'select', options: opt(ASPECT_RATIOS) },
  { key: 'stylize', label: 'Stylize', type: 'number', min: 0, max: 1000, hint: '0–1000 (100)' },
  { key: 'chaos', label: 'Chaos', type: 'number', min: 0, max: 100, hint: '0–100' },
  { key: 'style_raw', label: 'Style raw', type: 'bool' },
]

export const ADVANCED_FIELDS: Field[] = [
  { key: 'weird', label: 'Weird', type: 'number', min: 0, max: 3000 },
  { key: 'quality', label: 'Qualität', type: 'select', options: opt(['0.5', '1', '2', '4']) },
  { key: 'exp', label: 'Experimental (--exp)', type: 'number', min: 0, max: 100 },
  { key: 'seed', label: 'Seed', type: 'number', min: 0, max: 4294967295 },
  { key: 'iw', label: 'Bildgewicht (--iw)', type: 'number', min: 0, max: 3, step: 0.25 },
  { key: 'sw', label: 'Stilgewicht (--sw)', type: 'number', min: 0, max: 1000 },
  { key: 'ow', label: 'Omni-Gewicht (--ow)', type: 'number', min: 1, max: 1000 },
  { key: 'sref_codes', label: 'Stil-Codes (--sref)', type: 'text', placeholder: 'z. B. 1234567 random' },
  { key: 'personalize', label: 'Personalisierung (--p)', type: 'text', placeholder: 'leer = aus, „ja“ = Standard, oder Codes' },
  { key: 'no', label: 'Ohne (--no)', type: 'text', placeholder: 'z. B. Text, Rahmen' },
  { key: 'tile', label: 'Kachelbar (--tile)', type: 'bool' },
  { key: 'draft', label: 'Entwurf (--draft, v7)', type: 'bool' },
  { key: 'raw', label: 'Eigene Parameter', type: 'text', placeholder: 'z. B. --stop 80' },
]

/** Normalise form values before sending: empty → undefined, "ja" → --p default. */
export function cleanParams(params: Params): Params {
  const out: Params = {}
  for (const [key, value] of Object.entries(params) as [keyof Params, unknown][]) {
    if (value === '' || value === undefined || value === null || value === false) continue
    if (key === 'mode' && value === 'fast') continue // fast is the default anyway
    if (key === 'personalize' && typeof value === 'string') {
      const v = value.trim()
      if (!v) continue
      ;(out as Record<string, unknown>)[key] = ['ja', 'yes', 'true', '--p'].includes(v.toLowerCase()) ? true : v
      continue
    }
    ;(out as Record<string, unknown>)[key] = value
  }
  return out
}

/** Value shown in the form for a param (inverse of cleanParams for `personalize`). */
export function displayValue(params: Params, key: keyof Params): string | boolean | number {
  const value = params[key]
  if (key === 'personalize' && value === true) return 'ja'
  return value ?? ''
}
