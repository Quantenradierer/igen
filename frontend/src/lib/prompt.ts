import type { Params } from './types'

/** Split an MJ-suggested prompt ("… --ar 4:5") into text and the params igen manages as fields. */
export function splitPrompt(prompt: string): { text: string; params: Params } {
  const params: Params = {}
  const text = prompt
    .replace(/\s--ar\s+(\d+:\d+)/g, (_, ar: string) => { params.ar = ar; return '' })
    .replace(/\s--(?:v|version)\s+([\d.]+)/g, (_, v: string) => { params.version = v; return '' })
    .replace(/\s--niji\s+(\d+)/g, (_, v: string) => { params.version = `niji ${v}`; return '' })
    .replace(/\s+/g, ' ')
    .trim()
  return { text, params }
}

export type Token = { text: string; kind: 'plain' | 'important' | 'dropped' }

/** /shorten marks important words **bold** and dropped ones ~~struck~~. */
export function shortenTokens(description: string): Token[] {
  const section = description.match(/## Important tokens\n([\s\S]*?)(?:\n##|$)/)?.[1] ?? ''
  const tokens: Token[] = []
  const re = /\*\*(.+?)\*\*|~~(.+?)~~|([^*~]+|[*~])/g
  for (const m of section.matchAll(re)) {
    if (m[1]) tokens.push({ text: m[1], kind: 'important' })
    else if (m[2]) tokens.push({ text: m[2], kind: 'dropped' })
    else if (m[3]) tokens.push({ text: m[3], kind: 'plain' })
  }
  return tokens
}
