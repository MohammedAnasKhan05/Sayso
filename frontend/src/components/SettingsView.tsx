import { LogOut, User, Volume2 } from 'lucide-react'
import { SUPPORTED_SPEAKERS, type AppSettings, type SpeakerName, type UserProfile } from '../types'
import { OriginMenu } from './ui/OriginMenu'
import { ToggleSquash } from './ui/ToggleSquash'

interface SettingsViewProps {
  settings: AppSettings
  onChange: (patch: Partial<AppSettings>) => void
  user: UserProfile
  onLogout: () => void
}

export function SettingsView({ settings, onChange, user, onLogout }: SettingsViewProps) {
  return (
    <div className="mx-auto max-w-2xl space-y-6 animate-fade-in-up">
      <div className="border-b border-muted pb-5">
        <h2 className="font-display text-2xl font-extrabold tracking-tight text-ink sm:text-3xl">
          Settings
        </h2>
        <p className="mt-1.5 text-sm text-espresso">
          Adjust how Sayso speaks, confirms actions, and displays your commitments.
        </p>
      </div>

      {/* Signed-in Account */}
      <section className="surface-paper flex flex-col justify-between gap-4 p-6 sm:flex-row sm:items-center">
        <div className="flex items-center gap-3">
          <span className="flex h-10 w-10 shrink-0 items-center justify-center rounded-full border border-ink bg-warm text-ink">
            <User className="h-4 w-4" />
          </span>
          <div className="min-w-0">
            <h3 className="truncate text-sm font-bold text-ink">{user.name}</h3>
            <p className="truncate text-xs text-espresso">{user.email}</p>
          </div>
        </div>
        <button
          type="button"
          onClick={onLogout}
          className="btn-secondary shrink-0 px-4 py-2 text-xs"
        >
          <LogOut className="h-3.5 w-3.5" />
          <span>Log out</span>
        </button>
      </section>

      {/* Preferences with Toggle Squash */}
      <section className="surface-paper divide-y divide-muted/60 px-6 py-2">
        <ToggleSquash
          checked={settings.autoPlayVoice}
          onChange={(autoPlayVoice) => onChange({ autoPlayVoice })}
          label="Auto-play voice replies"
          description="Automatically play generated Qwen3-TTS audio when Sayso responds."
        />
        <ToggleSquash
          checked={settings.confirmBeforeDelete}
          onChange={(confirmBeforeDelete) => onChange({ confirmBeforeDelete })}
          label="Hold to confirm before deleting"
          description="Require the hold-to-delete confirmation modal before removing any commitment."
        />
        <ToggleSquash
          checked={settings.compactCards}
          onChange={(compactCards) => onChange({ compactCards })}
          label="Compact commitment rows"
          description="Tighten card spacing to view more commitments on screen at once."
        />
        <ToggleSquash
          checked={settings.reduceMotion}
          onChange={(reduceMotion) => onChange({ reduceMotion })}
          label="Reduce motion"
          description="Disable decorative motion and magnetic hover movement across Sayso."
        />
      </section>

      {/* Default Voice Speaker */}
      <section className="surface-warm flex flex-col justify-between gap-4 p-6 sm:flex-row sm:items-center">
        <div>
          <h3 className="text-sm font-bold text-ink">Default voice speaker</h3>
          <p className="mt-1 text-xs text-espresso">
            Sent directly to Qwen3-TTS when generating spoken responses.
          </p>
        </div>

        <OriginMenu
          ariaLabel="Select default speaker"
          selectedId={settings.speaker}
          onSelect={(id) => onChange({ speaker: id as SpeakerName })}
          options={SUPPORTED_SPEAKERS.map((name) => ({
            id: name,
            label: name,
            icon: <Volume2 className="h-3.5 w-3.5 text-accent" />,
          }))}
          trigger={
            <span className="inline-flex items-center gap-2">
              <Volume2 className="h-4 w-4 text-accent" />
              <span>{settings.speaker}</span>
            </span>
          }
          triggerClassName="btn-secondary min-w-[148px] justify-between"
        />
      </section>
    </div>
  )
}
