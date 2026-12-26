import {
  AlertTriangle,
  AudioLines,
  Calendar,
  Check,
  CheckCircle2,
  ChevronDown,
  Loader2,
  Mic,
  Pause,
  Play,
  RotateCcw,
  Send,
  ShieldCheck,
  Square,
  User,
  Volume2,
  X,
} from 'lucide-react'
import { useEffect, useRef, useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import {
  convertAudioBlobToWav16k,
  startPcmFallbackCapture,
  type PcmCaptureHandle,
} from '../lib/audio'
import { formatDeadline, intentBadgeMeta, priorityBadgeClasses } from '../lib/formatters'
import {
  SUPPORTED_SPEAKERS,
  type ConversationResponse,
  type PendingAction,
  type SpeakerName,
} from '../types'
import { AudioWaveform } from './AudioWaveform'
import { MagneticButton } from './ui/MagneticButton'
import { OriginMenu } from './ui/OriginMenu'
import { ProgressButton } from './ui/ProgressButton'

interface VoiceAssistantProps {
  userId: number
  speaker: SpeakerName
  onSpeakerChange: (speaker: SpeakerName) => void
  autoPlayVoice: boolean
  onDataChanged: () => Promise<void>
}

type WorkflowStage =
  | 'idle'
  | 'recording'
  | 'transcribing'
  | 'reasoning'
  | 'synthesizing'
  | 'speaking'

const EXAMPLE_PROMPTS = [
  'Remind me to send the proposal to Sarah on Friday, high priority.',
  'What are my open commitments?',
  'Mark my latest task as completed.',
]

export function VoiceAssistant({
  userId,
  speaker,
  onSpeakerChange,
  autoPlayVoice,
  onDataChanged,
}: VoiceAssistantProps) {
  const [stage, setStage] = useState<WorkflowStage>('idle')
  const [recordingSeconds, setRecordingSeconds] = useState(0)
  const [stream, setStream] = useState<MediaStream | null>(null)
  const [transcript, setTranscript] = useState('')
  const [lastResponse, setLastResponse] = useState<ConversationResponse | null>(null)
  const [pendingAction, setPendingAction] = useState<PendingAction | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [ttsWarning, setTtsWarning] = useState<string | null>(null)
  const [audioUrl, setAudioUrl] = useState<string | null>(null)
  const [isPlayingAudio, setIsPlayingAudio] = useState(false)
  const [textInput, setTextInput] = useState('')
  const [sessionId, setSessionId] = useState(
    () => `user-${userId}-${Math.random().toString(36).slice(2, 9)}`,
  )

  useEffect(() => {
    setSessionId(`user-${userId}-${Math.random().toString(36).slice(2, 9)}`)
    setTranscript('')
    setLastResponse(null)
    setPendingAction(null)
    setError(null)
    setTtsWarning(null)
  }, [userId])

  const mediaRecorderRef = useRef<MediaRecorder | null>(null)
  const pcmCaptureRef = useRef<PcmCaptureHandle | null>(null)
  const chunksRef = useRef<Blob[]>([])
  const timerRef = useRef<number | null>(null)
  const audioRef = useRef<HTMLAudioElement | null>(null)
  const activeStreamRef = useRef<MediaStream | null>(null)
  const audioUrlRef = useRef<string | null>(null)

  const cleanupRecordingStream = () => {
    if (timerRef.current !== null) {
      window.clearInterval(timerRef.current)
      timerRef.current = null
    }
    if (pcmCaptureRef.current) {
      pcmCaptureRef.current.dispose()
      pcmCaptureRef.current = null
    }
    if (activeStreamRef.current) {
      activeStreamRef.current.getTracks().forEach((t) => t.stop())
      activeStreamRef.current = null
    }
    setStream(null)
  }

  useEffect(() => {
    return () => {
      cleanupRecordingStream()
      if (audioRef.current) audioRef.current.pause()
      if (audioUrlRef.current) URL.revokeObjectURL(audioUrlRef.current)
    }
  }, [])

  const stopAudioPlayback = () => {
    if (audioRef.current) {
      audioRef.current.pause()
      audioRef.current.currentTime = 0
    }
    setIsPlayingAudio(false)
    setStage((prev) => (prev === 'speaking' ? 'idle' : prev))
  }

  const playWavBlob = async (blob: Blob) => {
    if (audioUrlRef.current) {
      URL.revokeObjectURL(audioUrlRef.current)
    }
    const url = URL.createObjectURL(blob)
    audioUrlRef.current = url
    setAudioUrl(url)

    const audio = new Audio(url)
    audioRef.current = audio

    audio.onplay = () => {
      setIsPlayingAudio(true)
      setStage('speaking')
    }
    audio.onpause = () => {
      setIsPlayingAudio(false)
      setStage((prev) => (prev === 'speaking' ? 'idle' : prev))
    }
    audio.onended = () => {
      setIsPlayingAudio(false)
      setStage('idle')
    }
    audio.onerror = () => {
      setIsPlayingAudio(false)
      setStage('idle')
      setTtsWarning('Generated WAV audio could not be played in the browser.')
    }

    if (autoPlayVoice) {
      try {
        await audio.play()
      } catch {
        setIsPlayingAudio(false)
        setStage('idle')
        setTtsWarning('Auto-play was blocked by your browser. Press Play to listen.')
      }
    } else {
      setStage('idle')
    }
  }

  const runConversationTurn = async (userText: string) => {
    setError(null)
    setTtsWarning(null)
    stopAudioPlayback()
    setTranscript(userText)
    setStage('reasoning')

    let convResponse: ConversationResponse
    try {
      convResponse = await api.sendConversation(userText, sessionId)
      setLastResponse(convResponse)
      setPendingAction(convResponse.pending_action ?? null)
      if (convResponse.error) {
        setError(convResponse.error)
      }
      await onDataChanged()
    } catch (err) {
      const msg = err instanceof Error ? err.message : 'Conversation request failed.'
      setError(msg)
      setStage('idle')
      throw err
    }

    if (convResponse.response_text?.trim()) {
      setStage('synthesizing')
      try {
        const wavBlob = await api.speakText(convResponse.response_text, speaker)
        await playWavBlob(wavBlob)
      } catch (err) {
        const msg = err instanceof Error ? err.message : 'Speech synthesis failed.'
        setTtsWarning(`Voice reply unavailable: ${msg}`)
        setStage('idle')
      }
    } else {
      setStage('idle')
    }
  }

  const startRecording = async () => {
    setError(null)
    setTtsWarning(null)
    stopAudioPlayback()

    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      setError('Microphone recording is not supported in this browser.')
      return
    }

    try {
      const mediaStream = await navigator.mediaDevices.getUserMedia({ audio: true })
      activeStreamRef.current = mediaStream
      setStream(mediaStream)
      chunksRef.current = []

      const mimeType = MediaRecorder.isTypeSupported('audio/webm;codecs=opus')
        ? 'audio/webm;codecs=opus'
        : MediaRecorder.isTypeSupported('audio/webm')
          ? 'audio/webm'
          : ''

      const recorder = mimeType
        ? new MediaRecorder(mediaStream, { mimeType })
        : new MediaRecorder(mediaStream)

      // Parallel silent PCM capture acts as a clean 16 kHz WAV fallback if
      // MediaRecorder produces an incomplete WebM/Opus container on Windows.
      pcmCaptureRef.current = startPcmFallbackCapture(mediaStream)

      recorder.ondataavailable = (event) => {
        if (event.data && event.data.size > 0) {
          chunksRef.current.push(event.data)
        }
      }

      recorder.onstop = async () => {
        const pcmWav = pcmCaptureRef.current?.stopAndBuildWav() ?? null
        pcmCaptureRef.current = null
        mediaRecorderRef.current = null
        cleanupRecordingStream()

        const blobType = recorder.mimeType || 'audio/webm'
        const rawExt = blobType.includes('ogg') ? 'ogg' : blobType.includes('mp4') ? 'm4a' : 'webm'
        const rawBlob = new Blob(chunksRef.current, { type: blobType })
        chunksRef.current = []

        let uploadBlob: Blob | null = null
        let uploadFilename = 'recording.wav'

        if (rawBlob.size >= 128) {
          try {
            uploadBlob = await convertAudioBlobToWav16k(rawBlob)
            uploadFilename = 'recording.wav'
          } catch {
            // MediaRecorder output couldn't be decoded by the browser; use clean PCM WAV fallback.
            if (pcmWav && pcmWav.size >= 128) {
              uploadBlob = pcmWav
              uploadFilename = 'recording.wav'
            } else {
              uploadBlob = rawBlob
              uploadFilename = `recording.${rawExt}`
            }
          }
        } else if (pcmWav && pcmWav.size >= 128) {
          uploadBlob = pcmWav
          uploadFilename = 'recording.wav'
        }

        if (!uploadBlob || uploadBlob.size < 128) {
          setError('Recording was too short. Please try speaking again.')
          setStage('idle')
          return
        }

        setStage('transcribing')
        try {
          const result = await api.transcribeAudio(uploadBlob, uploadFilename)
          if (!result.text?.trim()) {
            setError('No speech was recognized. Please try speaking clearly.')
            setStage('idle')
            return
          }
          await runConversationTurn(result.text.trim()).catch(() => {})
        } catch (err) {
          setError(err instanceof Error ? err.message : 'Speech recognition failed.')
          setStage('idle')
        }
      }

      mediaRecorderRef.current = recorder
      // Call start() without a timeslice so the browser emits one complete container on stop().
      recorder.start()
      setRecordingSeconds(0)
      setStage('recording')
      timerRef.current = window.setInterval(() => {
        setRecordingSeconds((s) => s + 1)
      }, 1000)
    } catch (err) {
      cleanupRecordingStream()
      const msg =
        err instanceof Error && err.name === 'NotAllowedError'
          ? 'Microphone access was denied. Please allow microphone permissions in your browser.'
          : 'Could not start microphone recording.'
      setError(msg)
      setStage('idle')
    }
  }

  const stopRecording = () => {
    const recorder = mediaRecorderRef.current
    if (recorder && recorder.state !== 'inactive') {
      recorder.stop()
    } else {
      cleanupRecordingStream()
      setStage('idle')
    }
  }

  const handleMicToggle = () => {
    if (stage === 'recording') {
      stopRecording()
    } else if (stage === 'idle' || stage === 'speaking') {
      void startRecording()
    }
  }

  const handleTextSubmit = async (e: FormEvent) => {
    e.preventDefault()
    const msg = textInput.trim()
    if (!msg || isBusy) return
    setTextInput('')
    await runConversationTurn(msg).catch(() => {})
  }

  const handleTogglePlay = () => {
    const audio = audioRef.current
    if (!audio) return
    if (audio.paused) {
      audio.play().catch(() => {})
    } else {
      audio.pause()
    }
  }

  const handleReplay = () => {
    const audio = audioRef.current
    if (!audio) return
    audio.currentTime = 0
    audio.play().catch(() => {})
  }

  const isBusy = stage === 'transcribing' || stage === 'reasoning' || stage === 'synthesizing'
  const formatTimer = (sec: number) => {
    const m = Math.floor(sec / 60)
    const s = sec % 60
    return `${String(m).padStart(2, '0')}:${String(s).padStart(2, '0')}`
  }

  const stageLabel: Record<WorkflowStage, string> = {
    idle: 'Ready when you are',
    recording: `Listening ${formatTimer(recordingSeconds)}`,
    transcribing: 'Transcribing your voice...',
    reasoning: 'Thinking through the details...',
    synthesizing: `Generating reply (${speaker})...`,
    speaking: `Speaking as ${speaker}`,
  }

  const waveformMode =
    stage === 'recording'
      ? 'recording'
      : stage === 'speaking'
        ? 'speaking'
        : isBusy
          ? 'processing'
          : 'idle'

  return (
    <div className="space-y-6 animate-fade-in-up">
      {/* Header with 9-Speaker Origin-Aware Menu */}
      <div className="flex flex-col justify-between gap-4 border-b border-muted pb-5 sm:flex-row sm:items-end">
        <div>
          <h2 className="font-display text-2xl font-black tracking-tight text-ink sm:text-3xl">
            Voice
          </h2>
          <p className="mt-1.5 text-sm text-espresso">
            Speak naturally. Sayso always asks before saving anything new.
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <span className="text-xs font-semibold text-espresso">Speaker</span>
          <OriginMenu
            ariaLabel="Choose voice speaker"
            selectedId={speaker}
            onSelect={(id) => onSpeakerChange(id as SpeakerName)}
            options={SUPPORTED_SPEAKERS.map((name) => ({
              id: name,
              label: name,
              icon: <Volume2 className="h-3.5 w-3.5 text-accent" />,
            }))}
            trigger={
              <span className="inline-flex items-center gap-2">
                <Volume2 className="h-3.5 w-3.5 text-accent" />
                <span>{speaker}</span>
                <ChevronDown className="h-3.5 w-3.5 text-espresso" />
              </span>
            }
            triggerClassName="btn-secondary min-w-[146px] justify-between py-2 text-xs"
            disabled={isBusy}
          />
        </div>
      </div>

      {/* Main Voice Studio */}
      <section className="surface-paper px-6 py-10 text-center">
        <div className="flex flex-col items-center">
          {/* Status Indicator */}
          <div
            className={`mb-8 inline-flex items-center gap-2 rounded-full border px-4 py-1.5 text-xs font-bold transition-colors ${
              stage === 'recording'
                ? 'border-ink bg-danger-soft text-danger'
                : isBusy
                  ? 'border-ink bg-warm text-ink'
                  : stage === 'speaking'
                    ? 'border-ink bg-accent-soft text-accent-dark'
                    : 'border-muted bg-cream text-espresso'
            }`}
          >
            {stage === 'recording' && (
              <span className="h-2 w-2 animate-pulse rounded-full bg-danger" />
            )}
            {isBusy && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
            {stage === 'speaking' && <Volume2 className="h-3.5 w-3.5" />}
            <span>{stageLabel[stage]}</span>
          </div>

          {/* Microphone Button */}
          <div className="relative flex items-center justify-center">
            {stage === 'recording' && (
              <>
                <span className="pointer-events-none absolute h-28 w-28 animate-pulse-ring rounded-full border-2 border-danger/60" />
                <span className="pointer-events-none absolute h-28 w-28 animate-pulse-ring-delay rounded-full border-2 border-ink/30" />
              </>
            )}
            {stage === 'speaking' && (
              <span className="pointer-events-none absolute h-28 w-28 animate-pulse-ring rounded-full border-2 border-accent/60" />
            )}

            <MagneticButton
              type="button"
              onClick={handleMicToggle}
              disabled={isBusy}
              strength={0.18}
              aria-label={stage === 'recording' ? 'Stop recording' : 'Start recording'}
              className={`relative z-10 flex h-28 w-28 items-center justify-center rounded-full border-2 border-ink shadow-[5px_5px_0px_0px_#0D0B09] transition-colors duration-200 disabled:cursor-not-allowed disabled:opacity-60 ${
                stage === 'recording'
                  ? 'bg-danger text-white hover:bg-[#9E2A20]'
                  : 'bg-accent text-white hover:bg-accent-dark'
              }`}
            >
              {stage === 'recording' ? (
                <Square className="h-8 w-8 fill-white text-white" />
              ) : isBusy ? (
                <Loader2 className="h-9 w-9 animate-spin text-white" />
              ) : (
                <Mic className="h-10 w-10 text-white" />
              )}
            </MagneticButton>
          </div>

          {stage === 'recording' && (
            <button
              type="button"
              onClick={stopRecording}
              className="btn-ink mt-6 rounded-full px-5 py-2 text-xs"
            >
              <Square className="h-3 w-3 fill-current" />
              <span>Stop & send</span>
            </button>
          )}

          {/* Audio Level Waveform */}
          <div className="mt-7 flex w-full justify-center">
            <AudioWaveform stream={stream} active={stage !== 'idle'} mode={waveformMode} />
          </div>

          {/* Text Input */}
          <form onSubmit={handleTextSubmit} className="mt-6 flex w-full max-w-xl gap-2.5">
            <input
              type="text"
              className="input-field"
              value={textInput}
              onChange={(e) => setTextInput(e.target.value)}
              placeholder="Or type a message to Sayso..."
              disabled={isBusy || stage === 'recording'}
            />
            <button
              type="submit"
              className="btn-ink shrink-0 px-4"
              disabled={!textInput.trim() || isBusy || stage === 'recording'}
              aria-label="Send message"
            >
              <Send className="h-4 w-4" />
            </button>
          </form>

          {/* Example Prompts */}
          <div className="mt-5 flex flex-wrap justify-center gap-2">
            {EXAMPLE_PROMPTS.map((prompt) => (
              <button
                key={prompt}
                type="button"
                disabled={isBusy || stage === 'recording'}
                onClick={() => void runConversationTurn(prompt).catch(() => {})}
                className="rounded-full border border-muted bg-cream px-3.5 py-1.5 text-[11px] font-medium text-espresso transition-colors hover:border-ink hover:bg-warm hover:text-ink disabled:opacity-40"
              >
                {prompt}
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Error Alert */}
      {error && (
        <div className="flex items-start gap-3 rounded-panel border border-danger/50 bg-danger-soft p-4 text-sm text-danger">
          <AlertTriangle className="mt-0.5 h-5 w-5 shrink-0" />
          <div className="flex-1">
            <p className="font-bold">Could not complete that request</p>
            <p className="mt-0.5 text-xs">{error}</p>
          </div>
          <button
            type="button"
            onClick={() => setError(null)}
            className="rounded-control p-1 hover:bg-paper/60"
            aria-label="Dismiss error"
          >
            <X className="h-4 w-4" />
          </button>
        </div>
      )}

      {/* Voice Reply Warning */}
      {ttsWarning && (
        <div className="flex items-start gap-3 rounded-panel border border-muted bg-warm/70 p-4 text-xs font-medium text-ink">
          <Volume2 className="mt-0.5 h-4 w-4 shrink-0 text-espresso" />
          <span className="flex-1">{ttsWarning}</span>
          <button
            type="button"
            onClick={() => setTtsWarning(null)}
            className="rounded p-0.5 text-espresso hover:bg-paper/60 hover:text-ink"
            aria-label="Dismiss voice warning"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

      {/* Pending Confirmation Card */}
      {pendingAction && pendingAction.presented_for_confirmation && (
        <section className="surface-warm border-ink p-6 animate-fade-in-up">
          <div className="mb-4 flex flex-wrap items-center justify-between gap-2">
            <div className="flex items-center gap-2 text-ink">
              <ShieldCheck className="h-5 w-5 text-accent" />
              <h3 className="font-display text-sm font-extrabold">
                {pendingAction.action_type === 'DELETE_COMMITMENT'
                  ? 'Confirm before deleting'
                  : 'Confirm before saving'}
              </h3>
            </div>
            <span className="rounded-full border border-ink bg-paper px-2.5 py-0.5 text-[11px] font-bold text-ink">
              Not saved yet
            </span>
          </div>

          {pendingAction.commitment && (
            <div className="mb-5 grid grid-cols-1 gap-4 rounded-control border border-muted bg-paper p-4 sm:grid-cols-2">
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-espresso">
                  Title
                </p>
                <p className="mt-0.5 text-sm font-bold text-ink">
                  {pendingAction.commitment.title || '—'}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-espresso">
                  Deadline
                </p>
                <p className="mt-0.5 inline-flex items-center gap-1.5 text-sm font-medium text-ink">
                  <Calendar className="h-3.5 w-3.5 text-accent" />
                  {formatDeadline(pendingAction.commitment.deadline ?? null)}
                </p>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-espresso">
                  Priority
                </p>
                <span
                  className={`mt-1 inline-block rounded-full border px-2.5 py-0.5 text-[11px] font-bold capitalize ${priorityBadgeClasses(
                    pendingAction.commitment.priority || 'medium',
                  )}`}
                >
                  {pendingAction.commitment.priority || 'medium'}
                </span>
              </div>
              <div>
                <p className="text-[10px] font-bold uppercase tracking-wider text-espresso">
                  Notes
                </p>
                <p className="mt-0.5 text-xs text-espresso">
                  {pendingAction.commitment.description || 'None'}
                </p>
              </div>
            </div>
          )}

          <div className="flex flex-wrap items-center gap-3">
            <ProgressButton
              loadingLabel="Saving..."
              successLabel="Confirmed"
              disabled={isBusy}
              onClick={() => runConversationTurn('Yes, please confirm and proceed.')}
              className="text-xs"
            >
              <Check className="h-4 w-4" />
              <span>Confirm & save</span>
            </ProgressButton>
            <button
              type="button"
              disabled={isBusy}
              onClick={() => void runConversationTurn('No, cancel that.').catch(() => {})}
              className="btn-secondary text-xs"
            >
              <X className="h-4 w-4" />
              <span>Cancel</span>
            </button>
            <span className="text-xs text-espresso">Or reply using your voice.</span>
          </div>
        </section>
      )}

      {/* Recognized Speech & Sayso Reply */}
      {(transcript || lastResponse) && (
        <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
          <article className="surface-paper p-5">
            <div className="mb-3 flex items-center gap-2.5">
              <span className="flex h-8 w-8 items-center justify-center rounded-control border border-muted bg-cream text-ink">
                <User className="h-4 w-4" />
              </span>
              <div>
                <h3 className="text-sm font-bold text-ink">You said</h3>
                <p className="text-[11px] text-espresso">Recognized speech</p>
              </div>
            </div>
            <p className="text-sm leading-relaxed text-ink">
              {transcript || 'Waiting for input...'}
            </p>
          </article>

          <article className="surface-paper p-5">
            <div className="mb-3 flex items-center justify-between gap-2">
              <div className="flex items-center gap-2.5">
                <span className="flex h-8 w-8 items-center justify-center rounded-control border border-ink bg-ink text-accent">
                  <AudioLines className="h-4 w-4" />
                </span>
                <div>
                  <h3 className="text-sm font-bold text-ink">Sayso</h3>
                  <p className="text-[11px] text-espresso">Speaker: {speaker}</p>
                </div>
              </div>
              {lastResponse && (
                <span
                  className={`rounded-full border px-2.5 py-0.5 text-[10px] font-bold ${
                    intentBadgeMeta(lastResponse.intent).classes
                  }`}
                >
                  {intentBadgeMeta(lastResponse.intent).label}
                </span>
              )}
            </div>

            <p className="text-sm leading-relaxed text-ink">
              {lastResponse?.response_text || (isBusy ? 'Thinking...' : '—')}
            </p>

            {lastResponse?.action_executed && lastResponse.action_type && (
              <div className="mt-3 inline-flex items-center gap-1.5 rounded-full border border-accent/40 bg-accent-soft px-3 py-1 text-xs font-bold text-accent-dark">
                <CheckCircle2 className="h-3.5 w-3.5" />
                <span>
                  {lastResponse.action_type}
                  {lastResponse.commitment ? `: "${lastResponse.commitment.title}"` : ''}
                </span>
              </div>
            )}

            {audioUrl && (
              <div className="mt-4 flex flex-wrap items-center gap-2 border-t border-muted/60 pt-3">
                <button
                  type="button"
                  onClick={handleTogglePlay}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  {isPlayingAudio ? <Pause className="h-3.5 w-3.5" /> : <Play className="h-3.5 w-3.5" />}
                  <span>{isPlayingAudio ? 'Pause' : 'Play'}</span>
                </button>
                <button
                  type="button"
                  onClick={handleReplay}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  <RotateCcw className="h-3.5 w-3.5" />
                  <span>Replay</span>
                </button>
                <button
                  type="button"
                  onClick={stopAudioPlayback}
                  className="btn-secondary px-3 py-1.5 text-xs"
                >
                  <Square className="h-3.5 w-3.5" />
                  <span>Stop</span>
                </button>
                <span className="ml-auto inline-flex items-center gap-1 text-[11px] font-semibold text-espresso">
                  <Volume2 className="h-3.5 w-3.5" />
                  WAV
                </span>
              </div>
            )}
          </article>
        </div>
      )}
    </div>
  )
}
