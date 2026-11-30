import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n/de'
import { addLassoPoint, isUsable, renderMask, toImagePoint, tracePath, type Shape } from '../lib/mask'
import { DialogFooter } from './Dialog'

type Tool = 'rect' | 'lasso'

/**
 * Vary Region: mark areas on the image (rectangle / freehand lasso, mouse or touch) and edit the prompt.
 * Meant for a full-screen <Dialog sheet>: the image takes the free height, actions stay pinned at the bottom.
 */
export default function RegionEditor({ src, width, height, prompt: initialPrompt, pending, error, onSubmit, onCancel }: {
  src: string
  width: number
  height: number
  prompt: string
  pending: boolean
  error: string
  onSubmit: (mask: string, prompt: string) => void
  onCancel: () => void
}) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const [tool, setTool] = useState<Tool>('rect')
  // Every edit pushes the previous state, so "Rückgängig" also undoes "Alles löschen".
  const [history, setHistory] = useState<Shape[][]>([[]])
  const shapes = history[history.length - 1]
  const [draft, setDraft] = useState<Shape | null>(null)
  const [prompt, setPrompt] = useState(initialPrompt)
  const [editPrompt, setEditPrompt] = useState(false)
  const commit = (next: Shape[]) => setHistory([...history, next])

  // Redraw the overlay whenever shapes change or the canvas is resized.
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const draw = () => {
      const { clientWidth, clientHeight } = canvas
      const dpr = window.devicePixelRatio || 1
      canvas.width = clientWidth * dpr
      canvas.height = clientHeight * dpr
      const ctx = canvas.getContext('2d')!
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
      ctx.clearRect(0, 0, clientWidth, clientHeight)
      const scale = clientWidth / width
      for (const shape of draft ? [...shapes, draft] : shapes) {
        tracePath(ctx, shape, scale)
        ctx.fillStyle = 'rgba(167, 139, 250, 0.45)'
        ctx.fill()
        ctx.setLineDash([6, 4])
        ctx.strokeStyle = '#fff'
        ctx.lineWidth = 1.5
        ctx.stroke()
      }
    }
    draw()
    const observer = new ResizeObserver(draw)
    observer.observe(canvas)
    return () => observer.disconnect()
  }, [shapes, draft, width])

  const point = (e: React.PointerEvent) =>
    toImagePoint(e.clientX, e.clientY, canvasRef.current!.getBoundingClientRect(), width, height)

  function down(e: React.PointerEvent) {
    if (!e.isPrimary) return // a second finger must not restart the shape
    e.preventDefault()
    canvasRef.current!.setPointerCapture(e.pointerId)
    const p = point(e)
    setDraft(tool === 'rect' ? { type: 'rect', from: p, to: p } : { type: 'lasso', points: [p] })
  }

  function move(e: React.PointerEvent) {
    if (!draft || !e.isPrimary) return
    const p = point(e)
    setDraft(draft.type === 'rect' ? { ...draft, to: p } : { ...draft, points: addLassoPoint(draft.points, p) })
  }

  function up(e: React.PointerEvent) {
    if (!e.isPrimary) return
    if (draft && isUsable(draft)) commit([...shapes, draft])
    setDraft(null)
  }

  // Height left for the image on a phone sheet: header, toolbar, hint and footer take roughly 16rem.
  const maxWidth = `min(100%, calc((100dvh - ${editPrompt ? 24 : 16}rem) * ${width / height}))`

  return (
    <form
      className="flex flex-1 flex-col gap-3"
      onSubmit={(e) => { e.preventDefault(); onSubmit(renderMask(shapes, width, height), prompt) }}
    >
      <div className="flex flex-wrap items-center gap-2" role="toolbar">
        {(['rect', 'lasso'] as Tool[]).map((x) => (
          <button key={x} type="button" aria-pressed={tool === x} className={`btn btn-sm ${tool === x ? 'border-accent text-accent' : ''}`} onClick={() => setTool(x)}>
            {x === 'rect' ? `▭ ${t.region.rect}` : `✎ ${t.region.lasso}`}
          </button>
        ))}
        <button type="button" className="btn btn-sm" disabled={history.length < 2} onClick={() => setHistory(history.slice(0, -1))}>↶ {t.region.undo}</button>
        <button type="button" className="btn btn-sm" disabled={!shapes.length} onClick={() => commit([])}>{t.region.clear}</button>
      </div>
      <div className="relative mx-auto w-full select-none" style={{ maxWidth }}>
        <img src={src} alt="" className="block w-full rounded-lg" draggable={false} style={{ aspectRatio: `${width} / ${height}` }} />
        <canvas
          ref={canvasRef}
          className="absolute inset-0 h-full w-full cursor-crosshair rounded-lg"
          style={{ touchAction: 'none' }}
          onPointerDown={down}
          onPointerMove={move}
          onPointerUp={up}
          onPointerCancel={() => setDraft(null)}
        />
      </div>
      <p className="text-xs text-muted">{t.region.hint}</p>
      {editPrompt ? (
        <textarea
          className="input min-h-20"
          value={prompt}
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          onChange={(e) => setPrompt(e.target.value)}
        />
      ) : (
        <button type="button" className="self-start text-left text-sm text-accent" onClick={() => setEditPrompt(true)}>
          ✎ {t.region.editPrompt}
          <span className="line-clamp-1 text-xs text-muted">{prompt}</span>
        </button>
      )}
      {error && <p className="text-sm text-red-400" role="alert">{error}</p>}
      <DialogFooter>
        <button type="button" className="btn" onClick={onCancel}>{t.detail.cancel}</button>
        <button className="btn-primary" disabled={!shapes.length || pending}>{pending ? t.create.sending : t.detail.send}</button>
      </DialogFooter>
    </form>
  )
}
