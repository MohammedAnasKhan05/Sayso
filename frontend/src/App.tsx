import { AlertCircle, CheckCircle2, RefreshCw } from 'lucide-react'
import { useCallback, useEffect, useState } from 'react'
import { CommitmentList } from './components/CommitmentList'
import { ConfirmDeleteModal } from './components/ConfirmDeleteModal'
import { ConversationHistory } from './components/ConversationHistory'
import { DashboardOverview } from './components/DashboardOverview'
import { EditCommitmentModal } from './components/EditCommitmentModal'
import { SettingsView } from './components/SettingsView'
import { Sidebar } from './components/Sidebar'
import { SkeletonHandoff } from './components/ui/SkeletonHandoff'
import { VoiceAssistant } from './components/VoiceAssistant'
import { api } from './lib/api'
import {
  SUPPORTED_SPEAKERS,
  type AppSettings,
  type Commitment,
  type CommitmentUpdatePayload,
  type ConversationRecord,
  type NavSection,
  type SpeakerName,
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

  const refreshAll = useCallback(async () => {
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
    void refreshAll()
  }, [refreshAll])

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
            <SettingsView settings={settings} onChange={updateSettings} />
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
