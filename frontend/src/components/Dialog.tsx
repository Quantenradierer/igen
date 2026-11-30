import { useEffect, useId, useRef, type ReactNode } from 'react'
import { t } from '../i18n/de'
import Icon from './Icon'

/**
 * Modal dialog. On phones a normal dialog sits at the top (so the keyboard doesn't cover it);
 * `sheet` makes it full-screen there. Put action rows in a <DialogFooter> so they stay visible.
 * Mark the field to focus on open with `data-autofocus`.
 */
export default function Dialog({ open, onClose, title, children, wide = false, sheet = false }: {
  open: boolean
  onClose: () => void
  title: string
  children: ReactNode
  wide?: boolean
  sheet?: boolean
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  useEffect(() => {
    const el = ref.current
    if (!el) return
    if (open && !el.open) {
      el.showModal()
      // showModal() focuses the first focusable element (the ✕); React's autoFocus runs too early.
      el.querySelector<HTMLElement>('[data-autofocus]')?.focus()
    }
    if (!open && el.open) el.close()
  }, [open])
  const size = wide ? 'w-[min(64rem,calc(100vw-1rem))]' : 'w-[min(40rem,calc(100vw-2rem))]'
  const mobile = sheet
    ? 'max-sm:m-0 max-sm:h-dvh max-sm:max-h-none max-sm:w-screen max-sm:max-w-none max-sm:rounded-none max-sm:border-0'
    : 'max-sm:mt-[max(1rem,env(safe-area-inset-top))]'
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onClose={onClose}
      onClick={(e) => e.target === ref.current && onClose()}
      className={`m-auto ${size} ${mobile} max-h-[calc(100dvh-2rem)] flex-col overflow-hidden rounded-xl border border-line bg-panel p-0 text-inherit backdrop:bg-black/70 open:flex`}
    >
      <div className={`flex shrink-0 items-center justify-between gap-2 py-1 pr-1 pl-4 ${sheet ? 'max-sm:pt-[max(0.25rem,env(safe-area-inset-top))]' : ''}`}>
        <h2 id={titleId} className="text-lg font-semibold">{title}</h2>
        <button type="button" className="flex h-11 w-11 items-center justify-center rounded-lg text-muted hover:text-white" aria-label={t.common.close} onClick={onClose}>
          <Icon name="close" />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4">{open && children}</div>
    </dialog>
  )
}

/** Action row pinned to the bottom of the dialog's scroll area. */
export function DialogFooter({ children }: { children: ReactNode }) {
  return (
    <div className="sticky bottom-0 -mx-4 mt-auto flex flex-wrap items-center justify-end gap-2 border-t border-line bg-panel px-4 pt-3 pb-[max(1rem,env(safe-area-inset-bottom))]">
      {children}
    </div>
  )
}
