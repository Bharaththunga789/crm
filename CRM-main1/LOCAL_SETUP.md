# CRM Communication Module - Local Setup Guide

## Overview
This is a complete CRM Communication Module with a modern React frontend and FastAPI backend. The system provides email management, candidate tracking, and AI-powered features.

## Prerequisites

### Required Software
- **Node.js 18+** (for React frontend)
- **Python 3.8+** (for FastAPI backend) 
- **PostgreSQL 12+** (for database)
- **Git** (for version control)

### Optional but Recommended
- **Python Virtual Environment** (venv or conda)
- **PostgreSQL GUI tool** (pgAdmin, DBeaver, etc.)

## Quick Start

### 1. Database Setup
```bash
# Install PostgreSQL (Ubuntu/Debian)
sudo apt update
sudo apt install postgresql postgresql-contrib

# Or on macOS with Homebrew
brew install postgresql
brew services start postgresql

# Create database and user
sudo -u postgres psql
CREATE DATABASE crm_db;
CREATE USER crm_user WITH PASSWORD 'your_password_here';
GRANT ALL PRIVILEGES ON DATABASE crm_db TO crm_user;
\q
```

### 2. Backend Setup (FastAPI)
```bash
# Navigate to project root
cd crm-communication-module

# Create and activate virtual environment
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Install Python dependencies
pip install -r requirements.txt

# Create environment file
cp .env.example .env
# Edit .env with your database credentials and API keys
```

### 3. Frontend Setup (React)
```bash
# Navigate to frontend directory
cd frontend

# Install Node.js dependencies
npm install

# Return to project root
cd ..
```

## Environment Configuration

### Backend Environment (.env file)
Create a `.env` file in the project root:

```env
# Database Configuration
DATABASE_URL=postgresql://crm_user:your_password_here@localhost:5432/crm_db

# Microsoft Graph API (Optional - for email sending)
AZURE_CLIENT_ID=your_azure_client_id
AZURE_CLIENT_SECRET=your_azure_client_secret  
AZURE_TENANT_ID=your_azure_tenant_id
AZURE_REDIRECT_URI=http://localhost:8000/auth/callback

# OpenAI API (Optional - for AI features)
OPENAI_API_KEY=your_openai_api_key

# Application Settings
SECRET_KEY=your_secret_key_here
DEBUG=True
```

### Frontend Environment
The frontend is pre-configured to work with the backend API. No additional environment setup needed.

## Running the Application

### Option 1: Run Both Services Manually

#### Terminal 1 - Backend (FastAPI)
```bash
# Activate virtual environment
source venv/bin/activate  # On Windows: venv\Scripts\activate

# Run backend server
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

#### Terminal 2 - Frontend (React)
```bash
# Navigate to frontend directory
cd frontend

# Start development server
npm run dev
```

### Option 2: Using Process Manager (Recommended)

Install PM2 for process management:
```bash
npm install -g pm2

# Start both services
pm2 start ecosystem.config.js

# View logs
pm2 logs

# Stop services
pm2 stop all
```

## Access URLs

- **Frontend (React App)**: http://localhost:5000
- **Backend (API Docs)**: http://localhost:8000/docs
- **Backend (Health Check)**: http://localhost:8000/

## Database Tables

The application automatically creates these tables on startup:
- `users` - User accounts with Azure AD integration
- `candidates` - Candidate profiles and contact information
- `messages` - Email messages and attachments
- `email_templates` - Reusable email templates  
- `system_events` - System activity logging

## Features Available

### Core Features
✅ **Candidate Management** - Add, view, and search candidates
✅ **Email Communication** - Send and receive emails with attachments
✅ **Conversation History** - Complete email timeline tracking
✅ **Real-time Updates** - Automatic dashboard and conversation refresh
✅ **Search & Filtering** - Find candidates by name, email, or unread status

### AI-Powered Features (Requires OpenAI API Key)
✅ **Conversation Summaries** - AI-generated conversation overviews
✅ **Reply Suggestions** - Smart email reply recommendations  
✅ **Sentiment Analysis** - Emotional insights from communications

### Email Integration (Requires Azure API Setup)
✅ **Microsoft Graph API** - Real-time email sending and receiving
✅ **Template System** - Reusable email templates
✅ **Attachment Support** - File attachments up to 25MB

## Production Deployment

### Backend Production Setup
```bash
# Install production server
pip install gunicorn

# Run with Gunicorn
gunicorn app.main:app --workers 4 --worker-class uvicorn.workers.UvicornWorker --bind 0.0.0.0:8000
```

### Frontend Production Build
```bash
cd frontend
npm run build

# Serve with nginx, Apache, or any static file server
# Built files will be in frontend/dist/
```

## Troubleshooting

### Common Issues

**Database Connection Failed**
- Verify PostgreSQL is running: `sudo systemctl status postgresql`
- Check DATABASE_URL in .env file
- Ensure database and user exist

**Frontend Can't Connect to Backend**  
- Verify backend is running on port 8000
- Check proxy configuration in `frontend/vite.config.ts`
- Ensure CORS is enabled in backend

**Email Sending Failed**
- Verify Azure credentials in .env file
- Check Azure AD application permissions
- Ensure redirect URI matches configuration

**AI Features Not Working**
- Verify OPENAI_API_KEY in .env file
- Check API key has sufficient credits
- Review backend logs for specific errors

### Logs Location
- **Backend logs**: Console output or configure logging
- **Frontend logs**: Browser developer console
- **Database logs**: PostgreSQL log directory

## Architecture

### Technology Stack
- **Frontend**: React 18 + TypeScript + Material-UI + Vite
- **Backend**: FastAPI + SQLAlchemy + AsyncPG + Python 3.8+
- **Database**: PostgreSQL 12+
- **External APIs**: Microsoft Graph API, OpenAI GPT

### Project Structure
```
crm-communication-module/
├── app/                    # FastAPI backend
│   ├── routers/           # API route handlers
│   ├── services/          # Business logic services  
│   ├── models/            # Database models
│   └── main.py            # Application entry point
├── frontend/              # React frontend
│   ├── src/
│   │   ├── components/    # Reusable components
│   │   ├── pages/         # Page components
│   │   ├── services/      # API service layer
│   │   └── types/         # TypeScript type definitions
│   └── package.json
├── requirements.txt       # Python dependencies
├── .env                  # Environment variables
└── LOCAL_SETUP.md        # This file
```

## Support

For issues or questions:
1. Check the troubleshooting section above
2. Review application logs for error details  
3. Ensure all prerequisites are properly installed
4. Verify environment variables are correctly configured

The system is production-ready and fully functional with all features implemented and tested.