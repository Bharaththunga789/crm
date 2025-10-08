"""
Conversations Router - Endpoints for conversation and message management
"""
from fastapi import APIRouter, Depends, Query, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional, List
from datetime import datetime


from ..database import get_db
from ..services.conversation_service import ConversationService
from ..schemas.email_schema import (
    ConversationResponse,
    ConversationTimelineResponse,
    ConversationTimelineGroupedResponse,
    SystemEventCreate,
    SystemEventResponse,
    MessageSearchResponse,
    ConversationMessage, # added
    MessageCreate #added

)

router = APIRouter()


@router.get("/conversation/{candidate_id}", response_model=ConversationResponse)
async def get_conversation(
    candidate_id: int,
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, description="Number of messages to skip"),
    limit: int = Query(20, description="Number of messages to return"),
    q: Optional[str] = Query(None, description="Search keyword in subject/body"),
    start_date: Optional[datetime] = Query(None, description="Filter messages from this date"),
    end_date: Optional[datetime] = Query(None, description="Filter messages until this date"),
    direction: Optional[str] = Query(None, description="Filter by 'inbound' or 'outbound'"),
):
    """Get conversation messages with filtering and pagination"""
    return await ConversationService.get_conversation_messages(
        db, candidate_id, skip, limit, q, start_date, end_date, direction
    )


@router.post("/conversation/{candidate_id}/mark-read")
async def mark_conversation_read(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Mark all messages in a conversation as read"""
    return await ConversationService.mark_conversation_read(db, candidate_id)


@router.post("/conversation/{message_id}/read")
async def mark_message_read(message_id: int, db: AsyncSession = Depends(get_db)):
    """Mark a specific message as read"""
    return await ConversationService.mark_message_read(db, message_id)


@router.post("/conversation/{message_id}/unread") 
async def mark_message_unread(message_id: int, db: AsyncSession = Depends(get_db)):
    """Mark a specific message as unread"""
    return await ConversationService.mark_message_unread(db, message_id)


@router.get("/conversation/{candidate_id}/unread-count")
async def get_unread_count(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Get count of unread messages for a candidate"""
    return await ConversationService.get_unread_count(db, candidate_id)


@router.get("/conversations/unread-summary")
async def get_unread_summary(db: AsyncSession = Depends(get_db)):
    """Get summary of unread messages per candidate"""
    return await ConversationService.get_unread_summary(db)


@router.post("/system-event", response_model=SystemEventResponse)
async def create_system_event(
    event_data: SystemEventCreate, 
    db: AsyncSession = Depends(get_db)
):
    """Create a new system event"""
    return await ConversationService.create_system_event(db, event_data)


@router.get("/system-event/{candidate_id}", response_model=List[SystemEventResponse])
async def get_system_events(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Get all system events for a candidate"""
    return await ConversationService.get_system_events(db, candidate_id)


@router.delete("/message/{message_id}")
async def delete_message(message_id: int, db: AsyncSession = Depends(get_db)):
    """Soft delete a message"""
    return await ConversationService.soft_delete_message(db, message_id)


@router.post("/message/{message_id}/archive")
async def archive_message(message_id: int, db: AsyncSession = Depends(get_db)):
    """Archive a message"""
    return await ConversationService.archive_message(db, message_id)


@router.get("/search", response_model=List[MessageSearchResponse])
async def search_messages(
    q: str = Query(..., description="Search query"),
    limit: int = Query(50, le=100, description="Maximum number of results"),
    db: AsyncSession = Depends(get_db)
):
    """Search messages by content"""
    return await ConversationService.search_messages(db, q, limit)


@router.post("/conversation/{candidate_id}/send", response_model=ConversationMessage) #added
async def send_message(
    candidate_id: int,
    message: MessageCreate,  # comes from frontend
    db: AsyncSession = Depends(get_db)
):
    """Send and save a new message in the conversation"""
    new_msg = await ConversationService.save_message(
        db=db,
        candidate_id=candidate_id,
        direction=message.direction,
        sender=message.sender,
        receiver=message.receiver,
        subject=message.subject,
        body=message.body,
        attachments=message.attachments
    )

    return ConversationMessage(
        id=new_msg.id,
        direction=new_msg.direction,
        sender=new_msg.sender,
        receiver=new_msg.receiver,
        subject=new_msg.subject,
        body=new_msg.body,
        created_at=new_msg.created_at,
        attachments=new_msg.attachments or []
    )