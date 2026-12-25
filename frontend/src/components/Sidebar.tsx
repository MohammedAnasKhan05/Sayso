import { AudioLines, Menu, X } from 'lucide-react'
import { useState } from 'react'
import type { Commitment, ConversationRecord, NavSection } from '../types'
import { SearchExpand } from './ui/SearchExpand'
import { TabPillGlide } from './ui/TabPillGlide'

interface SidebarProps {
  active: NavSection
  onSelect: (section: NavSection) => void
  pendingCount: number
  completedCount: number
  commitments: Commitment[]
  conversations: ConversationRecord[]
  onSelectCommitment: (commitment: Commitment) => void
}

const NAV_ITEMS: Array<{ id: NavSection; label: string }> = [
  { id: 'overview', label: 'Overview' },
  { id: 'voice', label: 'Voice' },
  { id: 'commitments', label: 'Commitments' },
  { id: 'completed', label: 'Completed' },
  { id: 'history', label: 'History' },
  { id: 'settings', label: 'Settings' },
]

/**
 * Clean editorial top navigation header for Sayso.
 * Removes dark SaaS sidebar and internal pipeline health widgets from normal UI.
 */
export function Sidebar({
  active,
  onSelect,
  pendingCount,
  completedCount,
  commitments,
  conversations,
  onSelectCommitment,
}: SidebarProps) {
  const [mobileOpen, setMobileOpen] = useState(false)

  const handleSelect = (section: NavSection) => {
    onSelect(section)
    setMobileOpen(false)
  }

  return (
    <header className="sticky top-0 z-30 border-b border-muted bg-cream/95 backdrop-blur-sm">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-4 sm:px-6 lg:px-8">
        {/* Brand */}
        <button
          type="button"
          onClick={() => handleSelect('overview')}
          className="flex shrink-0 items-center gap-2.5 text-left"
          aria-label="Sayso home"
        >
          <span className="flex h-9 w-9 items-center justify-center rounded-control border border-ink bg-ink text-cream">
            <AudioLines className="h-4 w-4 text-accent" />
          </span>
          <span className="font-display text-lg font-black tracking-tight text-ink">
            Sayso
          </span>
        </button>

        {/* Desktop Gliding Tab Nav */}
        <div className="hidden lg:block">
          <TabPillGlide
            variant="nav"
            ariaLabel="Primary navigation"
            activeId={active}
            onChange={handleSelect}
            items={NAV_ITEMS.map((item) => ({
              ...item,
              badge:
                item.id === 'commitments'
                  ? pendingCount
                  : item.id === 'completed'
                    ? completedCount
                    : undefined,
            }))}
          />
        </div>

        {/* Right Controls: Expanding Search + Mobile Drawer Trigger */}
        <div className="flex items-center gap-2">
          <SearchExpand
            commitments={commitments}
            conversations={conversations}
            onNavigate={handleSelect}
            onSelectCommitment={onSelectCommitment}
          />
          <button
            type="button"
            onClick={() => setMobileOpen((v) => !v)}
            className="flex h-10 w-10 items-center justify-center rounded-full border border-muted bg-paper text-ink transition-colors hover:border-ink lg:hidden"
            aria-label="Toggle navigation menu"
            aria-expanded={mobileOpen}
          >
            {mobileOpen ? <X className="h-4 w-4" /> : <Menu className="h-4 w-4" />}
          </button>
        </div>
      </div>

      {/* Mobile Navigation Drawer */}
      {mobileOpen && (
        <nav
          aria-label="Mobile navigation"
          className="border-t border-muted bg-paper px-4 py-3 lg:hidden"
        >
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {NAV_ITEMS.map((item) => {
              const isActive = active === item.id
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => handleSelect(item.id)}
                  className={`flex items-center justify-between rounded-control border px-3 py-2 text-xs font-semibold transition-colors ${
                    isActive
                      ? 'border-ink bg-ink text-cream'
                      : 'border-muted bg-cream text-ink hover:border-ink'
                  }`}
                >
                  <span>{item.label}</span>
                  {item.id === 'commitments' && pendingCount > 0 && (
                    <span className="rounded-full bg-accent px-1.5 py-0.5 text-[10px] font-bold text-white">
                      {pendingCount}
                    </span>
                  )}
                  {item.id === 'completed' && completedCount > 0 && (
                    <span className="rounded-full bg-warm px-1.5 py-0.5 text-[10px] font-bold text-ink">
                      {completedCount}
                    </span>
                  )}
                </button>
              )
            })}
          </div>
        </nav>
      )}
    </header>
  )
}
