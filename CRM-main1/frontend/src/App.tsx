import { BrowserRouter as Router, Routes, Route } from 'react-router-dom'
import { Box } from '@mui/material'
import Layout from './components/Layout'
import Dashboard from './pages/Dashboard'
import CandidateDetail from './pages/CandidateDetail'
import Templates from './pages/Templates'

function App() {
  return (
    <Router>
      <Box sx={{ display: 'flex' }}>
        <Layout>
          <Routes>
            <Route path="/" element={<Dashboard />} />
            <Route path="/candidate/:id" element={<CandidateDetail />} />
            <Route path="/templates" element={<Templates />} />
          </Routes>
        </Layout>
      </Box>
    </Router>
  )
}

export default App