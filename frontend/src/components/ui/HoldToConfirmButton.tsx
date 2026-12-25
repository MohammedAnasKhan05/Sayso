import { Check, Trash2 } from 'lucide-react'
import { useCallback, useEffect, useRef, useState } from 'react'

interface HoldToConfirmButtonProps {
  onConfirm: () => Promise<void> | void
  label?: string
  holdingLabel?: string
  completedLabel?: string
  holdDurationMs?: number
  disabled?: boolean
}

/**
 * Interactive Effect B: Hold to confirm.
 * Protects destructive actions with a press-and-hold progress fill.
 * Supports mouse, touch, and keyboard (Space / Enter hold), and always
 * offers an explicit accessible keyboard confirmation alternative.
 */
export function HoldToConfirmButton({
  onConfirm,
  label = 'Hold to delete',
  holdingLabel = 'Keep holding...',
  completedLabel = 'Deleted',
  holdDurationMs = 1150,
  disabled = false,
}: HoldToConfirmButtonProps) {
  const [holding, setHolding] = useState(false)
  const [progress, setProgress] = useState(0)
  const [phase, setPhase] = useState<'idle' | 'pending' | 'done'>('idle')
  const [armedAlt, setArmedAlt] = useState(false)

  const rafRef = useRef<number | null>(null)
  const startRef = useRef<number>(0)
  const triggeredRef = useRef(false)

  const stopTimer = useCallback(() => {
    if (rafRef.current !== null) {
      cancelAnimationFrame(rafRef.current)
      rafRef.current = null
    }
  }, [])

  const cancelHold = useCallback(() => {
    stopTimer()
    setHolding(false)
    if (!triggeredRef.current) {
      setProgress(0)
    }
  }, [stopTimer])

  useEffect(() => {
    return () => stopTimer()
  }, [stopTimer])

  const executeConfirm = useCallback(async () => {
    if (triggeredRef.current || disabled) return
    triggeredRef.current = true
    stopTimer()
    setHolding(false)
    setProgress(1)
    setPhase('pending')
    try {
      await onConfirm()
      setPhase('done')
    } catch {
      triggeredRef.current = false
      setProgress(0)
      setPhase('idle')
      setArmedAlt(false)
    }
  }, [disabled, onConfirm, stopTimer])

  const startHold = useCallback(() => {
    if (disabled || phase !== 'idle' || triggeredRef.current) return
    stopTimer()
    setHolding(true)
    startRef.current = performance.now()

    const tick = (now: number) => {
      const elapsed = now - startRef.current
      const pct = Math.min(1, elapsed / holdDurationMs)
      setProgress(pct)
      if (pct >= 1) {
        void executeConfirm()
        return
      }
      rafRef.current = requestAnimationFrame(tick)
    }
    rafRef.current = requestAnimationFrame(tick)
  }, [disabled, executeConfirm, holdDurationMs, phase, stopTimer])

  return (
    <div className="flex flex-col items-end gap-2">
      <button
        type="button"
        disabled={disabled || phase === 'pending' || phase === 'done'}
        onPointerDown={(e) => {
          if (e.button !== 0 && e.pointerType === 'mouse') return
          e.currentTarget.setPointerCapture?.(e.pointerId)
          startHold()
        }}
        onPointerUp={cancelHold}
        onPointerCancel={cancelHold}
        onPointerLeave={cancelHold}
        onKeyDown={(e) => {
          if ((e.key === ' ' || e.key === 'Enter') && !e.repeat) {
            e.preventDefault()
            startHold()
          }
        }}
        onKeyUp={(e) => {
          if (e.key === ' ' || e.key === 'Enter') {
            e.preventDefault()
            cancelHold()
          }
        }}
        aria-label={`${label}. Press and hold for ${Math.round(holdDurationMs / 100) / 10} seconds to confirm.`}
        className="relative inline-flex min-w-[168px] select-none items-center justify-center overflow-hidden rounded-control border border-ink bg-danger-soft px-4 py-2.5 text-sm font-semibold text-danger transition-colors touch-none disabled:cursor-not-allowed disabled:opacity-60"
      >
        {/* Horizontal fill bar */}
        <span
          aria-hidden="true"
          className="pointer-events-none absolute inset-y-0 left-0 bg-danger transition-none"
          style={{ width: `${Math.round(progress * 100)}%` }}
        />
        <span
          className={`relative z-10 inline-flex items-center gap-2 transition-colors ${
            progress > 0.45 ? 'text-white' : 'text-danger'
          }`}
        >
          {phase === 'done' ? (
            <>
              <Check className="h-4 w-4" />
              {completedLabel}
            </>
          ) : (
            <>
              <Trash2 className="h-4 w-4" />
              {phase === 'pending' ? 'Deleting...' : holding ? holdingLabel : label}
            </>
          )}
        </span>
      </button>

      {/* Accessible alternative confirmation mechanism (single-click two-step) */}
      {phase === 'idle' && (
        <div className="flex items-center gap-2 text-[11px] text-espresso">
          {!armedAlt ? (
            <button
              type="button"
              onClick={() => setArmedAlt(true)}
              className="underline decoration-muted underline-offset-2 transition-colors hover:text-ink"
            >
              Or confirm with click
            </button>
          ) : (
            <>
              <span>Confirm deletion?</span>
              <button
                type="button"
                onClick={() => void executeConfirm()}
                className="font-semibold text-danger underline underline-offset-2 hover:text-ink"
              >
                Yes, delete
              </button>
              <button
                type="button"
                onClick={() => setArmedAlt(false)}
                className="underline underline-offset-2 hover:text-ink"
              >
                Cancel
              </button>
            </>
          )}
        </div>
      )}
    </div>
  )
}
