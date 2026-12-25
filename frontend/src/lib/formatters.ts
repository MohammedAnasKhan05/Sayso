import type { Commitment, IntentType, Priority } from '../types'

export function isOverdue(commitment: Commitment): boolean {
  if (commitment.status !== 'pending' || !commitment.deadline) return false
  const now = new Date()
  if (/^\d{4}-\d{2}-\d{2}$/.test(commitment.deadline)) {
    const [y, m, d] = commitment.deadline.split('-').map(Number)
    const endOfDay = new Date(y, m - 1, d, 23, 59, 59, 999)
    return endOfDay < now
  }
  const parsed = new Date(commitment.deadline)
  if (Number.isNaN(parsed.getTime())) return false
  return parsed < now
}

export function formatDeadline(deadline: string | null): string {
  if (!deadline) return 'No deadline'
  if (/^\d{4}-\d{2}-\d{2}$/.test(deadline)) {
    const [y, m, d] = deadline.split('-').map(Number)
    const date = new Date(y, m - 1, d)
    const today = new Date()
    today.setHours(0, 0, 0, 0)
    const diffDays = Math.round((date.getTime() - today.getTime()) / 86_400_000)

    const formatted = date.toLocaleDateString(undefined, {
      weekday: 'short',
      month: 'short',
      day: 'numeric',
    })
    if (diffDays === 0) return `Today, ${formatted}`
    if (diffDays === 1) return `Tomorrow, ${formatted}`
    if (diffDays === -1) return `Yesterday, ${formatted}`
    return formatted
  }
  const parsed = new Date(deadline)
  if (Number.isNaN(parsed.getTime())) return deadline
  return parsed.toLocaleString(undefined, {
    weekday: 'short',
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function formatRelativeTimestamp(iso: string): string {
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  const diffSec = Math.floor((Date.now() - date.getTime()) / 1000)
  if (diffSec < 60) return 'Just now'
  if (diffSec < 3600) return `${Math.floor(diffSec / 60)}m ago`
  if (diffSec < 86400) return `${Math.floor(diffSec / 3600)}h ago`
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: 'numeric',
    minute: '2-digit',
  })
}

export function toDateInputValue(deadline: string | null): string {
  if (!deadline) return ''
  if (/^\d{4}-\d{2}-\d{2}/.test(deadline)) {
    return deadline.slice(0, 10)
  }
  return ''
}

export function priorityBadgeClasses(priority: Priority | string): string {
  switch (priority) {
    case 'high':
      return 'bg-danger-soft text-danger border-danger/40'
    case 'low':
      return 'bg-cream text-espresso border-muted'
    default:
      return 'bg-warm text-ink border-muted'
  }
}

export function statusBadgeClasses(status: string, overdue = false): string {
  if (status === 'completed') {
    return 'bg-accent-soft text-accent-dark border-accent/40'
  }
  if (status === 'cancelled') {
    return 'bg-cream text-espresso/75 border-muted'
  }
  if (overdue) {
    return 'bg-danger-soft text-danger border-danger/40'
  }
  return 'bg-warm/80 text-ink border-muted'
}

export function intentBadgeMeta(intent: IntentType | string): { label: string; classes: string } {
  switch (intent) {
    case 'CREATE_COMMITMENT':
      return { label: 'New', classes: 'bg-accent-soft text-accent-dark border-accent/40' }
    case 'LIST_COMMITMENTS':
      return { label: 'Listed', classes: 'bg-cream text-espresso border-muted' }
    case 'UPDATE_COMMITMENT':
      return { label: 'Updated', classes: 'bg-warm text-ink border-muted' }
    case 'COMPLETE_COMMITMENT':
      return { label: 'Done', classes: 'bg-accent-soft text-accent-dark border-accent/40' }
    case 'DELETE_COMMITMENT':
      return { label: 'Removed', classes: 'bg-danger-soft text-danger border-danger/40' }
    default:
      return { label: 'Chat', classes: 'bg-cream text-espresso border-muted' }
  }
}
