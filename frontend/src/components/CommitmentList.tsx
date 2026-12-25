import {
  AlertCircle,
  Calendar,
  CheckCircle2,
  ChevronDown,
  ListTodo,
  MoreHorizontal,
  Pencil,
  RotateCcw,
  Search,
  Trash2,
  X,
} from 'lucide-react'
import { useMemo, useState } from 'react'
import {
  formatDeadline,
  isOverdue,
  priorityBadgeClasses,
  statusBadgeClasses,
} from '../lib/formatters'
import type { Commitment, Priority } from '../types'
import { OriginMenu } from './ui/OriginMenu'
import { ProgressButton } from './ui/ProgressButton'
import { TabPillGlide } from './ui/TabPillGlide'

interface CommitmentListProps {
  title: string
  subtitle: string
  commitments: Commitment[]
  completedOnly?: boolean
  compact?: boolean
  onComplete: (id: number) => Promise<void>
  onReopen: (id: number) => Promise<void>
  onEdit: (commitment: Commitment) => void
  onDelete: (commitment: Commitment) => void
}

const PRIORITY_OPTIONS = [
  { id: 'all', label: 'All priorities' },
  { id: 'high', label: 'High priority' },
  { id: 'medium', label: 'Medium priority' },
  { id: 'low', label: 'Low priority' },
]

