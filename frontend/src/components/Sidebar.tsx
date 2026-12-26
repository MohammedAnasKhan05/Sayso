import { AudioLines, LogOut, Menu, X } from 'lucide-react'
import { useState } from 'react'
import type { Commitment, ConversationRecord, NavSection, UserProfile } from '../types'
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
  user: UserProfile
  onLogout: () => void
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
  user,
  onLogout,
}: SidebarProps) {
  const [mobileOpen, setMobileOpen] = useState(false)

  const handleSelect = (section: NavSection) => {
    onSelect(section)
    setMobileOpen(false)
  }

  const userInitial = (user.name || user.email || 'U').trim().charAt(0).toUpperCase()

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

        {/* Right Controls: Expanding Search + User/Logout + Mobile Drawer Trigger */}
        <div className="flex items-center gap-2">
          <SearchExpand
            commitments={commitments}
            conversations={conversations}
            onNavigate={handleSelect}
            onSelectCommitment={onSelectCommitment}
          />
          <button
            type="button"
            onClick={() => handleSelect('settings')}
            className="hidden h-10 items-center gap-2 rounded-full border border-muted bg-paper pl-1.5 pr-3 text-xs font-semibold text-ink transition-colors hover:border-ink sm:inline-flex"
            title={user.email}
            aria-label={`Signed in as ${user.name}`}
          >
            <span className="flex h-7 w-7 items-center justify-center rounded-full border border-ink bg-warm text-[11px] font-black text-ink">
              {userInitial}
            </span>
            <span className="max-w-[96px] truncate">{user.name}</span>
          </button>
          <button
            type="button"
            onClick={onLogout}
            className="hidden h-10 w-10 items-center justify-center rounded-full border border-muted bg-paper text-espresso transition-colors hover:border-ink hover:bg-warm/60 hover:text-ink sm:inline-flex"
            title="Log out"
            aria-label="Log out"
          >
            <LogOut className="h-4 w-4" />
          </button>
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
          <div className="mb-3 flex items-center justify-between gap-3 rounded-control border border-muted bg-cream px-3 py-2">
            <div className="flex min-w-0 items-center gap-2.5">
              <span className="flex h-7 w-7 shrink-0 items-center justify-center rounded-full border border-ink bg-warm text-[11px] font-black text-ink">
                {userInitial}
              </span>
              <div className="min-w-0">
                <p className="truncate text-xs font-bold text-ink">{user.name}</p>
                <p className="truncate text-[11px] text-espresso">{user.email}</p>
              </div>
            </div>
            <button
              type="button"
              onClick={() => {
                setMobileOpen(false)
                onLogout()
              }}
              className="btn-secondary shrink-0 px-2.5 py-1.5 text-[11px]"
            >
              <LogOut className="h-3.5 w-3.5" />
              <span>Log out</span>
            </button>
          </div>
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
