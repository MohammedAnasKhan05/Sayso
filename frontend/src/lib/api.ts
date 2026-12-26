import type {
  AuthResponse,
  Commitment,
  CommitmentUpdatePayload,
  ConversationRecord,
  ConversationResponse,
  SpeakerName,
  TranscriptionResponse,
  UserProfile,
} from '../types'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')
const AUTH_TOKEN_KEY = 'sayso-auth-token'

let unauthorizedHandler: (() => void) | null = null

export function setOnUnauthorized(handler: (() => void) | null): void {
  unauthorizedHandler = handler
}

export function getAuthToken(): string | null {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY)
  } catch {
    return null
  }
}

export function setAuthToken(token: string): void {
  try {
    localStorage.setItem(AUTH_TOKEN_KEY, token)
  } catch {
    // Ignore storage quota errors
  }
}

export function clearAuthToken(): void {
  try {
    localStorage.removeItem(AUTH_TOKEN_KEY)
  } catch {
    // Ignore storage errors
  }
}

function buildAuthHeaders(extra?: HeadersInit): Headers {
  const headers = new Headers(extra)
  const token = getAuthToken()
  if (token) {
    headers.set('Authorization', `Bearer ${token}`)
  }
  return headers
}

async function extractErrorMessage(res: Response): Promise<string> {
  try {
    const data = await res.json()
    if (typeof data?.detail === 'string') return data.detail
    if (typeof data?.error === 'string') return data.error
    return JSON.stringify(data)
  } catch {
    const text = await res.text().catch(() => '')
    return text || `Request failed with status ${res.status}`
  }
}

async function requestJson<T>(path: string, init?: RequestInit): Promise<T> {
  const headers = buildAuthHeaders(init?.headers)
  if (!(init?.body instanceof FormData) && !headers.has('Content-Type')) {
    headers.set('Content-Type', 'application/json')
  }
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  })
  if (
    res.status === 401 &&
    !path.startsWith('/api/auth/login') &&
    !path.startsWith('/api/auth/register')
  ) {
    unauthorizedHandler?.()
  }
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res))
  }
  return res.json() as Promise<T>
}

export const api = {
  register: (name: string, email: string, password: string) =>
    requestJson<AuthResponse>('/api/auth/register', {
      method: 'POST',
      body: JSON.stringify({ name, email, password }),
    }),

  login: (email: string, password: string) =>
    requestJson<AuthResponse>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ email, password }),
    }),

  getMe: () => requestJson<UserProfile>('/api/auth/me'),

  getCommitments: (params?: { status?: string; priority?: string; search?: string }) => {
    const qs = new URLSearchParams()
    if (params?.status && params.status !== 'all') qs.set('status', params.status)
    if (params?.priority && params.priority !== 'all') qs.set('priority', params.priority)
    if (params?.search?.trim()) qs.set('search', params.search.trim())
    const suffix = qs.toString() ? `?${qs.toString()}` : ''
    return requestJson<Commitment[]>(`/api/commitments${suffix}`)
  },

  getCommitment: (id: number) => requestJson<Commitment>(`/api/commitments/${id}`),

  updateCommitment: (id: number, payload: CommitmentUpdatePayload) =>
    requestJson<Commitment>(`/api/commitments/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  completeCommitment: (id: number) =>
    requestJson<Commitment>(`/api/commitments/${id}/complete`, {
      method: 'POST',
    }),

  deleteCommitment: (id: number) =>
    requestJson<{ deleted: boolean; id: number; title: string }>(`/api/commitments/${id}`, {
      method: 'DELETE',
    }),

  getConversations: (limit = 100) =>
    requestJson<ConversationRecord[]>(`/api/conversations?limit=${limit}`),

  sendConversation: (message: string, sessionId = 'default') =>
    requestJson<ConversationResponse>('/api/conversation', {
      method: 'POST',
      body: JSON.stringify({ message, session_id: sessionId }),
    }),

  transcribeAudio: async (audioBlob: Blob, filename = 'recording.webm'): Promise<TranscriptionResponse> => {
    const form = new FormData()
    form.append('file', audioBlob, filename)
    return requestJson<TranscriptionResponse>('/api/voice/transcribe', {
      method: 'POST',
      body: form,
    })
  },

  speakText: async (text: string, speaker: SpeakerName = 'Ryan'): Promise<Blob> => {
    const headers = buildAuthHeaders({ 'Content-Type': 'application/json' })
    const res = await fetch(`${BASE_URL}/api/voice/speak`, {
      method: 'POST',
      headers,
      body: JSON.stringify({ text, speaker }),
    })
    if (res.status === 401) {
      unauthorizedHandler?.()
    }
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res))
    }
    return res.blob()
  },
}
