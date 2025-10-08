import axios from 'axios'
import type { DashboardResponse, ConversationResponse, EmailTemplate, AIAnalysis } from '../types'

const API_BASE_URL = '/api'

const api = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

export const apiService = {
  // Dashboard & Candidates
  async getDashboard(): Promise<DashboardResponse> {
    const response = await api.get('/email/dashboard')
    return response.data
  },

  // Conversations
  async getConversation(candidateId: number): Promise<ConversationResponse> {
    const response = await api.get(`/email/conversation/${candidateId}`)
    return response.data
  },

  async markConversationRead(candidateId: number): Promise<void> {
    await api.post(`/email/conversation/${candidateId}/mark-read`)
  },

  // Email Templates
  async getTemplates(): Promise<EmailTemplate[]> {
    const response = await api.get('/email/templates')
    return response.data
  },

  async createTemplate(template: Omit<EmailTemplate, 'id' | 'created_at'>): Promise<EmailTemplate> {
    const response = await api.post('/email/templates', template)
    return response.data
  },

  async updateTemplate(id: number, template: Partial<EmailTemplate>): Promise<EmailTemplate> {
    const response = await api.put(`/email/templates/${id}`, template)
    return response.data
  },

  async deleteTemplate(id: number): Promise<void> {
    await api.delete(`/email/templates/${id}`)
  },

  // Email Sending
  async sendEmail(data: {
    recipient: string
    subject: string
    body: string
    attachments?: File[]
  }): Promise<any> {
    if (data.attachments && data.attachments.length > 0) {
      const formData = new FormData()
      formData.append('recipient', data.recipient)
      formData.append('subject', data.subject)
      formData.append('body', data.body)

      data.attachments.forEach((file) => {
        formData.append('attachments', file)
      })

      const response = await api.post('/email/send', formData, {
        headers: { 'Content-Type': 'multipart/form-data' },
      })
      return response.data
    } else {
      const response = await api.post('/email/send', {
        recipient: data.recipient,
        subject: data.subject,
        body: data.body,
      })
      return response.data
    }
  },

  async sendFromTemplate(candidateId: number, templateId: number): Promise<any> {
    const response = await api.post(`/email/send-from-template`, {
      candidate_id: candidateId,
      template_id: templateId
    })
    return response.data
  },

  // AI Features
  async getAISummary(candidateId: number): Promise<AIAnalysis> {
    const response = await api.get(`/email/ai/summarize/${candidateId}`)
    return response.data
  },

  async getAISuggestedReply(candidateId: number): Promise<AIAnalysis> {
    const response = await api.get(`/email/ai/suggest-reply/${candidateId}`)
    return response.data
  },

  async getAIAnalysis(candidateId: number): Promise<AIAnalysis> {
    const response = await api.get(`/email/ai/analyze/${candidateId}`)
    return response.data
  },

  // Health Check
  async healthCheck(): Promise<any> {
    const response = await api.get('/email/health')
    return response.data
  }
}

export default api