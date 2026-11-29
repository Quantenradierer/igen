import { useEffect, useRef, useState } from 'react'
import { t } from '../i18n/de'
import { addLassoPoint, isUsable, renderMask, toImagePoint, tracePath, type Shape } from '../lib/mask'

type Tool = 'rect' | 'lasso'

/** Vary Region: mark areas on the image (rectangle / freehand lasso, mouse or touch) and edit the prompt. */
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
  const [shapes, setShapes] = useState<Shape[]>([])
  const [draft, setDraft] = useState<Shape | null>(null)
  const [prompt, setPrompt] = useState(initialPrompt)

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
    e.preventDefault()
    canvasRef.current!.setPointerCapture(e.pointerId)
    const p = point(e)
    setDraft(tool === 'rect' ? { type: 'rect', from: p, to: p } : { type: 'lasso', points: [p] })
  }

  function move(e: React.PointerEvent) {
    if (!draft) return
    const p = point(e)
    setDraft(draft.type === 'rect' ? { ...draft, to: p } : { ...draft, points: addLassoPoint(draft.points, p) })
  }

  function up() {
    if (draft && isUsable(draft)) setShapes([...shapes, draft])
    setDraft(null)
  }

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(e) => { e.preventDefault(); onSubmit(renderMask(shapes, width, height), prompt) }}
    >
      <div className="flex flex-wrap items-center gap-2">
        {(['rect', 'lasso'] as Tool[]).map((x) => (
          <button key={x} type="button" className={`btn btn-sm ${tool === x ? 'border-accent text-accent' : ''}`} onClick={() => setTool(x)}>
            {x === 'rect' ? `▭ ${t.region.rect}` : `✎ ${t.region.lasso}`}
          </button>
        ))}
        <button type="button" className="btn btn-sm" disabled={!shapes.length} onClick={() => setShapes(shapes.slice(0, -1))}>↶ {t.region.undo}</button>
        <button type="button" className="btn btn-sm" disabled={!shapes.length} onClick={() => setShapes([])}>{t.region.clear}</button>
      </div>
      <div className="relative mx-auto w-full select-none" style={{ maxWidth: `min(100%, calc(60vh * ${width / height}))` }}>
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
      <textarea className="input min-h-20" value={prompt} onChange={(e) => setPrompt(e.target.value)} />
      {error && <p className="text-sm text-red-400">{error}</p>}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>{t.detail.cancel}</button>
        <button className="btn-primary" disabled={!shapes.length || pending}>{t.detail.send}</button>
      </div>
    </form>
  )
}
