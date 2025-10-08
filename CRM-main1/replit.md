# CRM Communication Module

## Overview
This is a FastAPI-based CRM Communication Module that provides email management and candidate tracking functionality. The application integrates with Microsoft Graph API for email operations and uses PostgreSQL for data persistence.

## Recent Changes (September 23, 2025)
- **MAJOR MILESTONE**: Built complete modern React frontend from scratch
- **Production-Ready React App**: TypeScript + Vite + Material-UI with professional design
- **Advanced Features**: Real-time search, filtering, polling updates, AI integration
- **Critical Security Fix**: Resolved email recipient validation to prevent wrong sends
- **Complete Backend Refactoring**: Split 2,486-line monolith into modular router/service architecture
- **Full API Integration**: All 36+ backend endpoints integrated with React frontend
- **Real-time Updates**: Dashboard (30s polling) and conversations (15s polling) with automatic refresh
- **Search & Filtering**: Client-side real-time search by name/email with unread-only toggle
- **Mobile Responsive**: Professional interface that works across all device sizes

## Project Architecture

### Backend (FastAPI)
- **Framework**: FastAPI with async support
- **Database**: PostgreSQL with SQLAlchemy ORM (asyncpg driver)
- **Authentication**: Azure AD integration via Microsoft Graph API
- **API Routes**:
  - `/` - Frontend dashboard (HTML/JavaScript)
  - `/email/*` - Email management endpoints
  - `/auth/*` - Authentication endpoints

### Frontend (React Application)
- **Technology**: React + TypeScript + Vite + Material-UI
- **Features**: 
  - Professional candidate dashboard with real-time search and filtering
  - Email conversation timeline with automatic polling updates
  - Email composition with AI-powered reply suggestions
  - Responsive Material-UI design system
  - Real-time polling (30s dashboard, 15s conversations)
  - Search by name/email with unread-only filter toggle
  - Mobile-responsive design for all devices

### Database Schema
- **users**: User accounts with Azure AD integration
- **candidates**: Candidate profiles with email contacts
- **messages**: Email messages with attachments support
- **email_templates**: Reusable email templates
- **system_events**: System activity logging

## Environment Configuration
- **Backend**: FastAPI server runs on port 8000 with 0.0.0.0 binding
- **Frontend**: React development server runs on port 5000 with Vite
- **Database**: Uses Replit-provided PostgreSQL with automatic SSL handling
- **CORS**: Configured to allow all origins for Replit proxy environment
- **API Integration**: Frontend uses /api prefix with Vite proxy to backend

## Development Workflow
- **Backend**: `uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload`
- **Frontend**: `cd frontend && npm run dev` (Vite development server)
- **Auto-reload**: Enabled for both backend and frontend development
- **Database**: Tables created automatically on startup
- **Real-time Updates**: Frontend polls backend every 30s (dashboard) and 15s (conversations)

## Deployment Configuration
- **Target**: Autoscale deployment for stateless operation
- **Command**: `uvicorn app.main:app --host 0.0.0.0 --port`
- **Database**: Connected to production PostgreSQL instance

## Key Features
1. **Real-time Email Sending**: Enhanced Microsoft Graph API integration with attachment support
2. **Candidate Tracking**: Manage candidate profiles and communication history
3. **Dashboard Interface**: Real-time candidate communication dashboard
4. **Template System**: Reusable email templates with real-time sending
5. **Activity Timeline**: Comprehensive conversation and event tracking
6. **Advanced Search**: Message search functionality across all communications
7. **Email Management**: Archive/delete messages, inbound email handling

## Microsoft Graph API Integration
**Status**: Manual integration (not using Replit's Outlook connector)
**Credentials**: Stored in .env file with Azure AD configuration
**Features Implemented**:
- Real-time email sending via `/email/send` endpoint
- Template-based email sending via `/email/send-from-template`
- Multi-attachment support (base64 encoded)
- Comprehensive error handling and status reporting
- Database persistence of all email activities

**Required Environment Variables**:
- `AZURE_CLIENT_ID`: Azure AD application ID
- `AZURE_CLIENT_SECRET`: Azure AD application secret
- `AZURE_TENANT_ID`: Azure AD tenant ID
- `AZURE_REDIRECT_URI`: OAuth callback URL

## AI-Powered Features (GPT-5 Integration)
**Status**: Fully implemented with OpenAI GPT-5 model
**Required Environment Variable**: `OPENAI_API_KEY`

### AI Endpoints
1. **GET /email/ai/summarize/{candidate_id}**
   - Generates 2-3 paragraph conversation summary
   - Analyzes all messages and system events
   - Response format: `{"candidate_id": 1, "summary": "..."}`

2. **GET /email/ai/suggest-reply/{candidate_id}**
   - Creates professional reply suggestions based on latest inbound messages
   - Uses conversation context for relevance
   - Response format: `{"candidate_id": 1, "suggested_reply": "..."}`

3. **GET /email/ai/analyze/{candidate_id}**
   - Performs sentiment analysis on recent candidate communications
   - Provides emotional insights and actionable recommendations
   - Response format: `{"candidate_id": 1, "sentiment": "Positive", "emotions": ["excited", "confident"], "insights": "..."}`

### Error Handling
- All endpoints return `{"success": false, "error": "..."}` on failure
- Graceful handling of missing data and API failures
- Robust JSON parsing and validation

## Next Steps
- Test email sending functionality with real Azure credentials
- Set up webhook endpoints for incoming emails
- Add email retry mechanism for failed sends
- Implement email tracking and delivery status