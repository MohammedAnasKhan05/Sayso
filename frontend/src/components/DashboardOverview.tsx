import {
  AlertCircle,
  ArrowRight,
  Calendar,
  CheckCircle2,
  MessageSquare,
  Mic,
} from 'lucide-react'
import {
  formatDeadline,
  formatRelativeTimestamp,
  intentBadgeMeta,
  isOverdue,
  priorityBadgeClasses,
} from '../lib/formatters'
import type { Commitment, ConversationRecord, NavSection } from '../types'
import { MagneticButton } from './ui/MagneticButton'
import { ProgressButton } from './ui/ProgressButton'

interface DashboardOverviewProps {
  commitments: Commitment[]
  conversations: ConversationRecord[]
  onNavigate: (section: NavSection) => void
  onComplete: (id: number) => Promise<void>
}

export function DashboardOverview({
  commitments,
  conversations,
  onNavigate,
  onComplete,
}: DashboardOverviewProps) {
  const pending = commitments.filter((c) => c.status === 'pending')
  const completed = commitments.filter((c) => c.status === 'completed')
  const overdue = pending.filter((c) => isOverdue(c))

  const upcoming = [...pending]
    .sort((a, b) => {
      if (!a.deadline && !b.deadline) return 0
      if (!a.deadline) return 1
      if (!b.deadline) return -1
      return a.deadline.localeCompare(b.deadline)
    })
    .slice(0, 5)

  const recentConversations = conversations.slice(0, 4)

  return (
    <div className="space-y-8 animate-fade-in-up">
      {/* Editorial Hero */}
      <section className="surface-warm relative overflow-hidden p-7 sm:p-10">
        <div className="flex flex-col justify-between gap-8 md:flex-row md:items-end">
          <div className="max-w-2xl">
            <h1 className="font-display text-3xl font-black leading-[1.08] tracking-tight text-ink sm:text-5xl">
              Say it.
              <span className="font-display-outline mt-1 block">
                Follow through.
              </span>
            </h1>
            <p className="mt-4 max-w-lg text-sm font-medium leading-relaxed text-espresso sm:text-base">
              We'll help you capture everyday promises by voice, confirm the details before
              saving, and keep your follow-ups calm and organized.
            </p>
          </div>

          <div className="flex shrink-0 flex-wrap gap-3">
            <MagneticButton
              type="button"
              onClick={() => onNavigate('voice')}
              className="btn-primary px-6 py-3"
            >
              <Mic className="h-4 w-4" />
              <span>Start talking</span>
            </MagneticButton>
            <MagneticButton
              type="button"
              onClick={() => onNavigate('commitments')}
              className="btn-secondary px-5 py-3"
            >
              <span>View list</span>
              <ArrowRight className="h-4 w-4" />
            </MagneticButton>
          </div>
        </div>
      </section>

      {/* Editorial Stat Strip */}
      <section className="grid grid-cols-1 gap-4 sm:grid-cols-3">
        {[
          {
            label: 'Open commitments',
            value: pending.length,
            note: overdue.length > 0 ? `${overdue.length} overdue` : 'On track',
            noteColor: overdue.length > 0 ? 'text-danger' : 'text-accent-dark',
            target: 'commitments' as NavSection,
          },
          {
            label: 'Completed',
            value: completed.length,
            note: 'Promises kept',
            noteColor: 'text-espresso',
            target: 'completed' as NavSection,
          },
          {
            label: 'Conversations',
            value: conversations.length,
            note: 'Saved exchanges',
            noteColor: 'text-espresso',
            target: 'history' as NavSection,
          },
        ].map((stat) => (
          <button
            key={stat.label}
            type="button"
            onClick={() => onNavigate(stat.target)}
            className="surface-interactive flex flex-col items-start justify-between p-6 text-left"
          >
            <span className="text-xs font-bold uppercase tracking-wider text-espresso">
              {stat.label}
            </span>
            <div className="mt-4 flex w-full items-baseline justify-between gap-2">
              <span className="font-display text-4xl font-black text-ink">
                {stat.value}
              </span>
              <span className={`inline-flex items-center gap-1 text-xs font-semibold ${stat.noteColor}`}>
                {stat.label === 'Open commitments' && overdue.length > 0 && (
                  <AlertCircle className="h-3.5 w-3.5" />
                )}
                {stat.note}
              </span>
            </div>
          </button>
        ))}
      </section>

      {/* Two-column editorial layout */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-5">
        {/* Upcoming Deadlines */}
        <section className="surface-paper p-6 lg:col-span-3">
          <div className="mb-5 flex items-end justify-between border-b border-muted/70 pb-3.5">
            <div>
              <h2 className="font-display text-lg font-extrabold text-ink">Up next</h2>
              <p className="text-xs text-espresso">Earliest deadlines first</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('commitments')}
              className="text-xs font-bold text-ink underline decoration-muted underline-offset-4 transition-colors hover:text-accent hover:decoration-accent"
            >
              See all
            </button>
          </div>

          {upcoming.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-control border border-dashed border-muted bg-cream/60 py-12 text-center">
              <span className="mb-3 flex h-11 w-11 items-center justify-center rounded-full border border-muted bg-paper text-ink">
                <Mic className="h-5 w-5" />
              </span>
              <p className="text-sm font-bold text-ink">Nothing on your plate yet</p>
              <p className="mt-1 max-w-xs text-xs text-espresso">
                Tap Start talking and say what you need to follow through on.
              </p>
              <MagneticButton
                type="button"
                onClick={() => onNavigate('voice')}
                className="btn-secondary mt-4 px-4 py-2 text-xs"
              >
                <Mic className="h-3.5 w-3.5" />
                <span>Open Voice</span>
              </MagneticButton>
            </div>
          ) : (
            <div className="divide-y divide-muted/60">
              {upcoming.map((item) => {
                const overdueItem = isOverdue(item)
                return (
                  <div
                    key={item.id}
                    className="flex flex-col justify-between gap-3 py-3.5 sm:flex-row sm:items-center"
                  >
                    <div className="min-w-0">
                      <p className="truncate text-sm font-bold text-ink">{item.title}</p>
                      <div className="mt-1 flex flex-wrap items-center gap-2 text-xs text-espresso">
                        <span
                          className={`inline-flex items-center gap-1 font-medium ${
                            overdueItem ? 'text-danger' : ''
                          }`}
                        >
                          <Calendar className="h-3.5 w-3.5" />
                          {formatDeadline(item.deadline)}
                          {overdueItem ? ' (Overdue)' : ''}
                        </span>
                        <span
                          className={`rounded-full border px-2 py-0.5 text-[10px] font-bold capitalize ${priorityBadgeClasses(
                            item.priority,
                          )}`}
                        >
                          {item.priority}
                        </span>
                      </div>
                    </div>

                    <ProgressButton
                      variant="secondary"
                      loadingLabel="Saving..."
                      successLabel="Done"
                      onClick={() => onComplete(item.id)}
                      className="shrink-0 px-3 py-1.5 text-xs"
                    >
                      <CheckCircle2 className="h-3.5 w-3.5 text-accent" />
                      <span>Done</span>
                    </ProgressButton>
                  </div>
                )
              })}
            </div>
          )}
        </section>

        {/* Recent Exchanges */}
        <section className="surface-paper p-6 lg:col-span-2">
          <div className="mb-5 flex items-end justify-between border-b border-muted/70 pb-3.5">
            <div>
              <h2 className="font-display text-lg font-extrabold text-ink">Recent</h2>
              <p className="text-xs text-espresso">Latest exchanges</p>
            </div>
            <button
              type="button"
              onClick={() => onNavigate('history')}
              className="text-xs font-bold text-ink underline decoration-muted underline-offset-4 transition-colors hover:text-accent hover:decoration-accent"
            >
              History
            </button>
          </div>

          {recentConversations.length === 0 ? (
            <div className="flex flex-col items-center justify-center rounded-control border border-dashed border-muted bg-cream/60 py-12 text-center">
              <MessageSquare className="mb-2.5 h-7 w-7 text-espresso/60" />
              <p className="text-sm font-bold text-ink">No exchanges yet</p>
              <p className="mt-1 text-xs text-espresso">Your voice notes will show up here.</p>
            </div>
          ) : (
            <div className="space-y-3">
              {recentConversations.map((conv) => {
                const badge = intentBadgeMeta(conv.intent)
                return (
                  <article
                    key={conv.id}
                    className="rounded-control border border-muted/80 bg-cream/55 p-3.5"
                  >
                    <div className="mb-1.5 flex items-center justify-between gap-2">
                      <span
                        className={`rounded-full border px-2 py-0.5 text-[10px] font-bold ${badge.classes}`}
                      >
                        {badge.label}
                      </span>
                      <span className="text-[11px] text-espresso">
                        {formatRelativeTimestamp(conv.created_at)}
                      </span>
                    </div>
                    <p className="line-clamp-1 text-xs font-bold text-ink">
                      {conv.user_message}
                    </p>
                    <p className="mt-1 line-clamp-2 text-xs text-espresso">
                      {conv.assistant_message}
                    </p>
                  </article>
                )
              })}
            </div>
          )}
        </section>
      </div>
    </div>
  )
}
