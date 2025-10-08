"""
Inbox Router - Endpoints for inbox synchronization and email receiving
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, desc
from typing import List, Dict, Any

from ..database import get_db
from ..models.user import User
from ..models.message import Message, MessageDirection, MessageStatus
from ..models.candidate import Candidate
from ..services.token_service import get_valid_token
from ..services.graph_service import fetch_emails_from_graph, mark_email_as_read
from ..services.background_sync import get_sync_status
from ..schemas.email_schema import InboundEmailRequest

router = APIRouter()


@router.get("/sync-inbox")
async def sync_inbox(db: AsyncSession = Depends(get_db)):
    """Sync inbox from Microsoft Graph API"""
    
    # Get authenticated user
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    if not user:
        raise HTTPException(status_code=401, detail="No recruiter logged in")

    # Get valid access token
    try:
        access_token = await get_valid_token(user, db)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

    # Fetch emails from Graph API
    graph_response = fetch_emails_from_graph(access_token, limit=20)
    
    if not graph_response.get("success"):
        error_msg = graph_response.get("error", "Unknown Graph API error")
        raise HTTPException(status_code=500, detail=f"Graph API failed: {error_msg}")
    

    emails = graph_response.get("emails", [])
    saved_count = 0
    failed_mark_read = []
    recruiter_email = user.email.lower()

    for email_data in emails:
        try:
            sender_email = email_data.get("sender", "").lower()
            # Only process if sender is not recruiter (i.e., candidate reply)
            if sender_email == recruiter_email:
                continue  # Skip messages sent by yourself

            # Find candidate by sender email
            candidate_result = await db.execute(
                select(Candidate).filter(Candidate.email.ilike(sender_email))
            )
            candidate = candidate_result.scalars().first()
            candidate_id = candidate.id if candidate else None

            # Only save if sender matches a candidate
            if candidate_id is None:
                continue

            # Check for existing message by graph_id
            graph_id = email_data.get("graph_id", "")
            existing_check = await db.execute(
                select(Message).filter(Message.graph_id == graph_id)
            )
            existing_message = existing_check.scalars().first()

            if existing_message:
                # Skip duplicate but still mark as read
                mark_result = mark_email_as_read(access_token, graph_id)
                if not mark_result.get("success"):
                    failed_mark_read.append(graph_id)
                continue

            # Create message
            new_message = Message(
                candidate_id=candidate_id,
                sender=sender_email,
                receiver=user.email,
                subject=email_data.get("subject", ""),
                body=email_data.get("body", ""),
                graph_id=graph_id,
                direction=MessageDirection.INBOUND,
                is_read=False,
                attachments=email_data.get("attachments", []) if email_data.get("attachments") else None
            )

            db.add(new_message)
            await db.commit()
            await db.refresh(new_message)
            saved_count += 1

            # Mark as read in Outlook
            mark_result = mark_email_as_read(access_token, graph_id)
            if not mark_result.get("success"):
                failed_mark_read.append(graph_id)

        except Exception as e:
            await db.rollback()
            continue
    
    return {
        "success": True,
        "fetched": len(emails),
        "saved": saved_count,
        "failed_mark_read": len(failed_mark_read),
        "message": f"Synced {saved_count} new emails from inbox"
    }


@router.post("/sync-inbox-enhanced")
async def sync_inbox_enhanced(db: AsyncSession = Depends(get_db)):
    """Enhanced inbox sync with better error handling"""
    return await sync_inbox(db)  # Reuse the main sync logic


@router.get("/inbox-status")
async def inbox_status(db: AsyncSession = Depends(get_db)):
    """Health check endpoint showing background inbox sync status"""
    
    # Get sync status from background service
    sync_status = get_sync_status()
    
    # Count total messages in database (excluding deleted)
    try:
        total_messages_result = await db.execute(
            select(func.count(Message.id)).filter(Message.is_deleted == False)
        )
        total_messages = total_messages_result.scalar()
        
        # Count inbound messages specifically (excluding deleted)
        inbound_messages_result = await db.execute(
            select(func.count(Message.id))
            .filter(Message.direction == MessageDirection.INBOUND)
            .filter(Message.is_deleted == False)
        )
        inbound_messages = inbound_messages_result.scalar()
        
    except Exception as e:
        total_messages = None
        inbound_messages = None
        if not sync_status.get("last_error"):
            sync_status["last_error"] = f"Database error: {str(e)}"
    
    return {
        "last_sync": sync_status.get("last_sync"),
        "fetched_last": sync_status.get("fetched_last"),
        "total_messages": total_messages,
        "inbound_messages": inbound_messages,
        "last_error": sync_status.get("last_error"),
        "is_running": sync_status.get("is_running", False),
        "sync_interval_seconds": sync_status.get("sync_interval_seconds"),
        "total_runs": sync_status.get("total_runs", 0),
        "successful_runs": sync_status.get("successful_runs", 0),
        "consecutive_failures": sync_status.get("consecutive_failures", 0),
        "is_disabled": sync_status.get("is_disabled", False),
        "disabled_until": sync_status.get("disabled_until"),
        "status": "healthy" if not sync_status.get("last_error") else "error"
    }


@router.get("/inbox")
async def get_inbox(db: AsyncSession = Depends(get_db)):
    """Get inbox messages"""
    result = await db.execute(
        select(Message)
        .filter(Message.direction == MessageDirection.INBOUND)
        .filter(Message.is_deleted == False)
        .order_by(desc(Message.created_at))
        .limit(50)
    )
    messages = result.scalars().all()
    
    return {
        "messages": [
            {
                "id": msg.id,
                "candidate_id": msg.candidate_id,
                "sender": msg.sender,
                "subject": msg.subject,
                "body": msg.body[:200],  # Truncate for inbox view
                "created_at": msg.created_at,
                "is_read": msg.is_read,
                "attachments": len(msg.attachments) if msg.attachments else 0
            }
            for msg in messages
        ],
        "total": len(messages)
    }


@router.post("/inbound")
async def receive_inbound_email(req: InboundEmailRequest, db: AsyncSession = Depends(get_db)):
    """Handle incoming emails from webhooks or external sources"""
    
    # Find candidate by sender email
    from ..services.email_service import EmailService
    candidate_id = await EmailService.get_candidate_id_by_email(db, req.sender)
    
    # Get a default receiver (first user/recruiter for now)
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    receiver_email = user.email if user else "inbox@company.com"  # fallback
    
    # Create inbound message
    new_msg = Message(
        candidate_id=candidate_id,
        sender=req.sender,
        receiver=receiver_email,
        subject=req.subject,
        body=req.body,
        direction=MessageDirection.INBOUND,
        attachments=req.attachments,
        graph_id=None  # Set to None to avoid uniqueness constraint issues
    )
    db.add(new_msg)
    await db.commit()
    await db.refresh(new_msg)
    
    return {"status": "received", "message_id": new_msg.id}