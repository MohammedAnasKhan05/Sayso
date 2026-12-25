import { Check } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

export interface OriginMenuOption {
  id: string
  label: string
  description?: string
  icon?: ReactNode
  danger?: boolean
}

interface OriginMenuProps {
  trigger: ReactNode
  options: OriginMenuOption[]
  selectedId?: string
  onSelect: (id: string) => void
  align?: 'left' | 'right'
  placement?: 'bottom' | 'top'
  widthClass?: string
  ariaLabel?: string
  triggerClassName?: string
  disabled?: boolean
}

/**
 * Interactive Effect G: Origin-aware menu.
 * Expands fluidly from the exact corner of the trigger button that opened it,
 * with Escape and click-outside dismissal plus arrow-key navigation.
 */
export function OriginMenu({
  trigger,
  options,
  selectedId,
  onSelect,
  align = 'right',
  placement = 'bottom',
  widthClass = 'w-52',
  ariaLabel = 'Menu',
  triggerClassName = '',
  disabled = false,
}: OriginMenuProps) {
  const [open, setOpen] = useState(false)
  const rootRef = useRef<HTMLDivElement | null>(null)
  const optionRefs = useRef<Array<HTMLButtonElement | null>>([])

  useEffect(() => {
    if (!open) return
    const handleOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false)
      }
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setOpen(false)
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [open])

  const originClass =
    placement === 'bottom'
      ? align === 'right'
        ? 'origin-top-right right-0 top-full mt-2'
        : 'origin-top-left left-0 top-full mt-2'
      : align === 'right'
        ? 'origin-bottom-right right-0 bottom-full mb-2'
        : 'origin-bottom-left left-0 bottom-full mb-2'

  const handleMenuKeyDown = (e: React.KeyboardEvent, idx: number) => {
    if (e.key === 'ArrowDown') {
      e.preventDefault()
      optionRefs.current[(idx + 1) % options.length]?.focus()
    } else if (e.key === 'ArrowUp') {
      e.preventDefault()
      optionRefs.current[(idx - 1 + options.length) % options.length]?.focus()
    }
  }

  return (
    <div ref={rootRef} className="relative inline-flex">
      <button
        type="button"
        disabled={disabled}
        aria-haspopup="menu"
        aria-expanded={open}
        aria-label={ariaLabel}
        onClick={() => setOpen((v) => !v)}
        className={triggerClassName}
      >
        {trigger}
      </button>

      <div
        role="menu"
        aria-label={ariaLabel}
        aria-hidden={!open}
        className={`absolute z-40 max-h-72 overflow-y-auto rounded-panel border border-ink bg-paper p-1.5 shadow-[4px_4px_0px_0px_#0D0B09] transition-all duration-200 ${widthClass} ${originClass} ${
          open
            ? 'pointer-events-auto scale-100 opacity-100'
            : 'pointer-events-none scale-90 opacity-0'
        }`}
        style={{
          transitionTimingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)',
        }}
      >
        {options.map((opt, idx) => {
          const isSelected = selectedId === opt.id
          return (
            <button
              key={opt.id}
              ref={(el) => {
                optionRefs.current[idx] = el
              }}
              role="menuitem"
              type="button"
              tabIndex={open ? 0 : -1}
              onKeyDown={(e) => handleMenuKeyDown(e, idx)}
              onClick={() => {
                onSelect(opt.id)
                setOpen(false)
              }}
              className={`flex w-full items-center justify-between gap-2 rounded-control px-3 py-2 text-left text-xs font-semibold transition-colors ${
                opt.danger
                  ? 'text-danger hover:bg-danger-soft'
                  : isSelected
                    ? 'bg-warm text-ink'
                    : 'text-ink hover:bg-cream'
              }`}
            >
              <span className="flex min-w-0 items-center gap-2">
                {opt.icon && <span className="shrink-0">{opt.icon}</span>}
                <span className="min-w-0">
                  <span className="block truncate">{opt.label}</span>
                  {opt.description && (
                    <span className="block truncate text-[11px] font-normal text-espresso">
                      {opt.description}
                    </span>
                  )}
                </span>
              </span>
              {isSelected && <Check className="h-3.5 w-3.5 shrink-0 text-accent" />}
            </button>
          )
        })}
      </div>
    </div>
  )
}
