import { AlertCircle, Check, Loader2 } from 'lucide-react'
import { useEffect, useRef, useState, type ReactNode } from 'react'

interface ProgressButtonProps {
  onClick?: () => Promise<void> | void
  type?: 'button' | 'submit'
  children: ReactNode
  loadingLabel?: string
  successLabel?: string
  errorLabel?: string
  variant?: 'primary' | 'ink' | 'secondary'
  disabled?: boolean
  className?: string
  /** Optionally control status externally (for form submit handlers). */
  statusOverride?: 'idle' | 'loading' | 'success' | 'error'
}

/**
 * Interactive Effect F: Button to progress.
 * Transforms the button into an honest real-time operation indicator
 * tied strictly to the actual API promise (never simulated).
 */
export function ProgressButton({
  onClick,
  type = 'button',
  children,
  loadingLabel = 'Working...',
  successLabel = 'Done',
  errorLabel = 'Failed',
  variant = 'primary',
  disabled = false,
  className = '',
  statusOverride,
}: ProgressButtonProps) {
  const [internalState, setInternalState] = useState<'idle' | 'loading' | 'success' | 'error'>('idle')
  const timerRef = useRef<number | null>(null)

  const state = statusOverride ?? internalState

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    }
  }, [])

  const scheduleReset = () => {
    if (timerRef.current !== null) window.clearTimeout(timerRef.current)
    timerRef.current = window.setTimeout(() => {
      setInternalState('idle')
    }, 1500)
  }

  const handleClick = async () => {
    if (type === 'submit' || !onClick || state === 'loading' || disabled) return
    setInternalState('loading')
    try {
      await onClick()
      setInternalState('success')
      scheduleReset()
    } catch {
      setInternalState('error')
      scheduleReset()
    }
  }

  const baseVariant =
    state === 'success'
      ? 'border-ink bg-accent text-white'
      : state === 'error'
        ? 'border-ink bg-danger text-white'
        : variant === 'ink'
          ? 'btn-ink'
          : variant === 'secondary'
            ? 'btn-secondary'
            : 'btn-primary'

  return (
    <button
      type={type}
      disabled={disabled || state === 'loading'}
      onClick={handleClick}
      className={`inline-flex items-center justify-center gap-2 rounded-control border px-4 py-2.5 text-sm font-semibold transition-all duration-200 disabled:cursor-not-allowed disabled:opacity-60 ${baseVariant} ${className}`}
    >
      {state === 'loading' && (
        <>
          <Loader2 className="h-4 w-4 animate-spin" />
          <span>{loadingLabel}</span>
        </>
      )}
      {state === 'success' && (
        <>
          <Check className="h-4 w-4" />
          <span>{successLabel}</span>
        </>
      )}
      {state === 'error' && (
        <>
          <AlertCircle className="h-4 w-4" />
          <span>{errorLabel}</span>
        </>
      )}
      {state === 'idle' && children}
    </button>
  )
}
