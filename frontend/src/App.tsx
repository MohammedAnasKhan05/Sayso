import { AlertCircle, AudioLines, CheckCircle2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { AuthPage } from './components/AuthPage'
import { CommitmentList } from './components/CommitmentList'
import { ConfirmDeleteModal } from './components/ConfirmDeleteModal'
import { ConversationHistory } from './components/ConversationHistory'
import { DashboardOverview } from './components/DashboardOverview'
import { EditCommitmentModal } from './components/EditCommitmentModal'
import { SettingsView } from './components/SettingsView'
import { Sidebar } from './components/Sidebar'
import { SkeletonHandoff } from './components/ui/SkeletonHandoff'
import { VoiceAssistant } from './components/VoiceAssistant'
import {
  api,
  clearAuthToken,
  getAuthToken,
  setAuthToken,
  setOnUnauthorized,
} from './lib/api'
import {
  SUPPORTED_SPEAKERS,
  type AppSettings,
  type AuthResponse,
  type Commitment,
  type CommitmentUpdatePayload,
  type ConversationRecord,
  type NavSection,
  type SpeakerName,
  type UserProfile,
} from './types'

interface Toast {
  id: number
  type: 'success' | 'error'
  message: string
}

const SETTINGS_STORAGE_KEY = 'sayso-settings-v1'

const DEFAULT_SETTINGS: AppSettings = {
  autoPlayVoice: true,
  confirmBeforeDelete: true,
  compactCards: false,
  reduceMotion: false,
  speaker: 'Ryan',
}

function loadSettings(): AppSettings {
  try {
    const raw = localStorage.getItem(SETTINGS_STORAGE_KEY)
    if (!raw) return DEFAULT_SETTINGS
    const parsed = JSON.parse(raw) as Partial<AppSettings>
    const speaker: SpeakerName = SUPPORTED_SPEAKERS.includes(parsed.speaker as SpeakerName)
      ? (parsed.speaker as SpeakerName)
      : 'Ryan'
    return {
      autoPlayVoice: typeof parsed.autoPlayVoice === 'boolean' ? parsed.autoPlayVoice : true,
      confirmBeforeDelete:
        typeof parsed.confirmBeforeDelete === 'boolean' ? parsed.confirmBeforeDelete : true,
      compactCards: typeof parsed.compactCards === 'boolean' ? parsed.compactCards : false,
      reduceMotion: typeof parsed.reduceMotion === 'boolean' ? parsed.reduceMotion : false,
      speaker,
    }
  } catch {
    return DEFAULT_SETTINGS
  }
}

export default function App() {
  const [user, setUser] = useState<UserProfile | null>(null)
  const [authChecking, setAuthChecking] = useState(true)
  const [section, setSection] = useState<NavSection>('overview')
  const [settings, setSettings] = useState<AppSettings>(loadSettings)
  const [commitments, setCommitments] = useState<Commitment[]>([])
  const [conversations, setConversations] = useState<ConversationRecord[]>([])
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [editing, setEditing] = useState<Commitment | null>(null)
  const [deleting, setDeleting] = useState<Commitment | null>(null)
  const [toast, setToast] = useState<Toast | null>(null)

  useEffect(() => {
    try {
      localStorage.setItem(SETTINGS_STORAGE_KEY, JSON.stringify(settings))
    } catch {
      // Ignore storage quota errors
    }
    document.documentElement.setAttribute(
      'data-reduced-motion',
      settings.reduceMotion ? 'true' : 'false',
    )
  }, [settings])

  const updateSettings = useCallback((patch: Partial<AppSettings>) => {
    setSettings((prev) => ({ ...prev, ...patch }))
  }, [])

  const showToast = useCallback((type: 'success' | 'error', message: string) => {
    const id = Date.now()
    setToast({ id, type, message })
    window.setTimeout(() => {
      setToast((prev) => (prev?.id === id ? null : prev))
    }, 3500)
  }, [])

  const clearSessionState = useCallback(() => {
    clearAuthToken()
    setUser(null)
    setCommitments([])
    setConversations([])
    setEditing(null)
    setDeleting(null)
    setLoadError(null)
    setSection('overview')
    setLoading(false)
  }, [])

  const handleLogout = useCallback(() => {
    clearSessionState()
    showToast('success', 'You have been logged out.')
  }, [clearSessionState, showToast])

  useEffect(() => {
    setOnUnauthorized(() => {
      clearSessionState()
    })
    return () => setOnUnauthorized(null)
  }, [clearSessionState])

  const refreshAll = useCallback(async () => {
    if (!getAuthToken()) return
    try {
      const [items, hist] = await Promise.all([
        api.getCommitments(),
        api.getConversations(100),
      ])
      setCommitments(items)
      setConversations(hist)
      setLoadError(null)
    } catch (err) {
      setLoadError(
        err instanceof Error
          ? `Could not load your data: ${err.message}`
          : 'Could not load your data.',
      )
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    let active = true
    const token = getAuthToken()
    if (!token) {
      setAuthChecking(false)
      setLoading(false)
      return
    }
    api
      .getMe()
      .then(async (profile) => {
        if (!active) return
        setUser(profile)
        setLoading(true)
        await refreshAll()
      })
      .catch(() => {
        if (!active) return
        clearSessionState()
      })
      .finally(() => {
        if (active) setAuthChecking(false)
      })
    return () => {
      active = false
    }
  }, [clearSessionState, refreshAll])

  const handleAuthenticated = useCallback(
    (auth: AuthResponse) => {
      setAuthToken(auth.access_token)
      setCommitments([])
      setConversations([])
      setEditing(null)
      setDeleting(null)
      setLoadError(null)
      setSection('overview')
      setUser(auth.user)
      setLoading(true)
      void refreshAll()
    },
    [refreshAll],
  )

  const handleComplete = async (id: number) => {
    try {
      const updated = await api.completeCommitment(id)
      setCommitments((prev) => prev.map((c) => (c.id === id ? updated : c)))
      showToast('success', `Marked "${updated.title}" done.`)
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Failed to complete commitment.')
      throw err
    }
  }

  const handleReopen = async (id: number) => {
    try {
      const updated = await api.updateCommitment(id, { status: 'pending' })
      setCommitments((prev) => prev.map((c) => (c.id === id ? updated : c)))
      showToast('success', `Reopened "${updated.title}".`)
    } catch (err) {
      showToast('error', err instanceof Error ? err.message : 'Failed to reopen commitment.')
      throw err
    }
  }

  const handleUpdate = async (id: number, payload: CommitmentUpdatePayload) => {
    const updated = await api.updateCommitment(id, payload)
    setCommitments((prev) => prev.map((c) => (c.id === id ? updated : c)))
    showToast('success', `Updated "${updated.title}".`)
  }

  const handleDeleteRequest = (commitment: Commitment) => {
    // Always protect destructive delete through Hold-to-Confirm modal when enabled
    if (settings.confirmBeforeDelete) {
      setDeleting(commitment)
    } else {
      void handleDelete(commitment.id).catch((err) => {
        showToast('error', err instanceof Error ? err.message : 'Failed to delete commitment.')
      })
    }
  }

  const handleDelete = async (id: number) => {
    const result = await api.deleteCommitment(id)
    setCommitments((prev) => prev.filter((c) => c.id !== id))
    showToast('success', `Deleted "${result.title}".`)
  }

  if (authChecking) {
    return (
      <div className="flex min-h-screen flex-col items-center justify-center gap-3 bg-cream text-ink">
        <span className="flex h-11 w-11 items-center justify-center rounded-control border border-ink bg-ink text-accent">
          <AudioLines className="h-5 w-5 animate-pulse" />
        </span>
        <p className="text-xs font-semibold text-espresso">Checking your session...</p>
      </div>
    )
  }

  if (!user) {
    return <AuthPage onAuthenticated={handleAuthenticated} />
  }

  const pendingCount = commitments.filter((c) => c.status === 'pending').length
  const completedCount = commitments.filter((c) => c.status === 'completed').length

  return (
    <div className="flex min-h-screen flex-col bg-cream text-ink">
      <Sidebar
        active={section}
        onSelect={setSection}
        pendingCount={pendingCount}
        completedCount={completedCount}
        commitments={commitments}
        conversations={conversations}
        onSelectCommitment={(c) => {
          setSection(c.status === 'completed' ? 'completed' : 'commitments')
          setEditing(c)
        }}
        user={user}
        onLogout={handleLogout}
      />

      <main className="mx-auto w-full max-w-6xl flex-1 px-4 py-8 sm:px-6 lg:px-8 lg:py-10">
        {loadError && (
          <div className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-panel border border-danger/50 bg-danger-soft px-4 py-3 text-xs font-medium text-danger">
            <span className="flex items-center gap-2">
              <AlertCircle className="h-4 w-4 shrink-0" />
              {loadError}
            </span>
            <button
              type="button"
              onClick={() => void refreshAll()}
              className="inline-flex items-center gap-1.5 rounded-control border border-danger/40 bg-paper px-3 py-1 font-bold text-danger hover:bg-cream"
            >
              <RefreshCw className="h-3 w-3" />
              Retry
            </button>
          </div>
        )}

        <SkeletonHandoff loading={loading}>
          {section === 'overview' && (
            <DashboardOverview
              commitments={commitments}
              conversations={conversations}
              onNavigate={setSection}
              onComplete={handleComplete}
            />
          )}

          {section === 'voice' && (
            <VoiceAssistant
              key={user.id}
              userId={user.id}
              speaker={settings.speaker}
              onSpeakerChange={(speaker) => updateSettings({ speaker })}
              autoPlayVoice={settings.autoPlayVoice}
              onDataChanged={refreshAll}
            />
          )}

          {section === 'commitments' && (
            <CommitmentList
              title="Commitments"
              subtitle="Review, filter, edit, or complete everything you promised."
              commitments={commitments}
              compact={settings.compactCards}
              onComplete={handleComplete}
              onReopen={handleReopen}
              onEdit={setEditing}
              onDelete={handleDeleteRequest}
            />
          )}

          {section === 'completed' && (
            <CommitmentList
              title="Completed"
              subtitle="Promises you have kept and marked done."
              commitments={commitments}
              completedOnly
              compact={settings.compactCards}
              onComplete={handleComplete}
              onReopen={handleReopen}
              onEdit={setEditing}
              onDelete={handleDeleteRequest}
            />
          )}

          {section === 'history' && (
            <ConversationHistory conversations={conversations} onRefresh={refreshAll} />
          )}

          {section === 'settings' && (
            <SettingsView
              settings={settings}
              onChange={updateSettings}
              user={user}
              onLogout={handleLogout}
            />
          )}
        </SkeletonHandoff>
      </main>

      {/* Modals */}
      <EditCommitmentModal
        commitment={editing}
        onClose={() => setEditing(null)}
        onSave={handleUpdate}
      />
      <ConfirmDeleteModal
        commitment={deleting}
        onClose={() => setDeleting(null)}
        onConfirm={handleDelete}
      />

      {/* Notification Toast */}
      {toast && (
        <div
          role="status"
          aria-live="polite"
          className={`fixed bottom-5 right-5 z-50 flex animate-fade-in-up items-center gap-2.5 rounded-panel border border-ink px-4 py-3 text-xs font-bold shadow-[4px_4px_0px_0px_#0D0B09] ${
            toast.type === 'success'
              ? 'bg-accent-soft text-accent-dark'
              : 'bg-danger-soft text-danger'
          }`}
        >
          {toast.type === 'success' ? (
            <CheckCircle2 className="h-4 w-4 text-accent" />
          ) : (
            <AlertCircle className="h-4 w-4 text-danger" />
          )}
          <span>{toast.message}</span>
        </div>
      )}
    </div>
  )
}
