export interface Candidate {
  candidate_id: number
  name: string
  email: string
  unread_count: number
  last_message_preview?: string
  last_activity_at?: string
}

export interface DashboardResponse {
  items: Candidate[]
}

export interface Message {
  id: number
  direction: 'inbound' | 'outbound'
  sender: string
  receiver: string
  subject: string
  body: string
  created_at: string
  attachments: any[]
}

export interface ConversationResponse {
  candidate_id: number
  candidate_email?: string
  candidate_name?: string
  messages: Message[]
}

export interface EmailTemplate {
  id: number
  name: string
  subject: string
  body: string
  created_at: string
}

export interface AIAnalysis {
  success: boolean
  candidate_id: number
  summary?: string
  suggested_reply?: string | { text?: string } | Array<string | { text?: string }>
  sentiment_analysis?: {
    sentiment: string
    emotions: string[]
    insights: string
  }
}