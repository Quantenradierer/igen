import { describe, expect, it } from 'vitest'
import { shortenTokens, splitPrompt } from './prompt'

describe('splitPrompt', () => {
  it('moves --ar and --v into params', () => {
    expect(splitPrompt('a woman in teal water, digital painting --ar 4:5 --v 6.1')).toEqual({
      text: 'a woman in teal water, digital painting',
      params: { ar: '4:5', version: '6.1' },
    })
  })
  it('keeps other params in the text', () => {
    expect(splitPrompt('fox --niji 6 --stylize 200')).toEqual({ text: 'fox --stylize 200', params: { version: 'niji 6' } })
  })
})

describe('shortenTokens', () => {
  it('parses bold and struck words', () => {
    const d = '## Important tokens\na **lonely** street in ~~heavy~~ rain\n## Shortened prompts\n1️⃣ x'
    expect(shortenTokens(d)).toEqual([
      { text: 'a ', kind: 'plain' },
      { text: 'lonely', kind: 'important' },
      { text: ' street in ', kind: 'plain' },
      { text: 'heavy', kind: 'dropped' },
      { text: ' rain', kind: 'plain' },
    ])
  })
})
