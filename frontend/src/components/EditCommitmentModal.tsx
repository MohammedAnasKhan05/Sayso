import { X } from 'lucide-react'
import { useEffect, useState, type FormEvent } from 'react'
import { toDateInputValue } from '../lib/formatters'
import type { Commitment, CommitmentStatus, CommitmentUpdatePayload, Priority } from '../types'
import { ProgressButton } from './ui/ProgressButton'

interface EditCommitmentModalProps {
  commitment: Commitment | null
  onClose: () => void
  onSave: (id: number, payload: CommitmentUpdatePayload) => Promise<void>
}

export function EditCommitmentModal({ commitment, onClose, onSave }: EditCommitmentModalProps) {
  const [title, setTitle] = useState('')
  const [description, setDescription] = useState('')
  const [deadline, setDeadline] = useState('')
  const [priority, setPriority] = useState<Priority>('medium')
  const [status, setStatus] = useState<CommitmentStatus>('pending')
  const [saveState, setSaveState] = useState<'idle' | 'loading' | 'success' | 'error'>('idle')
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (commitment) {
      setTitle(commitment.title)
      setDescription(commitment.description || '')
      setDeadline(toDateInputValue(commitment.deadline))
      setPriority(commitment.priority)
      setStatus(commitment.status)
      setSaveState('idle')
      setError(null)
    }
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

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (!title.trim()) {
      setError('Title cannot be empty.')
      return
    }
    setSaveState('loading')
    setError(null)
    try {
      await onSave(commitment.id, {
        title: title.trim(),
        description: description.trim(),
        deadline: deadline.trim() ? deadline.trim() : null,
        priority,
        status,
      })
      setSaveState('success')
      window.setTimeout(() => onClose(), 550)
    } catch (err) {
      setSaveState('error')
      setError(err instanceof Error ? err.message : 'Failed to update commitment.')
      window.setTimeout(() => setSaveState('idle'), 1400)
    }
  }

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      role="dialog"
      aria-modal="true"
      aria-labelledby="edit-commitment-title"
    >
      <div className="absolute inset-0 bg-ink/45 backdrop-blur-[2px]" onClick={onClose} />
      <div className="relative w-full max-w-lg animate-fade-in-up rounded-panel border border-ink bg-paper p-6 shadow-[6px_6px_0px_0px_#0D0B09]">
        <div className="mb-5 flex items-center justify-between border-b border-muted/70 pb-3.5">
          <h3 id="edit-commitment-title" className="font-display text-lg font-extrabold text-ink">
            Edit commitment
          </h3>
          <button
            type="button"
            onClick={onClose}
            className="rounded-control border border-muted p-1.5 text-espresso transition-colors hover:border-ink hover:bg-warm hover:text-ink"
            aria-label="Close modal"
          >
            <X className="h-4 w-4" />
          </button>
        </div>

        <form onSubmit={handleSubmit} className="space-y-4">
          <div>
            <label className="mb-1.5 block text-xs font-bold text-ink">Title</label>
            <input
              type="text"
              className="input-field"
              value={title}
              onChange={(e) => setTitle(e.target.value)}
              placeholder="Commitment title"
              required
            />
          </div>

          <div>
            <label className="mb-1.5 block text-xs font-bold text-ink">Notes</label>
            <textarea
              className="input-field min-h-[84px] resize-none"
              value={description}
              onChange={(e) => setDescription(e.target.value)}
              placeholder="Optional context or follow-up details"
            />
          </div>

          <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
            <div>
              <label className="mb-1.5 block text-xs font-bold text-ink">Deadline</label>
              <input
                type="date"
                className="input-field"
                value={deadline}
                onChange={(e) => setDeadline(e.target.value)}
              />
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-bold text-ink">Priority</label>
              <select
                className="input-field"
                value={priority}
                onChange={(e) => setPriority(e.target.value as Priority)}
              >
                <option value="low">Low</option>
                <option value="medium">Medium</option>
                <option value="high">High</option>
              </select>
            </div>

            <div>
              <label className="mb-1.5 block text-xs font-bold text-ink">Status</label>
              <select
                className="input-field"
                value={status}
                onChange={(e) => setStatus(e.target.value as CommitmentStatus)}
              >
                <option value="pending">Pending</option>
                <option value="completed">Completed</option>
                <option value="cancelled">Cancelled</option>
              </select>
            </div>
          </div>

          {error && (
            <p className="rounded-control border border-danger/40 bg-danger-soft px-3 py-2 text-xs font-medium text-danger">
              {error}
            </p>
          )}

          <div className="flex items-center justify-end gap-3 pt-2">
            <button
              type="button"
              onClick={onClose}
              className="btn-secondary"
              disabled={saveState === 'loading'}
            >
              Cancel
            </button>
            <ProgressButton
              type="submit"
              statusOverride={saveState}
              loadingLabel="Saving..."
              successLabel="Saved"
              errorLabel="Failed"
            >
              Save changes
            </ProgressButton>
          </div>
        </form>
      </div>
    </div>
  )
}
