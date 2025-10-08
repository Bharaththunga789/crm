import asyncio
import logging
from fastapi import FastAPI
from .routers import (
    auth,
    email_sending,
    conversations,
    templates,
    dashboard,
    inbox,
    ai_features,
    upload,  # dd
    scheduling
)
from .database import engine, Base
from .services.background_sync import background_sync_loop
from .services.scheduled_email_service import start_scheduler, scheduler
from dotenv import load_dotenv

load_dotenv()
# Import all models to ensure they are registered with Base
from .models import candidate, user, message, template, system_event, attachment

app = FastAPI(title="CRM Communication Module API")

# Configure CORS and allow all hosts for Replit environment
from fastapi.middleware.cors import CORSMiddleware

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Global variable to track background task
background_task = None

# Create database tables on startup
@app.on_event("startup")
async def startup_event():
    # Create database tables
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    # Start background inbox sync
    global background_task
    background_task = asyncio.create_task(background_sync_loop())
    logging.info("✅ Started background inbox synchronization")
    
    # Start scheduled email service
    start_scheduler()
    logging.info("✅ Scheduled email service started")

@app.on_event("shutdown")
async def shutdown_event():
    # Cancel background task on shutdown
    global background_task
    if background_task:
        background_task.cancel()
        try:
            await background_task
        except asyncio.CancelledError:
            pass
    logging.info("🛑 Stopped background inbox synchronization")
    
    # Stop scheduler
    scheduler.shutdown()
    logging.info("🛑 Scheduled email service stopped")

# Include API routers - split into focused modules
app.include_router(email_sending.router, prefix="/email", tags=["email-sending"])
app.include_router(conversations.router, prefix="/email", tags=["conversations"])
app.include_router(templates.router, prefix="/email", tags=["templates"])
app.include_router(dashboard.router, prefix="/email", tags=["dashboard"])
app.include_router(inbox.router, prefix="/email", tags=["inbox"])
app.include_router(ai_features.router, prefix="/email", tags=["ai-features"])
app.include_router(scheduling.router, prefix="/email", tags=["scheduling"])
app.include_router(auth.router, prefix="/auth", tags=["auth"])
app.include_router(upload.router)  # dd

@app.get("/")
async def root():
    return {
        "message": "CRM Communication Module API",
        "version": "1.0.0",
        "status": "running"
    }
