import {
  AlertCircle,
  ArrowRight,
  AudioLines,
  Eye,
  EyeOff,
  Lock,
  Mail,
  ShieldCheck,
  User,
} from 'lucide-react'
import { useState, type FormEvent } from 'react'
import { api } from '../lib/api'
import type { AuthResponse } from '../types'
import { ProgressButton } from './ui/ProgressButton'
import { TabPillGlide } from './ui/TabPillGlide'

type AuthMode = 'login' | 'register'

interface AuthPageProps {
  onAuthenticated: (auth: AuthResponse) => void
}

export function AuthPage({ onAuthenticated }: AuthPageProps) {
  const [mode, setMode] = useState<AuthMode>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [status, setStatus] = useState<'idle' | 'loading' | 'success' | 'error'>('idle')

  const handleModeChange = (next: AuthMode) => {
    setMode(next)
    setError(null)
    setStatus('idle')
  }

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault()
    if (status === 'loading') return
    setError(null)

    const trimmedEmail = email.trim()
    const trimmedName = name.trim()

    if (mode === 'register' && !trimmedName) {
      setError('Please enter your name.')
      return
    }
    if (!trimmedEmail || !trimmedEmail.includes('@')) {
      setError('Please enter a valid email address.')
      return
    }
    if (mode === 'register' && password.length < 6) {
      setError('Password must be at least 6 characters long.')
      return
    }
    if (!password) {
      setError('Please enter your password.')
      return
    }

    setStatus('loading')
    try {
      const auth =
        mode === 'register'
          ? await api.register(trimmedName, trimmedEmail, password)
          : await api.login(trimmedEmail, password)
      setStatus('success')
      onAuthenticated(auth)
    } catch (err) {
      setStatus('error')
      setError(
        err instanceof Error
          ? err.message
          : mode === 'register'
            ? 'Could not create your account.'
            : 'Could not log you in.',
      )
      window.setTimeout(() => {
        setStatus((prev) => (prev === 'error' ? 'idle' : prev))
      }, 1500)
    }
  }

  return (
    <div className="flex min-h-screen flex-col bg-cream text-ink">
      {/* Minimal Brand Header */}
      <header className="border-b border-muted bg-cream/95">
        <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-4 sm:px-6 lg:px-8">
          <div className="flex items-center gap-2.5">
            <span className="flex h-9 w-9 items-center justify-center rounded-control border border-ink bg-ink text-cream">
              <AudioLines className="h-4 w-4 text-accent" />
            </span>
            <span className="font-display text-lg font-black tracking-tight text-ink">
              Sayso
            </span>
          </div>
          <span className="hidden text-xs font-semibold text-espresso sm:inline">
            Private commitments workspace
          </span>
        </div>
      </header>

      {/* Main Editorial Split Layout */}
      <main className="mx-auto flex w-full max-w-6xl flex-1 items-center px-4 py-10 sm:px-6 lg:px-8">
        <div className="grid w-full grid-cols-1 items-center gap-10 lg:grid-cols-12 lg:gap-12">
          {/* Brand Copy */}
          <div className="lg:col-span-7">
            <p className="mb-3 inline-flex items-center gap-2 rounded-full border border-muted bg-warm px-3.5 py-1 text-xs font-bold text-ink">
              <ShieldCheck className="h-3.5 w-3.5 text-accent" />
              <span>Your promises stay yours</span>
            </p>
            <h1 className="font-display text-4xl font-black leading-[1.08] tracking-tight text-ink sm:text-5xl">
              Say it.
              <span className="font-display-outline mt-1 block">
                We&apos;ll help you
              </span>
              <span className="mt-1 block text-accent">follow through.</span>
            </h1>
            <p className="mt-5 max-w-lg text-sm leading-relaxed text-espresso sm:text-base">
              Speak naturally about tasks, deadlines, and follow-ups. Sign in to keep
              your commitments, voice drafts, and conversation history strictly private
              to your account.
            </p>

            <div className="mt-8 grid max-w-lg grid-cols-1 gap-3 sm:grid-cols-2">
              <div className="surface-warm p-4">
                <p className="text-xs font-bold text-ink">Isolated per account</p>
                <p className="mt-1 text-xs text-espresso">
                  Every commitment and chat turn is scoped strictly to your login.
                </p>
              </div>
              <div className="surface-paper p-4">
                <p className="text-xs font-bold text-ink">Confirm before saving</p>
                <p className="mt-1 text-xs text-espresso">
                  Sayso always asks for your go-ahead before storing anything new.
                </p>
              </div>
            </div>
          </div>

          {/* Auth Card */}
          <div className="lg:col-span-5">
            <section className="surface-paper p-6 shadow-[6px_6px_0px_0px_#0D0B09] sm:p-8">
              <div className="mb-6 flex flex-col gap-4">
                <TabPillGlide
                  variant="nav"
                  ariaLabel="Authentication mode"
                  activeId={mode}
                  onChange={handleModeChange}
                  items={[
                    { id: 'login', label: 'Log in' },
                    { id: 'register', label: 'Create account' },
                  ]}
                />
                <div>
                  <h2 className="font-display text-xl font-extrabold tracking-tight text-ink">
                    {mode === 'login' ? 'Welcome back' : 'Create your account'}
                  </h2>
                  <p className="mt-1 text-xs text-espresso">
                    {mode === 'login'
                      ? 'Log in to access your private commitments and voice history.'
                      : 'Start tracking your own promises in a private Sayso workspace.'}
                  </p>
                </div>
              </div>

              {error && (
                <div
                  role="alert"
                  className="mb-4 flex items-start gap-2.5 rounded-control border border-danger/50 bg-danger-soft px-3.5 py-2.5 text-xs font-medium text-danger"
                >
                  <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
                  <span>{error}</span>
                </div>
              )}

              <form onSubmit={handleSubmit} className="space-y-4" noValidate>
                {mode === 'register' && (
                  <div>
                    <label
                      htmlFor="auth-name"
                      className="mb-1.5 block text-xs font-bold text-ink"
                    >
                      Name
                    </label>
                    <div className="relative">
                      <User className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso/70" />
                      <input
                        id="auth-name"
                        type="text"
                        autoComplete="name"
                        className="input-field pl-10"
                        placeholder="Your name"
                        value={name}
                        onChange={(e) => setName(e.target.value)}
                        disabled={status === 'loading'}
                        required
                      />
                    </div>
                  </div>
                )}

                <div>
                  <label
                    htmlFor="auth-email"
                    className="mb-1.5 block text-xs font-bold text-ink"
                  >
                    Email
                  </label>
                  <div className="relative">
                    <Mail className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso/70" />
                    <input
                      id="auth-email"
                      type="email"
                      autoComplete="email"
                      className="input-field pl-10"
                      placeholder="you@example.com"
                      value={email}
                      onChange={(e) => setEmail(e.target.value)}
                      disabled={status === 'loading'}
                      required
                    />
                  </div>
                </div>

                <div>
                  <label
                    htmlFor="auth-password"
                    className="mb-1.5 block text-xs font-bold text-ink"
                  >
                    Password
                  </label>
                  <div className="relative">
                    <Lock className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-espresso/70" />
                    <input
                      id="auth-password"
                      type={showPassword ? 'text' : 'password'}
                      autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
                      className="input-field pl-10 pr-10"
                      placeholder={
                        mode === 'register' ? 'At least 6 characters' : 'Enter your password'
                      }
                      value={password}
                      onChange={(e) => setPassword(e.target.value)}
                      disabled={status === 'loading'}
                      required
                    />
                    <button
                      type="button"
                      onClick={() => setShowPassword((v) => !v)}
                      className="absolute right-2.5 top-1/2 flex h-7 w-7 -translate-y-1/2 items-center justify-center rounded-control text-espresso transition-colors hover:bg-warm/60 hover:text-ink"
                      aria-label={showPassword ? 'Hide password' : 'Show password'}
                    >
                      {showPassword ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </button>
                  </div>
                </div>

                <ProgressButton
                  type="submit"
                  variant="primary"
                  statusOverride={status}
                  loadingLabel={mode === 'login' ? 'Logging in...' : 'Creating account...'}
                  successLabel={mode === 'login' ? 'Welcome back' : 'Account ready'}
                  errorLabel="Try again"
                  className="mt-2 w-full"
                >
                  <span>{mode === 'login' ? 'Log in' : 'Create account'}</span>
                  <ArrowRight className="h-4 w-4" />
                </ProgressButton>
              </form>

              <div className="mt-5 border-t border-muted/60 pt-4 text-center text-xs text-espresso">
                {mode === 'login' ? (
                  <>
                    New to Sayso?{' '}
                    <button
                      type="button"
                      onClick={() => handleModeChange('register')}
                      className="font-bold text-ink underline decoration-accent decoration-2 underline-offset-4 hover:text-accent-dark"
                    >
                      Create an account
                    </button>
                  </>
                ) : (
                  <>
                    Already have an account?{' '}
                    <button
                      type="button"
                      onClick={() => handleModeChange('login')}
                      className="font-bold text-ink underline decoration-accent decoration-2 underline-offset-4 hover:text-accent-dark"
                    >
                      Log in
                    </button>
                  </>
                )}
              </div>
            </section>
          </div>
        </div>
      </main>
    </div>
  )
}
