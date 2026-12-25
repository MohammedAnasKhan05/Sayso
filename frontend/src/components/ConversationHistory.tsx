import { AudioLines, History, RefreshCw, User } from 'lucide-react'
import { formatRelativeTimestamp, intentBadgeMeta } from '../lib/formatters'
import type { ConversationRecord } from '../types'
import { ProgressButton } from './ui/ProgressButton'

interface ConversationHistoryProps {
  conversations: ConversationRecord[]
  onRefresh: () => Promise<void>
}

export function ConversationHistory({ conversations, onRefresh }: ConversationHistoryProps) {
  return (
    <div className="space-y-6 animate-fade-in-up">
      <div className="flex flex-col justify-between gap-4 border-b border-muted pb-5 sm:flex-row sm:items-end">
        <div>
          <h2 className="font-display text-2xl font-black tracking-tight text-ink sm:text-3xl">
            History
          </h2>
          <p className="mt-1.5 text-sm text-espresso">
            Your saved conversations with Sayso.
          </p>
        </div>

        <ProgressButton
          variant="secondary"
          loadingLabel="Refreshing..."
          successLabel="Updated"
          onClick={onRefresh}
          className="w-fit text-xs"
        >
          <RefreshCw className="h-3.5 w-3.5" />
          <span>Refresh</span>
        </ProgressButton>
      </div>

      {conversations.length === 0 ? (
        <div className="surface-paper flex flex-col items-center justify-center py-16 text-center">
          <span className="mb-3 flex h-12 w-12 items-center justify-center rounded-full border border-muted bg-cream text-espresso">
            <History className="h-6 w-6" />
          </span>
          <p className="text-sm font-bold text-ink">No conversations yet</p>
          <p className="mt-1 max-w-sm text-xs text-espresso">
            Open Voice and speak to Sayso to start building your history.
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {conversations.map((conv) => {
            const meta = intentBadgeMeta(conv.intent)
            return (
              <article key={conv.id} className="surface-paper space-y-4 p-5">
                <div className="flex items-center justify-between gap-3 border-b border-muted/60 pb-3">
                  <span
                    className={`rounded-full border px-2.5 py-0.5 text-[11px] font-bold ${meta.classes}`}
                  >
                    {meta.label}
                  </span>
                  <span className="text-xs font-medium text-espresso">
                    {formatRelativeTimestamp(conv.created_at)}
                  </span>
                </div>

                {/* User */}
                <div className="flex items-start gap-3">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control border border-muted bg-cream text-ink">
                    <User className="h-4 w-4" />
                  </span>
                  <div className="min-w-0 flex-1 rounded-control border border-muted/80 bg-cream/65 px-4 py-2.5">
                    <p className="mb-0.5 text-[10px] font-bold uppercase tracking-wider text-espresso">
                      You
                    </p>
                    <p className="text-sm text-ink">{conv.user_message}</p>
                  </div>
                </div>

                {/* Sayso */}
                <div className="flex items-start gap-3">
                  <span className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control border border-ink bg-ink text-accent">
                    <AudioLines className="h-4 w-4" />
                  </span>
                  <div className="min-w-0 flex-1 rounded-control border border-muted/80 bg-warm/50 px-4 py-2.5">
                    <p className="mb-0.5 text-[10px] font-bold uppercase tracking-wider text-espresso">
                      Sayso
                    </p>
                    <p className="text-sm leading-relaxed text-ink">
                      {conv.assistant_message}
                    </p>
                  </div>
                </div>
              </article>
            )
          })}
        </div>
      )}
    </div>
  )
}
