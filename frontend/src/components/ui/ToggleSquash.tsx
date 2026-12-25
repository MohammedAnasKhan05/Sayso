import { useRef } from 'react'

interface ToggleSquashProps {
  checked: boolean
  onChange: (next: boolean) => void
  label: string
  description?: string
  disabled?: boolean
}

/**
 * Interactive Effect A: Toggle squash.
 * The circular knob stretches horizontally while sliding between positions,
 * then settles back into a crisp circle with spring-like easing.
 */
export function ToggleSquash({
  checked,
  onChange,
  label,
  description,
  disabled = false,
}: ToggleSquashProps) {
  const hasInteractedRef = useRef(false)

  const handleToggle = () => {
    if (disabled) return
    hasInteractedRef.current = true
    onChange(!checked)
  }

  const knobAnimClass = !hasInteractedRef.current
    ? checked
      ? 'translate-x-[20px]'
      : 'translate-x-0'
    : checked
      ? 'animate-knob-squash-right'
      : 'animate-knob-squash-left'

  return (
    <div className="flex items-center justify-between gap-4 py-3.5">
      <div className="min-w-0">
        <p className="text-sm font-semibold text-ink">{label}</p>
        {description && <p className="mt-0.5 text-xs leading-relaxed text-espresso">{description}</p>}
      </div>

      <button
        type="button"
        role="switch"
        aria-checked={checked}
        aria-label={label}
        disabled={disabled}
        onClick={handleToggle}
        className={`relative inline-flex h-7 w-12 shrink-0 items-center rounded-full border p-[3px] transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-50 ${
          checked ? 'border-ink bg-accent' : 'border-muted bg-cream'
        }`}
      >
        <span
          className={`pointer-events-none block h-5 w-5 rounded-full border border-ink/80 bg-paper shadow-sm will-change-transform origin-center ${knobAnimClass}`}
        />
      </button>
    </div>
  )
}
