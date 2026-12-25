import type {
  Commitment,
  CommitmentUpdatePayload,
  ConversationRecord,
  ConversationResponse,
  SpeakerName,
  TranscriptionResponse,
} from '../types'

const BASE_URL = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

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
  const res = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers: {
      ...(init?.body instanceof FormData ? {} : { 'Content-Type': 'application/json' }),
      ...init?.headers,
    },
  })
  if (!res.ok) {
    throw new Error(await extractErrorMessage(res))
  }
  return res.json() as Promise<T>
}

export const api = {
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
    const res = await fetch(`${BASE_URL}/api/voice/speak`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ text, speaker }),
    })
    if (!res.ok) {
      throw new Error(await extractErrorMessage(res))
    }
    return res.blob()
  },
}
