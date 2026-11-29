import { useEffect, useRef, type ReactNode } from 'react'

export default function Dialog({ open, onClose, title, children, wide = false }: {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  wide?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) el.showModal()
    if (!open && el.open) el.close()
  }, [open])
  return (
    <dialog
      ref={ref}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={`m-auto ${wide ? 'w-[min(64rem,calc(100vw-1rem))]' : 'w-[min(40rem,calc(100vw-2rem))]'} rounded-xl border border-line bg-panel p-0 text-inherit backdrop:bg-black/70`}
    >
      <div className="p-4">
        <h2 className="mb-3 text-lg font-semibold">{title}</h2>
        {open && children}
      </div>
    </dialog>
  )
}
