"""
Scheduling Router - Endpoints for email scheduling operations
"""
from fastapi import APIRouter, Depends, Form, File, UploadFile, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update
from typing import List, Optional
from datetime import datetime

from ..database import get_db
from ..models.message import Message, MessageDirection, MessageStatus
from ..models.candidate import Candidate
from ..services.email_service import EmailService
from ..services.attachment_service import AttachmentService

router = APIRouter()


@router.post("/schedule")
async def schedule_email(
    recipient: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
    scheduled_for: datetime = Form(..., description="When to send the email (ISO format)"),
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """Schedule an email to be sent at a future time"""
    
    # Get authenticated user
    user = await EmailService.get_authenticated_user(db)
    
    # Get or create candidate
    candidate_id = await EmailService.get_candidate_id_by_email(db, recipient)
    
    # Create scheduled message record
    new_msg = Message(
        candidate_id=candidate_id,
        sender=user.email,
        receiver=recipient,
        subject=subject,
        body=body,
        direction=MessageDirection.OUTBOUND,
        status=MessageStatus.scheduled,
        scheduled_for=scheduled_for
    )
    db.add(new_msg)
    await db.flush()  # Get the ID without committing
    
    # Process attachments if any
    attachment_metadata = []
    if attachments and any(f.filename for f in attachments):
        try:
            attachment_metadata = await AttachmentService.save_multiple_attachments(
                attachments, new_msg.id
            )
            new_msg.attachments = attachment_metadata
        except HTTPException as e:
            await db.rollback()
            raise e
    
    await db.commit()
    await db.refresh(new_msg)
    
    return {
        "success": True,
        "status": "scheduled",
        "message": f"Email scheduled for {scheduled_for.isoformat()}",
        "recipient": recipient,
        "subject": subject,
        "message_id": new_msg.id,
        "scheduled_for": scheduled_for.isoformat(),
        "attachments_count": len(attachment_metadata)
    }


@router.get("/schedule/list/{candidate_id}")
async def list_scheduled_emails(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """List all scheduled emails for a candidate"""
    
    result = await db.execute(
        select(Message)
        .filter(Message.candidate_id == candidate_id)
        .filter(Message.status == MessageStatus.scheduled)
        .filter(Message.is_deleted == False)
        .order_by(Message.scheduled_for.asc())
    )
    scheduled_messages = result.scalars().all()
    
    return {
        "candidate_id": candidate_id,
        "scheduled_emails": [
            {
                "message_id": msg.id,
                "subject": msg.subject,
                "body": msg.body[:100] + "..." if len(msg.body or "") > 100 else msg.body,
                "scheduled_for": msg.scheduled_for.isoformat() if msg.scheduled_for else None,
                "created_at": msg.created_at.isoformat(),
                "attachments_count": len(msg.attachments) if msg.attachments else 0
            }
            for msg in scheduled_messages
        ],
        "total": len(scheduled_messages)
    }


@router.delete("/schedule/{message_id}")
async def cancel_scheduled_email(message_id: int, db: AsyncSession = Depends(get_db)):
    """Cancel a scheduled email"""
    
    # Get the scheduled message
    result = await db.execute(
        select(Message).filter(
            Message.id == message_id,
            Message.status == MessageStatus.scheduled
        )
    )
    message = result.scalars().first()
    
    if not message:
        raise HTTPException(
            status_code=404, 
            detail="Scheduled message not found or already sent"
        )
    
    # Check if it's already past the scheduled time
    if message.scheduled_for and message.scheduled_for <= datetime.utcnow():
        raise HTTPException(
            status_code=400,
            detail="Cannot cancel email - scheduled time has already passed"
        )
    
    # Update status to cancelled (we can add this status to the enum if needed)
    # For now, we'll use soft delete
    message.is_deleted = True
    await db.commit()
    
    return {
        "success": True,
        "status": "cancelled",
        "message": "Scheduled email has been cancelled",
        "message_id": message_id
    }