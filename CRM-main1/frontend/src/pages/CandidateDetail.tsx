import Linkify from 'react-linkify';
import React, { useEffect, useState } from 'react'
import { useParams, useNavigate, useLocation } from 'react-router-dom'
import {
  Box,
  Typography,
  Card,
  CardContent,
  Button,
  CircularProgress,
  Alert,
  Chip,
  TextField,
  Dialog,
  DialogTitle,
  DialogContent,
  DialogActions,
  Avatar,
  Paper,
} from '@mui/material'
import {
  ArrowBack as ArrowBackIcon,
  Send as SendIcon,
  Psychology as PsychologyIcon,
  AutoAwesome as AutoAwesomeIcon,
  Email as EmailIcon,
  
} from '@mui/icons-material'
import { apiService } from '../services/api'
import type { ConversationResponse, Message } from '../types'

import { format } from 'date-fns'


type AttachmentFile = {
  uid: string
  name: string
  file: File
}



const CandidateDetail: React.FC = () => {
  const { id } = useParams<{ id: string }>()
  const navigate = useNavigate()
  const location = useLocation()
  const candidateId = parseInt(id || '0')

  // Get candidate info from navigation state
  const candidateEmail = location.state?.candidateEmail
  const candidateName = location.state?.candidateName

  const [conversation, setConversation] = useState<ConversationResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showCompose, setShowCompose] = useState(false)
  const [emailForm, setEmailForm] = useState({ subject: '', body: '' })
  const [aiSummary, setAiSummary] = useState<string | null>(null)
  const [, setAiSuggestedReply] = useState<string | null>(null)
  const [loadingAI, setLoadingAI] = useState(false)
  const [attachments, setAttachments] = useState<AttachmentFile[]>([]); // New state for attachments

  useEffect(() => {
    if (candidateId) {
      loadConversation()
      // Set up polling for real-time conversation updates
      // const interval = setInterval(loadConversation, 15000) // Refresh every 15 seconds
      // return () => clearInterval(interval)
    }
  }, [candidateId])

  const loadConversation = async () => {
    try {
      setLoading(true)
      const data = await apiService.getConversation(candidateId)
      setConversation(data)
      setError(null)
      // Mark conversation as read
      await apiService.markConversationRead(candidateId)
    } catch (err) {
      setError('Failed to load conversation')
      console.error('Conversation error:', err)
    } finally {
      setLoading(false)
    }
  }

  const handleSendEmail = async () => {
    if (!emailForm.subject || !emailForm.body) return

    try {
      // Use candidate email from navigation state as primary source
      let recipientEmail = candidateEmail

      // Fallback to inbound messages if navigation state is missing
      if (!recipientEmail && conversation) {
        const inboundMessage = conversation.messages.find(msg => msg.direction === 'inbound')
        recipientEmail = inboundMessage?.sender
      }

      if (!recipientEmail) {
        alert('Cannot determine recipient email address. Please try navigating back to dashboard and selecting the candidate again.')
        return
      }

      console.log('Sending email to:', recipientEmail) //edited
      console.log('candidateId:', candidateId) //edited

      const response = await apiService.sendEmail({ //edited
        recipient: recipientEmail,
        subject: emailForm.subject,
        body: emailForm.body,
        attachments: attachments.map((att) => att.file), // Send only the File objects
      })

      console.log('Send email response:', response) //edited

      setShowCompose(false)
      setEmailForm({ subject: '', body: '' })
      setAttachments([]);
      // Reload conversation to show new message
      await new Promise(resolve => setTimeout(resolve, 2000)); // Wait for 2 seconds to allow backend processing
      await loadConversation()
    } catch (err) {
      console.error('Send email error:', err)
      alert('Failed to send email')
    }
  }

  const getAISummary = async () => {
    try {
      setLoadingAI(true)
      const result = await apiService.getAISummary(candidateId)
      if (result.success) {
        setAiSummary(result.summary || 'No summary available')
      } else {
        alert('Failed to generate AI summary')
      }
    } catch (err) {
      console.error('AI Summary error:', err)
      alert('Failed to generate AI summary')
    } finally {
      setLoadingAI(false)
    }
  }

  const getAISuggestedReply = async () => {
    try {
      setLoadingAI(true)
      const result = await apiService.getAISuggestedReply(candidateId)

      if (result.success) {
        let replySubject = '';
        let replyBody = '';

        const extractReply = (obj: any) => {
          if (obj && typeof obj === 'object') {
            if ('subject' in obj || 'body' in obj) {
              return {
                subject: obj.subject || '',
                body: obj.body || '',
              };
            } else if ('text' in obj) {
              return {
                subject: '',
                body: obj.text || '',
              };
            }
          }
          return {
            subject: '',
            body: String(obj),
          };
        };

        if (Array.isArray(result.suggested_reply)) {
          const first = result.suggested_reply[0];
          const reply = extractReply(first);
          replySubject = reply.subject;
          replyBody = reply.body;
        } else if (typeof result.suggested_reply === 'object' && result.suggested_reply !== null) {
          const reply = extractReply(result.suggested_reply);
          replySubject = reply.subject;
          replyBody = reply.body;
        } else {
          replyBody = String(result.suggested_reply);
        }

        setAiSuggestedReply(replyBody);
        setEmailForm({ subject: replySubject, body: replyBody });
        setShowCompose(true);
      } else {
        alert('Failed to generate AI reply suggestion')
      }
    } catch (err) {
      console.error('AI Suggested Reply error:', err)
      alert('Failed to generate AI reply suggestion')
    } finally {
      setLoadingAI(false)
    }
  }


  const formatMessageTime = (timestamp: string) => {
    try {
      return format(new Date(timestamp), 'PPp')
    } catch {
      return timestamp
    }
  }

  const getMessageColor = (direction: string) => {
    return direction === 'outbound' ? 'primary.light' : 'grey.100'
  }

  if (loading) {
    return (
      <Box display="flex" justifyContent="center" alignItems="center" minHeight="200px">
        <CircularProgress />
      </Box>
    )
  }

  if (error) {
    return (
      <Alert severity="error">
        {error}
        <Button onClick={() => navigate('/')} sx={{ ml: 2 }}>
          Back to Dashboard
        </Button>
      </Alert>
    )
  }

  if (!conversation) {
    return (
      <Alert severity="warning">
        No conversation found
        <Button onClick={() => navigate('/')} sx={{ ml: 2 }}>
          Back to Dashboard
        </Button>
      </Alert>
    )
  }

  // Add memo for optimized re-renders
  const MessageItem = React.memo(({ message }: { message: Message }) => {
    return (
      <Paper
        key={message.id}
        sx={{
          p: 2,
          mb: 2,
          bgcolor: getMessageColor(message.direction),
          marginLeft: message.direction === 'outbound' ? 4 : 0,
          marginRight: message.direction === 'inbound' ? 4 : 0,
        }}
      >
        <Box display="flex" alignItems="center" mb={1}>
          <Avatar sx={{ width: 32, height: 32, mr: 1 }}>
            <EmailIcon />
          </Avatar>
          <Box flexGrow={1}>
            <Typography variant="subtitle2">
              {message.direction === 'outbound' ? 'You' : message.sender}
            </Typography>
            <Typography variant="caption" color="text.secondary">
              {formatMessageTime(message.created_at)}
            </Typography>
          </Box>
          <Chip
            label={message.direction}
            size="small"
            color={message.direction === 'outbound' ? 'primary' : 'default'}
          />
        </Box>
        <Typography variant="h6" gutterBottom>
          {message.subject}
        </Typography>
        <Typography variant="body1" sx={{ whiteSpace: 'pre-wrap' }}>
          <Linkify componentDecorator={(decoratedHref, decoratedText, key) => (
            <a href={decoratedHref} target="_blank" rel="noopener noreferrer" key={key} style={{ color: '#1565c0', textDecoration: 'underline' }}>
              {decoratedText}
            </a>
          )}>
            {message.body}
          </Linkify>
        </Typography>
        {message.attachments && message.attachments.length > 0 && (
          <Typography variant="caption" color="text.secondary" sx={{ mt: 1, display: 'block' }}>
            📎 {message.attachments.length} attachment(s)
          </Typography>
        )}
      </Paper>
    )
  });

  return (
    <Box>
      <Box display="flex" alignItems="center" mb={3}>
        <Button
          startIcon={<ArrowBackIcon />}
          onClick={() => navigate('/')}
          sx={{ mr: 2 }}
        >
          Back
        </Button>
        <Typography variant="h4" flexGrow={1}>
          Conversation with {candidateName || candidateEmail || 'Candidate'}
        </Typography>
        <Button
          variant="outlined"
          startIcon={<PsychologyIcon />}
          onClick={getAISummary}
          disabled={loadingAI}
          sx={{ mr: 1 }}
        >
          AI Summary
        </Button>
        <Button
          variant="outlined"
          startIcon={<AutoAwesomeIcon />}
          onClick={getAISuggestedReply}
          disabled={loadingAI}
          sx={{ mr: 1 }}
        >
          AI Reply
        </Button>
        <Button
          variant="contained"
          startIcon={<SendIcon />}
          onClick={() => setShowCompose(true)}
        >
          Compose
        </Button>
        <Button
          variant="outlined"
          sx={{ ml: 1 }}
          onClick={loadConversation}
        >
          Refresh
        </Button>
      </Box>

      {aiSummary && (
        <Card sx={{ mb: 3, bgcolor: 'info.light', color: 'info.contrastText' }}>
          <CardContent>
            <Typography variant="h6" gutterBottom>
              <PsychologyIcon sx={{ mr: 1, verticalAlign: 'middle' }} />
              AI Conversation Summary
            </Typography>
            <Typography variant="body1">{aiSummary}</Typography>
          </CardContent>
        </Card>
      )}

      <Box sx={{ maxHeight: '70vh', overflowY: 'auto' }}>
        {conversation.messages.map((message: Message) => (
          <MessageItem key={message.id} message={message} />
        ))}
      </Box>

      {/* Compose Email Dialog */}
      <Dialog open={showCompose} onClose={() => setShowCompose(false)} maxWidth="md" fullWidth>
        <DialogTitle>Compose Email to {candidateName || candidateEmail || 'Candidate'}</DialogTitle>
        <DialogContent>
          <TextField
            fullWidth
            label="Subject"
            value={emailForm.subject}
            onChange={(e) => setEmailForm(prev => ({ ...prev, subject: e.target.value }))}
            margin="normal"
          />
          <TextField
            fullWidth
            multiline
            rows={8}
            label="Message"
            value={emailForm.body}
            onChange={(e) => setEmailForm(prev => ({ ...prev, body: e.target.value }))}
            margin="normal"
          />
          
<input
  id="file-upload"  // ✅ Add this
  type="file"
  multiple
  hidden
  onChange={(e) => {
    if (e.target.files) {
      const files = Array.from(e.target.files).map((file, idx) => ({
        uid: String(Date.now() + idx),
        name: file.name,
        file,
      }));
      setAttachments((prev) => [...prev, ...files]);
    }
  }}
/>

<label htmlFor="file-upload">
  <Button variant="outlined" component="span" sx={{ mt: 2 }}>
    Attach
  </Button>
</label>

{/* Show selected files */}
{attachments.length > 0 && (
  <div style={{ marginTop: "10px" }}>
    <strong>Attached Files:</strong>
    <ul>
      {attachments.map((file, idx) => (
        <li key={idx}>
          {file.name}
          <Button 
            size="small" 
            onClick={() => setAttachments(prev => prev.filter((_, i) => i !== idx))}
          >
            Remove
          </Button>
        </li>
      ))}
    </ul>
  </div>
)}


    </DialogContent>
        <DialogActions>
          <Button onClick={() => setShowCompose(false)}>Cancel</Button>
          <Button
            onClick={handleSendEmail}
            variant="contained"
            disabled={!emailForm.subject || !emailForm.body}
          >
            Send Email
          </Button>
        </DialogActions>
      </Dialog>
    </Box>
  )
}

export default CandidateDetail


