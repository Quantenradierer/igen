/** Vary Region shapes in natural image pixels, and their rasterisation to MJ's mask format. */

export type Point = [number, number]
export type Shape = { type: 'rect'; from: Point; to: Point } | { type: 'lasso'; points: Point[] }

/** Map a pointer position on the displayed element to image pixels (clamped). */
export function toImagePoint(clientX: number, clientY: number, rect: DOMRect, width: number, height: number): Point {
  const x = ((clientX - rect.left) / rect.width) * width
  const y = ((clientY - rect.top) / rect.height) * height
  return [Math.round(Math.min(Math.max(x, 0), width)), Math.round(Math.min(Math.max(y, 0), height))]
}

/** Shapes too small to matter (a tap, a 2-point lasso) are dropped. */
export function isUsable(shape: Shape, minSize = 8): boolean {
  if (shape.type === 'rect') {
    return Math.abs(shape.to[0] - shape.from[0]) >= minSize && Math.abs(shape.to[1] - shape.from[1]) >= minSize
  }
  if (shape.points.length < 3) return false
  const xs = shape.points.map((p) => p[0])
  const ys = shape.points.map((p) => p[1])
  return Math.max(...xs) - Math.min(...xs) >= minSize && Math.max(...ys) - Math.min(...ys) >= minSize
}

/** Append a lasso point only when it moved far enough (keeps paths small). */
export function addLassoPoint(points: Point[], p: Point, minStep = 3): Point[] {
  const last = points[points.length - 1]
  if (last && Math.hypot(p[0] - last[0], p[1] - last[1]) < minStep) return points
  return [...points, p]
}

export function tracePath(ctx: CanvasRenderingContext2D, shape: Shape, scale = 1): void {
  ctx.beginPath()
  if (shape.type === 'rect') {
    const [x1, y1] = shape.from
    const [x2, y2] = shape.to
    ctx.rect(Math.min(x1, x2) * scale, Math.min(y1, y2) * scale, Math.abs(x2 - x1) * scale, Math.abs(y2 - y1) * scale)
  } else {
    shape.points.forEach(([x, y], i) => (i ? ctx.lineTo(x * scale, y * scale) : ctx.moveTo(x * scale, y * scale)))
    ctx.closePath()
  }
}

/** Black image with the selected areas white (= regenerate), as a PNG data URL. */
export function renderMask(shapes: Shape[], width: number, height: number): string {
  const canvas = document.createElement('canvas')
  canvas.width = width
  canvas.height = height
  const ctx = canvas.getContext('2d')!
  ctx.fillStyle = '#000'
  ctx.fillRect(0, 0, width, height)
  ctx.fillStyle = '#fff'
  for (const shape of shapes) {
    tracePath(ctx, shape)
    ctx.fill()
  }
  return canvas.toDataURL('image/png')
}
