import React, { useEffect, useState } from 'react'
import {
  Box,
  Card,
  CardContent,
  Typography,
  Grid,
  Avatar,
  Chip,
  Button,
  CircularProgress,
  Alert,
  TextField,
  FormControlLabel,
  Switch,
  InputAdornment,
} from '@mui/material'
import {
  Person as PersonIcon,
  Email as EmailIcon,
  Schedule as ScheduleIcon,
  Search as SearchIcon,
} from '@mui/icons-material'
import { useNavigate } from 'react-router-dom'
import { apiService } from '../services/api'
import type { Candidate } from '../types'
import { formatDistanceToNow } from 'date-fns'

const Dashboard: React.FC = () => {
  const [candidates, setCandidates] = useState<Candidate[]>([])
  const [filteredCandidates, setFilteredCandidates] = useState<Candidate[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState('')
  const [filterUnread, setFilterUnread] = useState(false)
  const [isSyncing, setIsSyncing] = useState(false)
  const navigate = useNavigate()

  useEffect(() => {
    loadDashboard()
    // Set up polling for real-time updates
    const interval = setInterval(loadDashboard, 30000) // Refresh every 30 seconds
    return () => clearInterval(interval)
  }, [])

  // Filter candidates when search query or unread filter changes
  useEffect(() => {
    let filtered = candidates

    // Apply search filter
    if (searchQuery.trim()) {
      filtered = filtered.filter(candidate =>
        candidate.name.toLowerCase().includes(searchQuery.toLowerCase()) ||
        candidate.email.toLowerCase().includes(searchQuery.toLowerCase())
      )
    }

    // Apply unread filter
    if (filterUnread) {
      filtered = filtered.filter(candidate => candidate.unread_count > 0)
    }

    setFilteredCandidates(filtered)
  }, [candidates, searchQuery, filterUnread])

  const loadDashboard = async () => {
    setIsSyncing(true)
    try {
      setLoading(true)
      const data = await apiService.getDashboard()
      setCandidates(data.items)
      setFilteredCandidates(data.items)
      setError(null)
    } catch (err) {
      setError('Failed to load dashboard data')
      console.error('Dashboard error:', err)
    } finally {
      setLoading(false)
      setIsSyncing(false)
    }
  }

  // ...existing code...

  const handleCandidateClick = (candidateId: number) => {
    const candidate = filteredCandidates.find(c => c.candidate_id === candidateId)
    navigate(`/candidate/${candidateId}`, {
      state: {
        candidateEmail: candidate?.email,
        candidateName: candidate?.name
      }
    })
  }


  const formatLastActivity = (lastActivity?: string) => {
    if (!lastActivity) return 'No activity'
    try {
      return formatDistanceToNow(new Date(lastActivity), { addSuffix: true })
    } catch {
      return 'Recently'
    }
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
      <Alert severity="error" action={
        <Button color="inherit" size="small" onClick={loadDashboard}>
          Retry
        </Button>
      }>
        {error}
      </Alert>
    )
  }

  return (
    <Box>
      <Box display="flex" justifyContent="space-between" alignItems="center" mb={3}>
        <Typography variant="h4">
          Candidate Dashboard
        </Typography>
        <Box display="flex" gap={2} alignItems="center">
          <TextField
            size="small"
            placeholder="Search by name or email..."
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            sx={{ minWidth: 250 }}
            InputProps={{
              startAdornment: (
                <InputAdornment position="start">
                  <SearchIcon />
                </InputAdornment>
              ),
            }}
          />
          <FormControlLabel
            control={
              <Switch
                checked={filterUnread}
                onChange={(e) => setFilterUnread(e.target.checked)}
                color="primary"
              />
            }
            label="Unread only"
          />
          <Button
            variant="outlined"
            onClick={loadDashboard}
            disabled={isSyncing}
          >
            Refresh
          </Button>
        </Box>
      </Box>

      <Grid container spacing={3}>
        {filteredCandidates.map((candidate) => (
          <Grid item xs={12} md={6} lg={4} key={candidate.candidate_id}>
            <Card
              sx={{
                cursor: 'pointer',
                '&:hover': { elevation: 4, transform: 'translateY(-2px)' },
                transition: 'all 0.2s ease-in-out'
              }}
              onClick={() => handleCandidateClick(candidate.candidate_id)}
            >
              <CardContent>
                <Box display="flex" alignItems="center" mb={2}>
                  <Avatar sx={{ mr: 2, bgcolor: 'primary.main' }}>
                    <PersonIcon />
                  </Avatar>
                  <Box flexGrow={1}>
                    <Typography variant="h6" component="div">
                      {candidate.name}
                    </Typography>
                    <Typography variant="body2" color="text.secondary">
                      {candidate.email}
                    </Typography>
                  </Box>
                  {candidate.unread_count > 0 && (
                    <Chip
                      label={candidate.unread_count}
                      color="primary"
                      size="small"
                    />
                  )}
                </Box>

                {candidate.last_message_preview && (
                  <Box mb={1}>
                    <Typography variant="body2" color="text.secondary" noWrap>
                      <EmailIcon sx={{ fontSize: 16, mr: 1, verticalAlign: 'middle' }} />
                      {candidate.last_message_preview}
                    </Typography>
                  </Box>
                )}

                <Box display="flex" alignItems="center" justifyContent="space-between">
                  <Typography variant="caption" color="text.secondary">
                    <ScheduleIcon sx={{ fontSize: 14, mr: 0.5, verticalAlign: 'middle' }} />
                    {formatLastActivity(candidate.last_activity_at)}
                  </Typography>

                  <Button
                    size="small"
                    variant="outlined"
                    onClick={(e) => {
                      e.stopPropagation()
                      handleCandidateClick(candidate.candidate_id)
                    }}
                  >
                    View Messages
                  </Button>
                </Box>
              </CardContent>
            </Card>
          </Grid>
        ))}
      </Grid>

      {filteredCandidates.length === 0 && candidates.length > 0 && (
        <Box textAlign="center" py={4}>
          <Typography variant="h6" color="text.secondary">
            No candidates match your search criteria
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Try adjusting your search or filters
          </Typography>
        </Box>
      )}

      {candidates.length === 0 && !loading && (
        <Box textAlign="center" py={4}>
          <Typography variant="h6" color="text.secondary">
            No candidates found
          </Typography>
          <Typography variant="body2" color="text.secondary">
            Candidates will appear here when they start communicating
          </Typography>
        </Box>
      )}
    </Box>
  )
}

export default Dashboard