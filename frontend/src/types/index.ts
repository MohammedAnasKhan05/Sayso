export type Priority = 'low' | 'medium' | 'high'
export type CommitmentStatus = 'pending' | 'completed' | 'cancelled'
export type IntentType =
  | 'CREATE_COMMITMENT'
  | 'LIST_COMMITMENTS'
  | 'UPDATE_COMMITMENT'
  | 'COMPLETE_COMMITMENT'
  | 'DELETE_COMMITMENT'
  | 'GENERAL_CONVERSATION'

export type NavSection =
  | 'overview'
  | 'voice'
  | 'commitments'
  | 'completed'
  | 'history'
  | 'settings'

export const SUPPORTED_SPEAKERS = [
  'Vivian',
  'Serena',
  'Uncle_Fu',
  'Dylan',
  'Eric',
  'Ryan',
  'Aiden',
  'Ono_Anna',
  'Sohee',
] as const

export type SpeakerName = (typeof SUPPORTED_SPEAKERS)[number]

export interface AppSettings {
  autoPlayVoice: boolean
  confirmBeforeDelete: boolean
  compactCards: boolean
  reduceMotion: boolean
  speaker: SpeakerName
}

export interface Commitment {
  id: number
  title: string
  description: string
  deadline: string | null
  priority: Priority
  status: CommitmentStatus
  created_at: string
  updated_at: string
}

export interface CommitmentUpdatePayload {
  title?: string
  description?: string
  deadline?: string | null
  priority?: Priority
  status?: CommitmentStatus
}

export interface ConversationRecord {
  id: number
  user_message: string
  assistant_message: string
  intent: IntentType | string
  created_at: string
}

export interface ExtractedCommitmentFields {
  title?: string | null
  description?: string | null
  deadline?: string | null
  priority?: Priority | null
  status?: CommitmentStatus | null
}

export interface PendingAction {
  action_type:
    | 'CREATE_COMMITMENT'
    | 'UPDATE_COMMITMENT'
    | 'DELETE_COMMITMENT'
    | 'COMPLETE_COMMITMENT'
  target_commitment_id?: number | null
  commitment?: ExtractedCommitmentFields | null
  presented_for_confirmation: boolean
}

export interface ConversationResponse {
  intent: IntentType
  response_text: string
  needs_clarification: boolean
  requires_confirmation: boolean
  pending_action: PendingAction | null
  action_executed: boolean
  action_type: string | null
  commitment: Commitment | null
  commitments: Commitment[] | null
  error: string | null
  conversation_id: number | null
}

export interface TranscriptionSegment {
  start: number
  end: number
  text: string
}

export interface TranscriptionResponse {
  text: string
  language: string | null
  language_probability: number | null
  duration: number | null
  segments: TranscriptionSegment[]
}

export interface UserProfile {
  id: number
  name: string
  email: string
  created_at: string
}

export interface AuthResponse {
  access_token: string
  token_type: string
  user: UserProfile
}
