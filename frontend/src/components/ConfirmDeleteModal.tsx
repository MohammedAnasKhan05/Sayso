import { AlertTriangle, X } from 'lucide-react'
import { useEffect, useState } from 'react'
import type { Commitment } from '../types'
import { HoldToConfirmButton } from './ui/HoldToConfirmButton'

interface ConfirmDeleteModalProps {
  commitment: Commitment | null
  onClose: () => void
  onConfirm: (id: number) => Promise<void>
}

export function ConfirmDeleteModal({ commitment, onClose, onConfirm }: ConfirmDeleteModalProps) {
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    setError(null)
  }, [commitment])

  useEffect(() => {
    if (!commitment) return
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose()
    }
    document.addEventListener('keydown', onKey)
    return () => document.removeEventListener('keydown', onKey)
  }, [commitment, onClose])

  if (!commitment) return null

  const handleConfirm = async () => {
    setError(null)
    try {
      await onConfirm(commitment.id)
      window.setTimeout(() => onClose(), 320)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to delete commitment.')
      throw err
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="delete-commitment-title"
    >
      <div className="absolute inset-0 bg-ink/45 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative w-full max-w-md animate-fade-in-up rounded-panel border border-ink bg-paper p-6 shadow-[6px_6px_0px_0px_#0D0B09]">
        <div className="mb-4 flex items-start justify-between gap-3">
          <div className="flex items-center gap-3">
            <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control border border-danger/40 bg-danger-soft text-danger">
              <AlertTriangle className="h-5 w-5" />
            </span>
            <div>
              <h3 id="delete-commitment-title" className="font-display text-base font-extrabold text-ink">
                Delete commitment
              </h3>
              <p className="text-xs text-espresso">This cannot be undone.</p>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-control border border-muted p-1.5 text-espresso hover:border-ink hover:bg-warm hover:text-ink"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <p className="mb-5 text-sm leading-relaxed text-espresso">
          Hold the button below to permanently remove{' '}
          <span className="font-bold text-ink">"{commitment.title}"</span>.
        </p>

        {error && (
          <p className="mb-4 rounded-control border border-danger/40 bg-danger-soft px-3 py-2 text-xs font-medium text-danger">
            {error}
          </p>
        )}

        <div className="flex items-start justify-between gap-3 pt-1">
          <button type="button" onClick={onClose} className="btn-secondary">
            Cancel
          </button>
          <HoldToConfirmButton onConfirm={handleConfirm} />
        </div>
      </div>
    </div>
  )
}
