import { Calendar, MessageSquare, Search, X } from 'lucide-react'
import { useEffect, useMemo, useRef, useState } from 'react'
import { formatDeadline } from '../../lib/formatters'
import type { Commitment, ConversationRecord, NavSection } from '../../types'

interface SearchExpandProps {
  commitments: Commitment[]
  conversations: ConversationRecord[]
  onNavigate: (section: NavSection) => void
  onSelectCommitment?: (commitment: Commitment) => void
}

/**
 * Interactive Effect H: Search expand.
 * Search icon smoothly expands into a complete search input with the icon sliding
 * into its leading position. Searches real commitments and conversations live.
 * Supports keyboard focus and Escape to close.
 */
export function SearchExpand({
  commitments,
  conversations,
  onNavigate,
  onSelectCommitment,
}: SearchExpandProps) {
  const [expanded, setExpanded] = useState(false)
  const [query, setQuery] = useState('')
  const rootRef = useRef<HTMLDivElement | null>(null)
  const inputRef = useRef<HTMLInputElement | null>(null)

  useEffect(() => {
    if (expanded) {
      window.setTimeout(() => inputRef.current?.focus(), 60)
    }
  }, [expanded])

  useEffect(() => {
    if (!expanded) return
    const handleOutside = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setExpanded(false)
        setQuery('')
      }
    }
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') {
        setExpanded(false)
        setQuery('')
      }
    }
    document.addEventListener('mousedown', handleOutside)
    document.addEventListener('keydown', handleKey)
    return () => {
      document.removeEventListener('mousedown', handleOutside)
      document.removeEventListener('keydown', handleKey)
    }
  }, [expanded])

  const results = useMemo(() => {
    const q = query.trim().toLowerCase()
    if (!q) return { commitments: [], conversations: [] }

    const matchedCommitments = commitments
      .filter((c) => `${c.title} ${c.description || ''}`.toLowerCase().includes(q))
      .slice(0, 5)

    const matchedConversations = conversations
      .filter((conv) =>
        `${conv.user_message} ${conv.assistant_message} ${conv.intent}`
          .toLowerCase()
          .includes(q),
      )
      .slice(0, 4)

    return { commitments: matchedCommitments, conversations: matchedConversations }
  }, [query, commitments, conversations])

  const hasQuery = query.trim().length > 0
  const totalMatches = results.commitments.length + results.conversations.length

  return (
    <div ref={rootRef} className="relative flex items-center">
      <div
        className={`relative flex h-10 items-center overflow-hidden rounded-full border transition-all duration-300 ${
          expanded
            ? 'w-56 border-ink bg-paper sm:w-72'
            : 'w-10 border-muted bg-paper hover:border-ink'
        }`}
        style={{ transitionTimingFunction: 'cubic-bezier(0.22, 1, 0.36, 1)' }}
      >
        <button
          type="button"
          onClick={() => setExpanded(true)}
          aria-label={expanded ? 'Search Sayso' : 'Open search'}
          className={`flex h-10 w-10 shrink-0 items-center justify-center text-ink transition-transform duration-300 ${
            expanded ? 'translate-x-0' : ''
          }`}
        >
          <Search className="h-4 w-4" />
        </button>

        <input
          ref={inputRef}
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Search Sayso..."
          tabIndex={expanded ? 0 : -1}
          aria-label="Search commitments and conversations"
          className={`w-full bg-transparent pr-8 text-xs font-medium text-ink placeholder:text-espresso/60 outline-none transition-opacity duration-200 ${
            expanded ? 'opacity-100' : 'pointer-events-none opacity-0'
          }`}
        />

        {expanded && (
          <button
            type="button"
            onClick={() => {
              setQuery('')
              setExpanded(false)
            }}
            aria-label="Close search"
            className="absolute right-2 flex h-6 w-6 items-center justify-center rounded-full text-espresso hover:bg-warm hover:text-ink"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        )}
      </div>

      {/* Live Results Popover */}
      {expanded && hasQuery && (
        <div
          role="region"
          aria-label="Search results"
          className="absolute right-0 top-full z-50 mt-2 w-72 origin-top-right animate-fade-in-up overflow-hidden rounded-panel border border-ink bg-paper shadow-[4px_4px_0px_0px_#0D0B09] sm:w-96"
        >
          {totalMatches === 0 ? (
            <div className="p-5 text-center text-xs text-espresso">
              No commitments or conversations match "{query.trim()}".
            </div>
          ) : (
            <div className="max-h-80 overflow-y-auto divide-y divide-muted/60">
              {results.commitments.length > 0 && (
                <div className="p-2">
                  <p className="px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-espresso">
                    Commitments
                  </p>
                  {results.commitments.map((c) => (
                    <button
                      key={c.id}
                      type="button"
                      onClick={() => {
                        setExpanded(false)
                        setQuery('')
                        if (onSelectCommitment) {
                          onSelectCommitment(c)
                        } else {
                          onNavigate(c.status === 'completed' ? 'completed' : 'commitments')
                        }
                      }}
                      className="flex w-full items-start gap-2.5 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-warm/60"
                    >
                      <Calendar className="mt-0.5 h-3.5 w-3.5 shrink-0 text-accent" />
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-ink">{c.title}</p>
                        <p className="text-[11px] text-espresso">
                          {formatDeadline(c.deadline)} · {c.status}
                        </p>
                      </div>
                    </button>
                  ))}
                </div>
              )}

              {results.conversations.length > 0 && (
                <div className="p-2">
                  <p className="px-2.5 py-1 text-[10px] font-bold uppercase tracking-wider text-espresso">
                    Conversations
                  </p>
                  {results.conversations.map((conv) => (
                    <button
                      key={conv.id}
                      type="button"
                      onClick={() => {
                        setExpanded(false)
                        setQuery('')
                        onNavigate('history')
                      }}
                      className="flex w-full items-start gap-2.5 rounded-control px-2.5 py-2 text-left transition-colors hover:bg-warm/60"
                    >
                      <MessageSquare className="mt-0.5 h-3.5 w-3.5 shrink-0 text-espresso" />
                      <div className="min-w-0">
                        <p className="truncate text-xs font-semibold text-ink">
                          {conv.user_message}
                        </p>
                        <p className="truncate text-[11px] text-espresso">
                          {conv.assistant_message}
                        </p>
                      </div>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  )
}