export function CommitmentList({
  title,
  subtitle,
  commitments,
  completedOnly = false,
  compact = false,
  onComplete,
  onReopen,
  onEdit,
  onDelete,
}: CommitmentListProps) {
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'all' | 'pending' | 'completed'>(
    completedOnly ? 'completed' : 'all',
  )
  const [priorityFilter, setPriorityFilter] = useState<'all' | Priority>('all')

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase()
    return commitments.filter((c) => {
      if (completedOnly && c.status !== 'completed') return false
      if (!completedOnly && statusFilter !== 'all' && c.status !== statusFilter) return false
      if (priorityFilter !== 'all' && c.priority !== priorityFilter) return false
      if (q) {
        const hay = `${c.title} ${c.description || ''}`.toLowerCase()
        if (!hay.includes(q)) return false
      }
      return true
    })
  }, [commitments, completedOnly, statusFilter, priorityFilter, search])

  const selectedPriorityLabel =
    PRIORITY_OPTIONS.find((p) => p.id === priorityFilter)?.label ?? 'All priorities'

  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-col justify-between gap-4 border-b border-muted pb-5 sm:flex-row sm:items-end">
        <div>
          <h2 className="font-display text-2xl font-black tracking-tight text-ink sm:text-3xl">
            {title}
          </h2>
          <p className="mt-1.5 text-sm text-espresso">{subtitle}</p>
        </div>
        <span className="inline-flex w-fit items-center rounded-full border border-muted bg-paper px-3 py-1 text-xs font-bold text-ink">
          {filtered.length} {filtered.length === 1 ? 'item' : 'items'}
        </span>
      </div>

      {/* Filters */}
      <div className="surface-paper flex flex-col gap-3 p-4 md:flex-row md:items-center md:justify-between">
        <div className="relative flex-1 md:max-w-md">
          <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso/70" />
          <input
            type="text"
            className="input-field pl-10 pr-9"
            placeholder="Filter by title or notes..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Escape') setSearch('')
            }}
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch('')}
              aria-label="Clear filter"
              className="absolute right-2.5 top-1/2 -translate-y-1/2 rounded-full p-1 text-espresso hover:bg-warm hover:text-ink"
            >
              <X className="h-3.5 w-3.5" />
            </button>
          )}
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {!completedOnly && (
            <TabPillGlide
              variant="filter"
              size="sm"
              ariaLabel="Filter commitments by status"
              activeId={statusFilter}
              onChange={(id) => setStatusFilter(id)}
              items={[
                { id: 'all', label: 'All' },
                { id: 'pending', label: 'Pending' },
                { id: 'completed', label: 'Completed' },
              ]}
            />
          )}

          <OriginMenu
            ariaLabel="Filter by priority"
            selectedId={priorityFilter}
            onSelect={(id) => setPriorityFilter(id as 'all' | Priority)}
            options={PRIORITY_OPTIONS}
            trigger={
              <span className="inline-flex items-center gap-2">
                <span>{selectedPriorityLabel}</span>
                <ChevronDown className="h-3.5 w-3.5 text-espresso" />
              </span>
            }
            triggerClassName="btn-secondary py-2 text-xs"
          />
        </div>
      </div>

      {/* Items */}
      {filtered.length === 0 ? (
        <div className="surface-paper flex flex-col items-center justify-center py-16 text-center">
          <span className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-muted bg-cream text-espresso">
            {completedOnly ? <CheckCircle2 className="h-6 w-6" /> : <ListTodo className="h-6 w-6" />}
          </span>
          <p className="text-sm font-bold text-ink">
            {completedOnly ? 'No completed commitments yet' : 'No matching commitments'}
          </p>
          <p className="mt-1 max-w-sm text-xs text-espresso">
            {completedOnly
              ? 'Mark a commitment done from Overview or by speaking to Sayso.'
              : 'Adjust your filters or add a new commitment in the Voice tab.'}
          </p>
        </div>
      ) : (
        <div className={compact ? 'space-y-2' : 'space-y-3'}>
          {filtered.map((item) => {
            const overdueItem = isOverdue(item)
            return (
              <article
                key={item.id}
                className={`surface-interactive flex flex-col justify-between gap-4 sm:flex-row sm:items-center ${
                  compact ? 'px-4 py-3' : 'p-5'
                }`}
              >
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <h3
                      className={`text-sm font-bold ${
                        item.status === 'completed'
                          ? 'text-espresso line-through'
                          : 'text-ink'
                      }`}
                    >
                      {item.title}
                    </h3>
                    <span
                      className={`rounded-full border px-2 py-0.5 text-[10px] font-bold capitalize ${priorityBadgeClasses(
                        item.priority,
                      )}`}
                    >
                      {item.priority}
                    </span>
                    <span
                      className={`inline-flex items-center gap-1 rounded-full border px-2 py-0.5 text-[10px] font-bold capitalize ${statusBadgeClasses(
                        item.status,
                        overdueItem,
                      )}`}
                    >
                      {overdueItem && <AlertCircle className="h-2.5 w-2.5" />}
                      {overdueItem ? 'Overdue' : item.status}
                    </span>
                  </div>

                  {!compact && item.description && (
                    <p className="mt-1.5 text-xs leading-relaxed text-espresso">
                      {item.description}
                    </p>
                  )}

                  <div className="mt-2 flex flex-wrap items-center gap-4 text-xs text-espresso">
                    <span
                      className={`inline-flex items-center gap-1.5 font-medium ${
                        overdueItem ? 'text-danger' : ''
                      }`}
                    >
                      <Calendar className="h-3.5 w-3.5" />
                      {formatDeadline(item.deadline)}
                    </span>
                  </div>
                </div>

                <div className="flex shrink-0 items-center gap-2">
                  {item.status === 'completed' ? (
                    <ProgressButton
                      variant="secondary"
                      loadingLabel="Opening..."
                      successLabel="Reopened"
                      onClick={() => onReopen(item.id)}
                      className="px-3 py-1.5 text-xs"
                    >
                      <RotateCcw className="h-3.5 w-3.5" />
                      <span>Reopen</span>
                    </ProgressButton>
                  ) : (
                    <ProgressButton
                      variant="secondary"
                      loadingLabel="Saving..."
                      successLabel="Done"
                      onClick={() => onComplete(item.id)}
                      className="px-3 py-1.5 text-xs"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 text-accent" />
                      <span>Done</span>
                    </ProgressButton>
                  )}

                  <OriginMenu
                    ariaLabel={`More actions for ${item.title}`}
                    widthClass="w-40"
                    onSelect={(actionId) => {
                      if (actionId === 'edit') onEdit(item)
                      if (actionId === 'delete') onDelete(item)
                    }}
                    options={[
                      {
                        id: 'edit',
                        label: 'Edit details',
                        icon: <Pencil className="h-3.5 w-3.5" />,
                      },
                      {
                        id: 'delete',
                        label: 'Delete',
                        icon: <Trash2 className="h-3.5 w-3.5" />,
                        danger: true,
                      },
                    ]}
                    trigger={<MoreHorizontal className="h-4 w-4" />}
                    triggerClassName="flex h-9 w-9 items-center justify-center rounded-control border border-muted bg-paper text-ink transition-colors hover:border-ink hover:bg-warm/60"
                  />
                </div>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
