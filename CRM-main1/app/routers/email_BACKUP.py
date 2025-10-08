from fastapi import APIRouter, Depends, Query, HTTPException, Form, File, UploadFile
from sqlalchemy import update, delete, or_, and_
from sqlalchemy.ext.asyncio import AsyncSession
from ..models.candidate import Candidate
from sqlalchemy import func, desc
from sqlalchemy.future import select
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from ..database import get_db
from ..models.user import User
from ..models.message import Message, MessageDirection, MessageStatus
from ..models.candidate import Candidate
from ..models.template import EmailTemplate
from ..services.token_service import get_valid_token
from fastapi import Request
# Removed Jinja2Templates import - not needed
# Removed unused HTMLResponse import
from ..services.graph_service import (
    send_email,
    send_email_via_graph,
    fetch_emails_from_graph,
    mark_email_as_read,
    send_email_with_attachment,
    list_emails,
    list_attachments,
    reply_to_email_via_graph,
    forward_email_via_graph,
)
from ..services.attachment_service import AttachmentService
from ..services.ai_service import AIService
import requests
import aiofiles
from pathlib import Path
from ..schemas.email_schema import (
    EmailSendRequest,
    ConversationResponse,
    ConversationMessage,
    ConversationTimelineResponse,
    ConversationTimelineGroupedResponse,
    SystemEventCreate,
    SystemEventResponse,
    CandidateDashboardResponse,
    CandidateDashboardItem,
    InboundEmailRequest,
    EmailTemplateCreate,
    EmailTemplateUpdate,
    EmailTemplateResponse,
    MessageSearchResponse,
)
from datetime import datetime
from typing import Optional, List, Dict, Any
import base64
router = APIRouter()


# -----------------
# Debug Route for Testing
# -----------------
@router.get("/debug-dashboard")
async def debug_dashboard(db: AsyncSession = Depends(get_db)):
    from sqlalchemy import select
    result = await db.execute(select(Candidate))
    candidates = result.scalars().all()
    return {
        "candidate_count": len(candidates),
        "candidates": [ {"id": c.id, "name": c.name, "email": c.email} for c in candidates ]
    }


# -----------------
# Helper: Resolve Candidate by Email
# -----------------
async def get_candidate_id_by_email(db: AsyncSession, email: str):
    result = await db.execute(select(Candidate).filter_by(email=email))
    candidate = result.scalars().first()
    return candidate.id if candidate else None


# -----------------
# Helper: Download and Save Email Attachments from Graph API
# -----------------
async def download_and_save_attachments(
    access_token: str, 
    message_graph_id: str, 
    message_id: int,
    attachment_metadata: List[Dict[str, Any]]
) -> List[Dict[str, Any]]:
    """
    Download attachments from Microsoft Graph API and save locally
    Returns updated attachment metadata with local file paths
    """
    saved_attachments = []
    
    for attachment_meta in attachment_metadata:
        try:
            graph_attachment_id = attachment_meta.get("id")
            if not graph_attachment_id:
                continue
                
            # Fetch attachment content from Graph API
            content_url = f"https://graph.microsoft.com/v1.0/me/messages/{message_graph_id}/attachments/{graph_attachment_id}/$value"
            headers = {"Authorization": f"Bearer {access_token}"}
            
            response = requests.get(content_url, headers=headers, timeout=60)
            if response.status_code != 200:
                # Skip this attachment but don't fail the whole process
                continue
            
            # Prepare file for saving
            filename = attachment_meta.get("name", f"attachment_{graph_attachment_id}")
            safe_filename = AttachmentService.sanitize_filename(filename)
            content_type = attachment_meta.get("contentType", "application/octet-stream")
            file_content = response.content
            
            # Validate file size
            if len(file_content) > 10 * 1024 * 1024:  # 10MB limit
                continue  # Skip large files
            
            # Save file using AttachmentService pattern
            AttachmentService.ensure_attachments_dir()
            
            # Generate unique attachment ID for local storage
            import uuid
            local_attachment_id = str(uuid.uuid4())
            
            # Create message-specific directory
            message_dir = Path("app/attachments") / str(message_id)
            message_dir.mkdir(exist_ok=True)
            
            # Determine file extension and create file path
            file_ext = Path(safe_filename).suffix or '.bin'
            storage_filename = f"{local_attachment_id}{file_ext}"
            file_path = message_dir / storage_filename
            
            # Save file asynchronously
            async with aiofiles.open(file_path, 'wb') as f:
                await f.write(file_content)
            
            # Create updated attachment metadata with local storage info
            updated_meta = {
                "id": local_attachment_id,  # Use local ID for downloads
                "graph_id": graph_attachment_id,  # Keep original Graph ID for reference
                "name": safe_filename,
                "content_type": content_type,
                "size": len(file_content),
                "path": str(file_path.relative_to(Path("app")))
            }
            
            saved_attachments.append(updated_meta)
            
        except Exception as e:
            # Log error but continue with other attachments
            print(f"Failed to download attachment {attachment_meta.get('name', 'unknown')}: {str(e)}")
            continue
    
    return saved_attachments


# -----------------
# Send Email (Enhanced with real-time Graph API)
# -----------------
@router.post("/send")
async def send(
    request: Request,
    db: AsyncSession = Depends(get_db),
    # Optional parameters for JSON requests
    recipient: Optional[str] = Form(None),
    subject: Optional[str] = Form(None),
    body: Optional[str] = Form(None),
    attachments: List[UploadFile] = File(default=[])
):
    """Send email in real-time via Microsoft Graph API and save to database (supports both JSON and FormData)"""
    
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

    # Handle both JSON and FormData requests
    if request.headers.get("content-type", "").startswith("application/json"):
        # JSON request - parse body
        try:
            json_data = await request.json()
            recipient_email = json_data.get("recipient")
            email_subject = json_data.get("subject")
            email_body = json_data.get("body")
            json_attachments = json_data.get("attachments", [])
        except Exception as e:
            raise HTTPException(status_code=400, detail="Invalid JSON request")
        
        # For JSON requests, handle attachments as metadata only (legacy support)
        graph_attachments = json_attachments
        attachment_metadata = []
        
    else:
        # FormData request - use form parameters
        recipient_email = recipient
        email_subject = subject
        email_body = body
        
        if not recipient_email or not email_subject or not email_body:
            raise HTTPException(status_code=400, detail="Missing required fields: recipient, subject, body")
        
        # Create message record first to get ID for attachment storage
        candidate_id = await get_candidate_id_by_email(db, recipient_email)
        
        new_msg = Message(
            candidate_id=candidate_id,
            sender=user.email,
            receiver=recipient_email,
            subject=email_subject,
            body=email_body,
            direction=MessageDirection.OUTBOUND,
            status=MessageStatus.draft  # Start as draft until sent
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
            except HTTPException as e:
                await db.rollback()
                raise e
        
        # Update message with attachment metadata
        new_msg.attachments = attachment_metadata
        
        # Prepare attachments for Graph API (base64 encoded)
        graph_attachments = []
        for meta in attachment_metadata:
            file_path = AttachmentService.get_attachment_path(new_msg.id, meta["id"])
            if file_path and file_path.exists():
                with open(file_path, 'rb') as f:
                    file_content = f.read()
                    graph_attachments.append({
                        "name": meta["name"],
                        "contentBytes": base64.b64encode(file_content).decode('utf-8'),
                        "contentType": meta["content_type"]
                    })
    
    # For JSON requests, handle message creation here
    if request.headers.get("content-type", "").startswith("application/json"):
        candidate_id = await get_candidate_id_by_email(db, recipient_email)
        new_msg = Message(
            candidate_id=candidate_id,
            sender=user.email,
            receiver=recipient_email,
            subject=email_subject,
            body=email_body,
            direction=MessageDirection.OUTBOUND,
        )
        db.add(new_msg)
        await db.flush()
    
    # Send email via Graph API with enhanced error handling
    graph_response = send_email_via_graph(
        access_token=access_token,
        candidate_email=recipient_email,
        subject=email_subject,
        body=email_body,
        attachments=graph_attachments
    )
    
    # Update message status and graph_id based on send result
    if graph_response.get("success"):
        new_msg.status = MessageStatus.sent
        new_msg.graph_id = f"sent_{datetime.now().isoformat()}"
    else:
        new_msg.status = MessageStatus.failed
        new_msg.graph_id = f"failed_{datetime.now().isoformat()}"
    
    await db.commit()
    
    # Return comprehensive response
    if graph_response.get("success"):
        response_data = {
            "success": True,
            "status": "sent",
            "message": "Email sent successfully via Microsoft Graph API",
            "recipient": recipient_email,
            "subject": email_subject,
            "message_id": new_msg.id,
            "graph_response": graph_response
        }
        
        # Add attachment info for FormData requests
        if not request.headers.get("content-type", "").startswith("application/json"):
            response_data["attachments_count"] = len(attachment_metadata)
            response_data["attachments"] = [{"name": meta["name"], "size": meta["size"]} for meta in attachment_metadata]
        
        return response_data
    else:
        return {
            "success": False,
            "status": "failed",
            "message": "Email failed to send via Graph API",
            "error": graph_response.get("error", "Unknown error"),
            "recipient": recipient_email,
            "subject": email_subject,
            "message_id": new_msg.id,
            "attachments_count": len(attachment_metadata) if 'attachment_metadata' in locals() else 0,
            "saved_for_retry": True,
            "graph_response": graph_response
        }


# -----------------
# Send Email with Attachments (FormData Upload)
# -----------------
@router.post("/send-with-attachments")
async def send_with_attachments(
    recipient: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """Send email with file attachments via Microsoft Graph API and save to database"""
    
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

    # Get or create candidate
    candidate_id = await get_candidate_id_by_email(db, recipient)
    
    # Create message record first to get ID for attachment storage
    new_msg = Message(
        candidate_id=candidate_id,
        sender=user.email,
        receiver=recipient,
        subject=subject,
        body=body,
        direction=MessageDirection.OUTBOUND,
        status=MessageStatus.draft  # Start as draft until sent
    )
    db.add(new_msg)
    await db.flush()  # Get the ID without committing
    
    # Process attachments
    attachment_metadata = []
    if attachments and any(f.filename for f in attachments):
        try:
            attachment_metadata = await AttachmentService.save_multiple_attachments(
                attachments, new_msg.id
            )
        except HTTPException as e:
            await db.rollback()
            raise e
    
    # Update message with attachment metadata
    new_msg.attachments = attachment_metadata
    
    # Prepare attachments for Graph API (base64 encoded for Graph)
    graph_attachments = []
    for meta in attachment_metadata:
        file_path = AttachmentService.get_attachment_path(new_msg.id, meta["id"])
        if file_path and file_path.exists():
            with open(file_path, 'rb') as f:
                file_content = f.read()
                graph_attachments.append({
                    "name": meta["name"],
                    "contentBytes": base64.b64encode(file_content).decode('utf-8'),
                    "contentType": meta["content_type"]
                })
    
    # Send email via Graph API with attachments
    graph_response = send_email_via_graph(
        access_token=access_token,
        candidate_email=recipient,
        subject=subject,
        body=body,
        attachments=graph_attachments
    )
    
    # Update message status and graph_id based on send result
    if graph_response.get("success"):
        new_msg.status = MessageStatus.sent
        new_msg.graph_id = f"sent_with_attachments_{datetime.now().isoformat()}"
    else:
        new_msg.status = MessageStatus.failed
        new_msg.graph_id = f"failed_{datetime.now().isoformat()}"
    
    await db.commit()
    
    # Return comprehensive response
    if graph_response.get("success"):
        return {
            "success": True,
            "status": "sent",
            "message": "Email sent successfully with attachments via Microsoft Graph API",
            "recipient": recipient,
            "subject": subject,
            "message_id": new_msg.id,
            "attachments_count": len(attachment_metadata),
            "attachments": [{"name": meta["name"], "size": meta["size"]} for meta in attachment_metadata],
            "graph_response": graph_response
        }
    else:
        return {
            "success": False,
            "status": "failed",
            "message": "Email failed to send via Graph API",
            "error": graph_response.get("error", "Unknown error"),
            "recipient": recipient,
            "subject": subject,
            "message_id": new_msg.id,
            "attachments_count": len(attachment_metadata),
            "saved_for_retry": True,
            "graph_response": graph_response
        }


# -----------------
# Send From Template (Enhanced with real-time Graph API)
# -----------------
@router.post("/send-from-template")
async def send_from_template(candidate_id: int, template_id: int, db: AsyncSession = Depends(get_db)):
    """Send email from template via Microsoft Graph API and save to database"""
    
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

    # Get candidate
    candidate = await db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    # Get template
    template = await db.get(EmailTemplate, template_id)
    if not template:
        raise HTTPException(status_code=404, detail="Email template not found")

    # Send email via Graph API
    graph_response = send_email_via_graph(
        access_token=access_token,
        candidate_email=candidate.email,
        subject=template.subject,
        body=template.body,
        attachments=[]  # Templates don't have attachments by default
    )
    
    # Create message record
    graph_id = ""
    if graph_response.get("success"):
        graph_id = f"template_sent_{datetime.now().isoformat()}"

    new_msg = Message(
        candidate_id=candidate.id,
        sender=user.email,
        receiver=candidate.email,
        subject=template.subject,
        body=template.body,
        graph_id=graph_id,
        direction=MessageDirection.OUTBOUND,
    )
    db.add(new_msg)
    await db.commit()
    
    # Return comprehensive response
    if graph_response.get("success"):
        return {
            "success": True,
            "status": "sent from template",
            "message": f"Email sent successfully using template '{template.name}'",
            "template_name": template.name,
            "recipient": candidate.email,
            "subject": template.subject,
            "message_id": new_msg.id,
            "graph_response": graph_response
        }
    else:
        return {
            "success": False,
            "status": "failed",
            "message": f"Failed to send email using template '{template.name}'",
            "error": graph_response.get("error", "Unknown error"),
            "template_name": template.name,
            "recipient": candidate.email,
            "subject": template.subject,
            "message_id": new_msg.id,
            "saved_for_retry": True,
            "graph_response": graph_response
        }


# -----------------
# Standalone Inbox Sync Function
# -----------------
async def sync_inbox(db: AsyncSession) -> Dict[str, Any]:
    """
    Enhanced inbox sync function that fetches latest 20 emails from Microsoft Graph API
    
    Args:
        db: Database session
        
    Returns:
        Dict with sync results including counts and any errors
    """
    
    # Get authenticated user
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    if not user:
        return {
            "success": False,
            "error": "No recruiter user found for sync"
        }

    # Get valid access token
    try:
        access_token = await get_valid_token(user, db)
    except Exception as e:
        return {
            "success": False,
            "error": f"Authentication failed: {str(e)}"
        }

    # Fetch latest 20 emails from Graph API (both read and unread)
    graph_response = fetch_emails_from_graph(access_token, limit=100, unread_only=False) # changes here 06/10
    
    if not graph_response.get("success"):
        return {
            "success": False,
            "error": f"Failed to fetch emails: {graph_response.get('error', 'Unknown error')}",
            "status_code": graph_response.get("status_code")
        }
    
    emails = graph_response.get("emails", [])
    
    # Process each email
    saved_count = 0
    unmatched_emails = []
    
    for email_data in emails:
        try:
            # Check for existing message by graph_id to prevent duplicates
            existing_check = await db.execute(
                select(Message).filter(Message.graph_id == email_data.get("graph_id", ""))
            )
            existing_message = existing_check.scalars().first()
            
            if existing_message:
                # Message already exists, skip
                continue
            
            # Match candidate by sender email
            sender_email = email_data.get("sender", "").lower()
            
            candidate_result = await db.execute(
                select(Candidate).filter(Candidate.email.ilike(sender_email))
            )
            candidate = candidate_result.scalars().first()
            candidate_id = candidate.id if candidate else None
            
            # Determine receiver (the authenticated user's email)
            recipients = email_data.get("recipients", [])
            receiver = user.email
            if recipients:
                # Use the first recipient that matches our user or just use the first one
                receiver = next((r for r in recipients if r.lower() == user.email.lower()), recipients[0])
            
            # Create message record first (without attachments)
            new_message = Message(
                candidate_id=candidate_id,
                sender=sender_email,
                receiver=receiver,
                subject=email_data.get("subject", ""),
                body=email_data.get("body", ""),
                graph_id=email_data.get("graph_id", ""),
                direction=MessageDirection.INBOUND,
                is_read=email_data.get("is_read", False)
            )
            
            # Save to database to get message ID for attachment storage
            try:
                db.add(new_message)
                await db.flush()  # Get ID without committing
                
                # Handle attachments - download and save locally
                attachment_info = []
                raw_attachments = email_data.get("attachments", [])
                if raw_attachments:
                    # Prepare metadata for download function
                    temp_attachment_metadata = []
                    for attachment in raw_attachments:
                        temp_attachment_metadata.append({
                            "id": attachment.get("id"),
                            "name": attachment.get("name"),
                            "contentType": attachment.get("content_type"),
                            "size": attachment.get("size")
                        })
                    
                    # Download and save attachments locally
                    attachment_info = await download_and_save_attachments(
                        access_token=access_token,
                        message_graph_id=email_data.get("graph_id", ""),
                        message_id=new_message.id,
                        attachment_metadata=temp_attachment_metadata
                    )
                
                # Update message with attachment metadata
                new_message.attachments = attachment_info if attachment_info else None
                
                # Commit the transaction
                await db.commit()
                await db.refresh(new_message)
                saved_count += 1
                
                # Track unmatched emails (no candidate found)
                if not candidate_id:
                    unmatched_emails.append({
                        "from": sender_email,
                        "from_name": email_data.get("sender_name", ""),
                        "subject": email_data.get("subject", ""),
                        "received": email_data.get("received_datetime"),
                        "message_id": new_message.id
                    })
                    
            except IntegrityError:
                # Rollback on uniqueness violation (race condition)
                await db.rollback()
                continue
            except Exception as e:
                # Rollback on any other database error
                await db.rollback()
                continue
                
        except Exception as e:
            # Continue processing other emails even if this one fails
            continue
    
    # Return comprehensive results
    return {
        "success": True,
        "fetched": len(emails),
        "saved": saved_count,
        "matched": saved_count - len(unmatched_emails),
        "unmatched": unmatched_emails,
        "summary": f"Successfully synced {saved_count} out of {len(emails)} emails from inbox"
    }


# -----------------
# Inbox Sync Endpoint - Microsoft Graph API Integration
# -----------------
@router.get("/sync-inbox")
async def sync_inbox_endpoint(db: AsyncSession = Depends(get_db), limit: int = 50):
    """
    Sync unread emails from Microsoft Graph API and match to candidates
    
    Fetches unread emails from Outlook, matches by email address to candidates,
    saves to messages table, and marks as read in Outlook.
    
    Returns:
        Summary with counts of fetched, saved, and unmatched emails
    """
    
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
    graph_response = fetch_emails_from_graph(access_token, limit)
    
    if not graph_response.get("success"):
        if graph_response.get("status_code") == 401:
            raise HTTPException(status_code=401, detail="Authentication failed - Token expired")
        else:
            raise HTTPException(
                status_code=500, 
                detail=f"Failed to fetch emails: {graph_response.get('error', 'Unknown error')}"
            )
    
    emails = graph_response.get("emails", [])
    
    # Process each email
    saved_count = 0
    unmatched_emails = []
    failed_mark_read = []
    
    for email_data in emails:
        try:
            # Match candidate by sender email
            sender_email = email_data.get("sender", "").lower()
            
            candidate_result = await db.execute(
                select(Candidate).filter(Candidate.email.ilike(sender_email))
            )
            candidate = candidate_result.scalars().first()
            candidate_id = candidate.id if candidate else None
            
            # Determine receiver (the authenticated user's email)
            recipients = email_data.get("recipients", [])
            receiver = user.email
            if recipients:
                # Use the first recipient that matches our user or just use the first one
                receiver = next((r for r in recipients if r.lower() == user.email.lower()), recipients[0])
            
            # Check for existing message by graph_id to prevent duplicates
            existing_check = await db.execute(
                select(Message).filter(Message.graph_id == email_data.get("graph_id", ""))
            )
            existing_message = existing_check.scalars().first()
            
            if existing_message:
                # Message already exists, skip but still attempt to mark as read
                print(f"Skipping duplicate email with graph_id: {email_data.get('graph_id')}")
                
                # Still attempt to mark as read in case it failed before
                mark_result = mark_email_as_read(access_token, email_data.get("graph_id"))
                if not mark_result.get("success"):
                    failed_mark_read.append({
                        "graph_id": email_data.get("graph_id"),
                        "subject": email_data.get("subject"),
                        "error": mark_result.get("error")
                    })
                continue
            
            # Create message record first (without attachments)
            new_message = Message(
                candidate_id=candidate_id,
                sender=sender_email,
                receiver=receiver,
                subject=email_data.get("subject", ""),
                body=email_data.get("body", ""),
                graph_id=email_data.get("graph_id", ""),
                direction=MessageDirection.INBOUND,
                is_read=False
            )
            
            # Save to database to get message ID for attachment storage
            try:
                db.add(new_message)
                await db.flush()  # Get ID without committing
                
                # Handle attachments - download and save locally
                attachment_info = []
                raw_attachments = email_data.get("attachments", [])
                if raw_attachments:
                    # Prepare metadata for download function
                    temp_attachment_metadata = []
                    for attachment in raw_attachments:
                        temp_attachment_metadata.append({
                            "id": attachment.get("id"),
                            "name": attachment.get("name"),
                            "contentType": attachment.get("content_type"),
                            "size": attachment.get("size")
                        })
                    
                    # Download and save attachments locally
                    attachment_info = await download_and_save_attachments(
                        access_token=access_token,
                        message_graph_id=email_data.get("graph_id", ""),
                        message_id=new_message.id,
                        attachment_metadata=temp_attachment_metadata
                    )
                
                # Update message with attachment metadata
                new_message.attachments = attachment_info if attachment_info else None
                
                # Commit the transaction
                await db.commit()
                await db.refresh(new_message)
                saved_count += 1
            except IntegrityError as e:
                # Rollback on uniqueness violation (race condition - email already exists)
                await db.rollback()
                print(f"Duplicate email detected (race condition) for graph_id: {email_data.get('graph_id', 'unknown')}")
                # Even though we couldn't insert, still mark as read in Outlook
                mark_result = mark_email_as_read(access_token, email_data.get("graph_id"))
                if not mark_result.get("success"):
                    failed_mark_read.append({
                        "graph_id": email_data.get("graph_id"),
                        "subject": email_data.get("subject"),
                        "error": mark_result.get("error")
                    })
                continue
            except Exception as e:
                # Rollback on any other database error
                await db.rollback()
                print(f"Database error saving email {email_data.get('graph_id', 'unknown')}: {str(e)}")
                # Continue processing other emails even if this one fails
                continue
            
            # Mark as read in Outlook
            mark_result = mark_email_as_read(access_token, email_data.get("graph_id"))
            if not mark_result.get("success"):
                failed_mark_read.append({
                    "graph_id": email_data.get("graph_id"),
                    "subject": email_data.get("subject"),
                    "error": mark_result.get("error")
                })
            
            # Track unmatched emails (no candidate found)
            if not candidate_id:
                unmatched_emails.append({
                    "from": sender_email,
                    "from_name": email_data.get("sender_name", ""),
                    "subject": email_data.get("subject", ""),
                    "received": email_data.get("received_datetime"),
                    "message_id": new_message.id
                })
                
        except Exception as e:
            # Log error but continue processing other emails
            print(f"Error processing email {email_data.get('graph_id', 'unknown')}: {str(e)}")
            continue
    
    # Prepare response
    response = {
        "success": True,
        "fetched": len(emails),
        "saved": saved_count,
        "matched": saved_count - len(unmatched_emails),
        "unmatched": unmatched_emails,
        "summary": f"Successfully synced {saved_count} emails from inbox"
    }
    
    # Add warnings if any emails failed to mark as read
    if failed_mark_read:
        response["warnings"] = {
            "failed_mark_read": failed_mark_read,
            "message": f"{len(failed_mark_read)} emails saved but failed to mark as read in Outlook"
        }
    
    return response


# -----------------
# Enhanced Inbox Sync Endpoint - Latest 20 Emails
# -----------------
@router.post("/sync-inbox-enhanced")
async def sync_inbox_enhanced(db: AsyncSession = Depends(get_db)):
    """
    Enhanced inbox sync endpoint that fetches latest 20 emails (both read and unread)
    from Microsoft Graph API and saves them to the database
    
    Uses the standalone sync_inbox function to process emails and map to candidates
    
    Returns:
        Comprehensive sync results with counts and detailed information
    """
    
    # Call the standalone sync function
    result = await sync_inbox(db)
    
    # Return the results directly from the function
    if result.get("success"):
        return result
    else:
        # Convert errors to HTTP exceptions
        if "Authentication failed" in result.get("error", ""):
            raise HTTPException(status_code=401, detail=result.get("error"))
        elif result.get("status_code") == 401:
            raise HTTPException(status_code=401, detail=result.get("error"))
        else:
            raise HTTPException(status_code=500, detail=result.get("error"))


# -----------------
# Inbox Status - Health Check for Background Sync
# -----------------
@router.get("/inbox-status")
async def inbox_status(db: AsyncSession = Depends(get_db)):
    """
    Health check endpoint showing background inbox sync status
    
    Returns:
        Current sync status, last sync time, message counts, and any errors
    """
    from ..services.background_sync import get_sync_status
    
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
        "status": "healthy" if not sync_status.get("last_error") else "error"
    }


# -----------------
# Mark All Messages for Candidate as Read
# -----------------
@router.post("/conversation/{candidate_id}/mark-read")
async def mark_conversation_read(
    candidate_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Mark all messages for a specific candidate as read
    
    Args:
        candidate_id: The ID of the candidate whose messages should be marked as read
        
    Returns:
        JSON with success status and count of updated messages
    """
    try:
        # Check if candidate exists
        candidate_check = await db.execute(
            select(Candidate).filter(Candidate.id == candidate_id)
        )
        candidate = candidate_check.scalars().first()
        
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Update all unread messages for this candidate to read
        update_stmt = (
            update(Message)
            .where(Message.candidate_id == candidate_id)
            .where(Message.is_read == False)
            .values(is_read=True)
        )
        
        result = await db.execute(update_stmt)
        await db.commit()
        
        updated_count = result.rowcount
        
        return {
            "success": True,
            "updated_count": updated_count
        }
        
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


# -----------------
# Mark Single Message as Unread
# -----------------
@router.post("/message/{message_id}/mark-unread")
async def mark_message_unread(
    message_id: int,
    db: AsyncSession = Depends(get_db)
):
    """
    Mark a single message as unread
    
    Args:
        message_id: The ID of the message to mark as unread
        
    Returns:
        JSON with success status and message ID
    """
    try:
        # Check if message exists
        existing_check = await db.execute(
            select(Message).filter(Message.id == message_id)
        )
        message = existing_check.scalars().first()
        
        if not message:
            raise HTTPException(status_code=404, detail="Message not found")
        
        # Update the message to unread
        update_stmt = (
            update(Message)
            .where(Message.id == message_id)
            .values(is_read=False)
        )
        
        await db.execute(update_stmt)
        await db.commit()
        
        return {
            "success": True,
            "message_id": message_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


# -----------------
# Inbox (Fetch + Store Inbound)
# -----------------
@router.get("/inbox")
async def inbox(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    if not user:
        return {"error": "No recruiter logged in"}

    access_token = await get_valid_token(user, db)
    emails = list_emails(access_token, top=10)

    for item in emails.get("value", []):
        existing = await db.execute(select(Message).filter_by(graph_id=item["id"]))
        if not existing.scalars().first():
            sender_email = item["from"]["emailAddress"]["address"]
            candidate_id = await get_candidate_id_by_email(db, sender_email)

            # fetch attachments metadata
            attachments = list_attachments(access_token, item["id"])
            attachment_meta = [
                {"id": a["id"], "name": a["name"], "contentType": a.get("contentType")}
                for a in attachments.get("value", [])
            ] if attachments else None

            new_msg = Message(
                candidate_id=candidate_id,
                sender=sender_email,
                receiver=user.email,
                subject=item["subject"],
                body=item["body"]["content"],
                graph_id=item["id"],
                direction=MessageDirection.INBOUND,
                attachments=attachment_meta,
            )
            db.add(new_msg)
    await db.commit()

    return emails

from datetime import datetime
from typing import Optional

@router.get("/conversation/{candidate_id}", response_model=ConversationResponse)
async def get_conversation(
    candidate_id: int,
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, description="Number of messages to skip"),
    limit: int = Query(100, description="Number of messages to return"), # important to show  06/10 messages by default
    q: Optional[str] = Query(None, description="Search keyword in subject/body"),
    start_date: Optional[datetime] = Query(None, description="Filter messages from this date"),
    end_date: Optional[datetime] = Query(None, description="Filter messages until this date"),
    direction: Optional[str] = Query(None, description="Filter by 'inbound' or 'outbound'"),
):
    query = select(Message).filter_by(candidate_id=candidate_id)

    if q:
        query = query.filter(
            (Message.subject.ilike(f"%{q}%")) |
            (Message.body.ilike(f"%{q}%"))
        )
    if start_date:
        query = query.filter(Message.created_at >= start_date)
    if end_date:
        query = query.filter(Message.created_at <= end_date)
    if direction:
        query = query.filter(Message.direction == direction)

    query = query.order_by(Message.created_at.asc()).offset(skip).limit(limit)
    result = await db.execute(query)
    messages = result.scalars().all()

    return ConversationResponse(
        candidate_id=candidate_id,
        messages=[
            ConversationMessage(
                id=m.id,
                direction=m.direction,
                sender=m.sender,
                receiver=m.receiver,
                subject=m.subject,
                body=m.body,
                created_at=m.created_at,
                attachments=m.attachments if m.attachments else []
            )
            for m in messages
        ]
    )

# Download Attachment
import base64
import requests
from fastapi.responses import Response, StreamingResponse
from urllib.parse import quote
import io

@router.get("/attachment/{message_id}/{attachment_id}")
async def download_attachment(message_id: int, attachment_id: str, db: AsyncSession = Depends(get_db)):
    """Download attachment from local storage and serve as file"""
    
    try:
        # Get message to retrieve attachment metadata
        result = await db.execute(select(Message).filter(Message.id == message_id))
        message = result.scalars().first()
        
        if not message:
            raise HTTPException(status_code=404, detail="Message not found")
        
        if not message.attachments:
            raise HTTPException(status_code=404, detail="No attachments found for this message")
        
        # Use AttachmentService to handle the file response
        return await AttachmentService.get_attachment_response(
            message_id, attachment_id, message.attachments
        )
        
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to download attachment: {str(e)}")
@router.post("/conversation/{message_id}/read")
async def mark_as_read(message_id: int, db: AsyncSession = Depends(get_db)):
    message = await db.get(Message, message_id)
    if not message:
        return {"error": "Message not found"}

    message.is_read = True
    db.add(message)
    await db.commit()
    return {"status": "marked as read", "id": message_id}


@router.post("/conversation/{message_id}/unread")
async def mark_as_unread(message_id: int, db: AsyncSession = Depends(get_db)):
    message = await db.get(Message, message_id)
    if not message:
        return {"error": "Message not found"}

    message.is_read = False
    db.add(message)
    await db.commit()
    return {"status": "marked as unread", "id": message_id}
@router.get("/conversation/{candidate_id}/unread-count")
async def get_unread_count(candidate_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Message).filter_by(candidate_id=candidate_id, is_read=False).filter(Message.is_deleted == False)
    )
    unread_messages = result.scalars().all()
    return {"candidate_id": candidate_id, "unread_count": len(unread_messages)}
from sqlalchemy import func

@router.get("/conversations/unread-summary")
async def get_unread_summary(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Message.candidate_id, func.count(Message.id))
        .filter(Message.is_read == False)
        .filter(Message.is_deleted == False)
        .group_by(Message.candidate_id)
    )
    rows = result.all()

    summary = [
        {"candidate_id": candidate_id, "unread_count": count}
        for candidate_id, count in rows
    ]
    return summary
from ..models.system_event import SystemEvent

@router.get("/conversation/{candidate_id}/timeline", response_model=ConversationTimelineResponse)
async def get_conversation_timeline(
    candidate_id: int,
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, description="Skip N events"),
    limit: int = Query(50, description="Max events to return"),
):
    # Fetch emails
    result_emails = await db.execute(
        select(Message)
        .filter_by(candidate_id=candidate_id)
        .order_by(Message.created_at.asc())
    )
    emails = result_emails.scalars().all()

    # Normalize into a single timeline (messages only for now to fix validation)
    timeline = []

    for e in emails:
        timeline.append({
            "id": e.id,
            "type": "email",
            "direction": e.direction,
            "sender": e.sender,
            "receiver": e.receiver,
            "subject": e.subject,
            "body": e.body,
            "attachments": e.attachments if e.attachments else [],
            "is_read": e.is_read,
            "created_at": e.created_at,
        })

    # TODO: Add system events back with proper schema handling

    # Sort everything by date
    timeline.sort(key=lambda x: x["created_at"])

    # Pagination
    timeline = timeline[skip: skip + limit]

    return {"candidate_id": candidate_id, "timeline": timeline}
from ..models.system_event import SystemEvent
from ..schemas.email_schema import SystemEventCreate, SystemEventResponse

# -----------------
# Create System Event
# -----------------
@router.post("/system-event", response_model=SystemEventResponse)
async def create_system_event(req: SystemEventCreate, db: AsyncSession = Depends(get_db)):
    new_event = SystemEvent(
        candidate_id=req.candidate_id,
        event_type=req.event_type,
        description=req.description
    )
    db.add(new_event)
    await db.commit()
    await db.refresh(new_event)
    return new_event


# -----------------
# List System Events for Candidate
# -----------------
@router.get("/system-event/{candidate_id}", response_model=List[SystemEventResponse])
async def list_system_events(candidate_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(SystemEvent).filter_by(candidate_id=candidate_id).order_by(SystemEvent.created_at.asc())
    )
    events = result.scalars().all()
    return events
@router.get("/conversation/{candidate_id}/timeline-grouped", response_model=ConversationTimelineGroupedResponse)
async def get_conversation_timeline_grouped(
    candidate_id: int,
    db: AsyncSession = Depends(get_db),
    skip: int = Query(0, description="Skip N events"),
    limit: int = Query(50, description="Max events to return"),
    only_unread: bool = Query(False, description="Show only unread messages"),
    only_today: bool = Query(False, description="Show only today's events"),
):
    from datetime import datetime, date

    # Fetch emails
    query_emails = select(Message).filter_by(candidate_id=candidate_id).filter(Message.is_deleted == False)
    if only_unread:
        query_emails = query_emails.filter(Message.is_read == False)
    if only_today:
        today_start = datetime.combine(date.today(), datetime.min.time())
        today_end = datetime.combine(date.today(), datetime.max.time())
        query_emails = query_emails.filter(Message.created_at.between(today_start, today_end))

    query_emails = query_emails.order_by(Message.created_at.asc())
    emails = (await db.execute(query_emails)).scalars().all()

    # Fetch system events
    query_events = select(SystemEvent).filter_by(candidate_id=candidate_id)
    if only_today:
        today_start = datetime.combine(date.today(), datetime.min.time())
        today_end = datetime.combine(date.today(), datetime.max.time())
        query_events = query_events.filter(SystemEvent.created_at.between(today_start, today_end))

    query_events = query_events.order_by(SystemEvent.created_at.asc())
    events = (await db.execute(query_events)).scalars().all()

    # Merge into timeline
    timeline = []
    for e in emails:
        timeline.append({
            "id": e.id,
            "type": "email",
            "direction": e.direction,
            "sender": e.sender,
            "receiver": e.receiver,
            "subject": e.subject,
            "body": e.body,
            "attachments": e.attachments if e.attachments else [],
            "is_read": e.is_read,
            "created_at": e.created_at,
        })
    for ev in events:
        timeline.append({
            "id": ev.id,
            "type": "system",
            "event_type": ev.event_type,
            "description": ev.description,
            "created_at": ev.created_at,
        })

    # Sort, paginate, group by date
    timeline.sort(key=lambda x: x["created_at"])
    timeline = timeline[skip: skip + limit]

    grouped = {}
    for item in timeline:
        date_str = item["created_at"].strftime("%Y-%m-%d")
        if date_str not in grouped:
            grouped[date_str] = []
        grouped[date_str].append(item)

    timeline_grouped = [{"date": d, "items": grouped[d]} for d in sorted(grouped.keys())]

    return {"candidate_id": candidate_id, "timeline": timeline_grouped}
from ..models.candidate import Candidate
from sqlalchemy import func, desc



# Removed Jinja2Templates - all endpoints return JSON

@router.get("/health")
async def health_check():
    """Simple health check endpoint"""
    return {"status": "healthy", "service": "CRM Email API", "timestamp": datetime.now().isoformat()}

@router.get("/dashboard")
async def get_dashboard(db: AsyncSession = Depends(get_db)):
    # 1. Unread counts
    unread_result = await db.execute(
        select(Message.candidate_id, func.count(Message.id))
        .filter(Message.is_read == False)
        .filter(Message.is_deleted == False)
        .group_by(Message.candidate_id)
    )
    unread_map = {cid: count for cid, count in unread_result.all()}

    # 2. Last activity per candidate (latest email or system event)
    last_activity_query = """
    SELECT candidate_id, MAX(created_at) as last_activity
    FROM (
        SELECT candidate_id, created_at FROM messages
        UNION ALL
        SELECT candidate_id, created_at FROM system_events
    ) all_activities
    GROUP BY candidate_id
    """
    result = await db.execute(text(last_activity_query))
    activity_map = {row[0]: row[1] for row in result}

    # 3. Get candidates
    candidates = (await db.execute(select(Candidate))).scalars().all()

    # 4. Build dashboard items
    items = []
    for c in candidates:
        # last message preview
        last_msg = await db.execute(
            select(Message).filter(Message.is_deleted == False)
            .filter_by(candidate_id=c.id)
            .order_by(desc(Message.created_at))
            .limit(1)
        )
        last_message = last_msg.scalars().first()

        last_event = await db.execute(
            select(SystemEvent)
            .filter_by(candidate_id=c.id)
            .order_by(desc(SystemEvent.created_at))
            .limit(1)
        )
        last_event = last_event.scalars().first()

        preview = None
        last_activity_at = None
        if last_message and last_event:
            if last_message.created_at > last_event.created_at:
                preview = last_message.body[:80] if last_message.body else last_message.subject
                last_activity_at = last_message.created_at
            else:
                preview = last_event.description
                last_activity_at = last_event.created_at
        elif last_message:
            preview = last_message.body[:80] if last_message.body else last_message.subject
            last_activity_at = last_message.created_at
        elif last_event:
            preview = last_event.description
            last_activity_at = last_event.created_at

        items.append(CandidateDashboardItem(
            candidate_id=c.id,
            name=c.name,
            email=c.email,
            unread_count=unread_map.get(c.id, 0),
            last_message_preview=preview,
            last_activity_at=last_activity_at
        ))

    # Sort by most recent activity
    items.sort(key=lambda x: x.last_activity_at or datetime.min, reverse=True)

    # ✅ Return JSON (frontend fetch expects this)
    return {"items": items}

@router.post("/conversation/{candidate_id}/mark-read")
async def mark_read(candidate_id: int, db: AsyncSession = Depends(get_db)):
    await db.execute(
        update(Message)
        .where(Message.candidate_id == candidate_id, Message.is_read == False)
        .values(is_read=True)
    )
    await db.commit()
    return {"status": "ok"}


# -----------------
# NEW FEATURES
# -----------------

# 1. Inbound Email Handling
@router.post("/inbound")
async def receive_inbound_email(req: InboundEmailRequest, db: AsyncSession = Depends(get_db)):
    # Find candidate by sender email
    candidate_id = await get_candidate_id_by_email(db, req.sender)
    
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


# 2. Message Deletion (Soft Delete)
@router.delete("/message/{message_id}")
async def delete_message(message_id: int, db: AsyncSession = Depends(get_db)):
    """
    Soft delete a message by setting is_deleted=true instead of removing from database
    
    Args:
        message_id: The ID of the message to delete
        
    Returns:
        JSON with success status and deleted message ID
    """
    try:
        # Check if user is authenticated (simplified check without Graph token)
        result = await db.execute(select(User).limit(1))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=401, detail="No recruiter logged in")
        
        # Check if message exists and is not already deleted
        existing_check = await db.execute(
            select(Message).filter(Message.id == message_id).filter(Message.is_deleted == False)
        )
        message = existing_check.scalars().first()
        
        if not message:
            raise HTTPException(status_code=404, detail="Message not found")
        
        # Soft delete by setting is_deleted=true
        update_stmt = (
            update(Message)
            .where(Message.id == message_id)
            .values(is_deleted=True)
        )
        
        await db.execute(update_stmt)
        await db.commit()
        
        return {
            "success": True,
            "deleted_id": message_id
        }
        
    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Database error: {str(e)}")


# 3. Message Archiving
@router.post("/message/{message_id}/archive")
async def archive_message(message_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(Message).filter_by(id=message_id))
    message = result.scalars().first()
    
    if not message:
        raise HTTPException(status_code=404, detail="Message not found")
    
    await db.execute(
        update(Message)
        .where(Message.id == message_id)
        .values(is_archived=True)
    )
    await db.commit()
    
    return {"status": "archived", "message_id": message_id}


# 4. Search Messages
@router.get("/search", response_model=List[MessageSearchResponse])
async def search_messages(q: str = Query(..., description="Search query"), db: AsyncSession = Depends(get_db)):
    if not q.strip():
        raise HTTPException(status_code=400, detail="Search query cannot be empty")
    
    # Search in subject and body fields
    search_term = f"%{q}%"
    result = await db.execute(
        select(Message)
        .filter(
            or_(
                Message.subject.ilike(search_term),
                Message.body.ilike(search_term)
            )
        )
        .order_by(desc(Message.created_at))
    )
    messages = result.scalars().all()
    
    return messages


# 5. Reply to Email
@router.post("/reply")
async def reply_to_email(
    candidate_id: int = Form(...),
    reply_to_message_id: int = Form(...),
    body: str = Form(...),
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """
    Reply to an email via Microsoft Graph API
    
    Args:
        candidate_id: Database ID of the candidate
        reply_to_message_id: Database message ID to reply to
        body: Reply email body
        attachments: Optional file attachments
        
    Returns:
        JSON response with reply status and details
    """
    try:
        # Check if user is authenticated
        result = await db.execute(select(User).limit(1))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=401, detail="No recruiter logged in")

        # Get valid access token
        try:
            access_token = await get_valid_token(user, db)
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

        # Find the original message in database
        original_msg_result = await db.execute(
            select(Message).filter(Message.id == reply_to_message_id).filter(Message.is_deleted == False)
        )
        original_message = original_msg_result.scalars().first()
        
        if not original_message:
            raise HTTPException(status_code=404, detail="Original message not found")
        
        # Validate that the message has a valid Graph ID for replying
        # Only messages with real Graph IDs (from sync) can be replied to
        if not original_message.graph_id or original_message.graph_id.startswith(("sent_", "reply_", "forward_", "template_sent_")):
            raise HTTPException(status_code=400, detail="Cannot reply to outbound or synthetic messages. Only inbound messages can be replied to.")

        # Get candidate info
        candidate_result = await db.execute(select(Candidate).filter(Candidate.id == candidate_id))
        candidate = candidate_result.scalars().first()
        
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")

        # Process attachments
        processed_attachments = []
        for attachment in attachments:
            if attachment.filename:
                content = await attachment.read()
                processed_attachments.append({
                    "name": attachment.filename,
                    "content": base64.b64encode(content).decode('utf-8'),
                    "contentType": attachment.content_type or "application/octet-stream"
                })

        # Reply via Graph API using the original message's graph_id
        graph_response = reply_to_email_via_graph(
            access_token=access_token,
            message_id=original_message.graph_id,
            body=body,
            attachments=processed_attachments
        )

        # Create reply message record in database
        graph_id = ""
        status = "failed"
        if graph_response.get("success"):
            graph_id = f"reply_{datetime.now().isoformat()}"
            status = "sent"

        new_reply = Message(
            candidate_id=candidate_id,
            sender=user.email,
            receiver=candidate.email,
            subject=f"Re: {original_message.subject}",
            body=body,
            graph_id=graph_id,
            direction=MessageDirection.OUTBOUND,
            is_read=True,  # Outbound messages are considered read
        )
        db.add(new_reply)
        await db.commit()

        # Return comprehensive response
        return {
            "success": graph_response.get("success", False),
            "action": "reply",
            "recipient": candidate.email,
            "original_subject": original_message.subject,
            "message_id": new_reply.id,
            "graph_response": graph_response
        }

    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Reply failed: {str(e)}")


# 6. Forward Email
@router.post("/forward")
async def forward_email(
    candidate_id: int = Form(...),
    forward_message_id: int = Form(...),
    to: str = Form(...),  # Comma-separated emails
    body: str = Form(default=""),
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """
    Forward an email via Microsoft Graph API
    
    Args:
        candidate_id: Database ID of the candidate
        forward_message_id: Database message ID to forward
        to: Comma-separated list of recipient email addresses
        body: Optional additional message body
        attachments: Optional file attachments
        
    Returns:
        JSON response with forward status and details
    """
    try:
        # Check if user is authenticated
        result = await db.execute(select(User).limit(1))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=401, detail="No recruiter logged in")

        # Get valid access token
        try:
            access_token = await get_valid_token(user, db)
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

        # Find the original message in database
        original_msg_result = await db.execute(
            select(Message).filter(Message.id == forward_message_id).filter(Message.is_deleted == False)
        )
        original_message = original_msg_result.scalars().first()
        
        if not original_message:
            raise HTTPException(status_code=404, detail="Original message not found")
        
        # Validate that the message has a valid Graph ID for forwarding
        # Only messages with real Graph IDs (from sync) can be forwarded
        if not original_message.graph_id or original_message.graph_id.startswith(("sent_", "reply_", "forward_", "template_sent_")):
            raise HTTPException(status_code=400, detail="Cannot forward outbound or synthetic messages. Only inbound messages can be forwarded.")

        # Parse recipient emails
        recipients = [email.strip() for email in to.split(",") if email.strip()]
        if not recipients:
            raise HTTPException(status_code=400, detail="At least one recipient email is required")

        # Process attachments
        processed_attachments = []
        for attachment in attachments:
            if attachment.filename:
                content = await attachment.read()
                processed_attachments.append({
                    "name": attachment.filename,
                    "content": base64.b64encode(content).decode('utf-8'),
                    "contentType": attachment.content_type or "application/octet-stream"
                })

        # Forward via Graph API using the original message's graph_id
        graph_response = forward_email_via_graph(
            access_token=access_token,
            message_id=original_message.graph_id,
            to_recipients=recipients,
            body=body,
            attachments=processed_attachments
        )

        # Create forward message record in database for each recipient
        graph_id = ""
        status = "failed"
        if graph_response.get("success"):
            graph_id = f"forward_{datetime.now().isoformat()}"
            status = "sent"

        message_ids = []
        for recipient in recipients:
            new_forward = Message(
                candidate_id=candidate_id,
                sender=user.email,
                receiver=recipient,
                subject=f"Fwd: {original_message.subject}",
                body=body,
                graph_id=graph_id,
                direction=MessageDirection.OUTBOUND,
                is_read=True,  # Outbound messages are considered read
            )
            db.add(new_forward)
            await db.flush()  # Flush to get the ID
            message_ids.append(new_forward.id)

        await db.commit()

        # Return comprehensive response
        return {
            "success": graph_response.get("success", False),
            "action": "forward",
            "recipient": ", ".join(recipients),
            "original_subject": original_message.subject,
            "message_id": message_ids[0] if message_ids else None,  # Return first message ID
            "graph_response": graph_response
        }

    except HTTPException:
        raise
    except Exception as e:
        await db.rollback()
        raise HTTPException(status_code=500, detail=f"Forward failed: {str(e)}")


# 7. Email Templates - List Templates
@router.get("/templates", response_model=List[EmailTemplateResponse])
async def list_templates(db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EmailTemplate).order_by(EmailTemplate.name))
    templates = result.scalars().all()
    return templates


# 6. Email Templates - Create Template
@router.post("/templates", response_model=EmailTemplateResponse)
async def create_template(req: EmailTemplateCreate, db: AsyncSession = Depends(get_db)):
    new_template = EmailTemplate(
        name=req.name,
        subject=req.subject,
        body=req.body
    )
    db.add(new_template)
    await db.commit()
    await db.refresh(new_template)
    
    return new_template


# 7. Email Templates - Update Template
@router.put("/templates/{template_id}", response_model=EmailTemplateResponse)
async def update_template(template_id: int, req: EmailTemplateUpdate, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EmailTemplate).filter_by(id=template_id))
    template = result.scalars().first()
    
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    
    # Update only provided fields
    update_data = {}
    if req.name is not None:
        update_data["name"] = req.name
    if req.subject is not None:
        update_data["subject"] = req.subject
    if req.body is not None:
        update_data["body"] = req.body
    
    if update_data:
        await db.execute(
            update(EmailTemplate)
            .where(EmailTemplate.id == template_id)
            .values(**update_data)
        )
        await db.commit()
        await db.refresh(template)
    
    return template


# 8. Email Templates - Delete Template
@router.delete("/templates/{template_id}")
async def delete_template(template_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(EmailTemplate).filter_by(id=template_id))
    template = result.scalars().first()
    
    if not template:
        raise HTTPException(status_code=404, detail="Template not found")
    
    await db.execute(delete(EmailTemplate).where(EmailTemplate.id == template_id))
    await db.commit()
    
    return {"status": "deleted", "template_id": template_id}


# -----------------
# Scheduled Email Endpoints
# -----------------

@router.post("/schedule")
async def schedule_email(
    candidate_id: int = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
    scheduled_for: str = Form(...),  # ISO 8601 datetime string
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """Schedule an email to be sent later"""
    
    try:
        # Parse scheduled_for datetime and ensure timezone awareness
        scheduled_datetime = datetime.fromisoformat(scheduled_for.replace('Z', '+00:00'))
        
        # Convert to UTC timezone-naive for database storage
        if scheduled_datetime.tzinfo is not None:
            scheduled_datetime = scheduled_datetime.utctimetuple()
            scheduled_datetime = datetime(*scheduled_datetime[:6])
        
        # Validate that scheduled time is in the future
        if scheduled_datetime <= datetime.utcnow():
            raise HTTPException(status_code=400, detail="Scheduled time must be in the future")
        
        # Get candidate
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Get authenticated user
        result = await db.execute(select(User).limit(1))
        user = result.scalars().first()
        if not user:
            raise HTTPException(status_code=401, detail="No recruiter logged in")
        
        # Process attachments
        attachment_data = []
        for attachment in attachments:
            if attachment.filename:
                content = await attachment.read()
                attachment_data.append({
                    "id": attachment.filename,
                    "name": attachment.filename,
                    "contentType": attachment.content_type or "application/octet-stream",
                    "size": len(content),
                    "contentBytes": base64.b64encode(content).decode()
                })
        
        # Create scheduled message in database
        new_message = Message(
            candidate_id=candidate_id,
            sender=user.email,
            receiver=candidate.email,
            subject=subject,
            body=body,
            direction=MessageDirection.OUTBOUND,
            attachments=attachment_data if attachment_data else None,
            status=MessageStatus.scheduled,
            scheduled_for=scheduled_datetime,
            is_read=True  # Scheduled messages are considered "read" by sender
        )
        
        db.add(new_message)
        await db.commit()
        await db.refresh(new_message)
        
        return {
            "success": True,
            "action": "schedule",
            "message_id": new_message.id,
            "scheduled_for": scheduled_datetime.isoformat(),
            "candidate_email": candidate.email,
            "subject": subject
        }
        
    except ValueError as e:
        raise HTTPException(status_code=400, detail=f"Invalid datetime format: {str(e)}")
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to schedule email: {str(e)}")


@router.get("/schedule/list/{candidate_id}")
async def list_scheduled_emails(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """List all scheduled emails for a candidate"""
    
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Get scheduled messages for this candidate
        result = await db.execute(
            select(Message).filter(
                Message.candidate_id == candidate_id,
                Message.status == MessageStatus.scheduled,
                Message.is_deleted == False
            ).order_by(Message.scheduled_for.asc())
        )
        scheduled_messages = result.scalars().all()
        
        # Format response
        scheduled_list = []
        for msg in scheduled_messages:
            scheduled_list.append({
                "id": msg.id,
                "subject": msg.subject,
                "body": msg.body[:200] + "..." if len(msg.body or "") > 200 else msg.body,  # Preview
                "scheduled_for": msg.scheduled_for.isoformat() if msg.scheduled_for else None,
                "status": msg.status.value,
                "created_at": msg.created_at.isoformat(),
                "attachments_count": len(msg.attachments or [])
            })
        
        return {
            "success": True,
            "action": "list",
            "candidate_id": candidate_id,
            "candidate_email": candidate.email,
            "scheduled_emails": scheduled_list,
            "count": len(scheduled_list)
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to list scheduled emails: {str(e)}")


@router.delete("/schedule/{message_id}")
async def cancel_scheduled_email(message_id: int, db: AsyncSession = Depends(get_db)):
    """Cancel a scheduled email"""
    
    try:
        # Get the scheduled message
        result = await db.execute(
            select(Message).filter(
                Message.id == message_id,
                Message.status == MessageStatus.scheduled,
                Message.is_deleted == False
            )
        )
        message = result.scalars().first()
        
        if not message:
            raise HTTPException(status_code=404, detail="Scheduled message not found or already sent")
        
        # Mark as deleted (soft delete)
        await db.execute(
            update(Message)
            .where(Message.id == message_id)
            .values(is_deleted=True)
        )
        await db.commit()
        
        return {
            "success": True,
            "action": "cancel",
            "message_id": message_id,
            "subject": message.subject,
            "scheduled_for": message.scheduled_for.isoformat() if message.scheduled_for else None
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to cancel scheduled email: {str(e)}")


# -----------------
# AI-Powered Features
# -----------------

@router.get("/conversation/{candidate_id}/summary")
async def get_conversation_summary(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Generate AI summary of all conversation activity for a candidate.
    
    Fetches all messages + system events for the candidate, concatenates them 
    into plain text with timestamps, and calls gpt-5 via OpenAI API to generate
    a professional summary.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Initialize AI service and generate summary
        ai_service = AIService()
        summary = await ai_service.get_conversation_summary(db, candidate_id)
        
        return {
            "success": True,
            "candidate_id": candidate_id,
            "candidate_name": candidate.name,
            "candidate_email": candidate.email,
            "summary": summary,
            "generated_at": datetime.now().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate conversation summary: {str(e)}")


@router.post("/conversation/{candidate_id}/suggest-reply")
async def get_suggested_replies(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Generate AI-suggested professional replies based on the latest inbound message.
    
    Fetches the latest inbound message from the candidate and sends it to OpenAI 
    with context to generate 2-3 professional reply suggestions suitable for 
    recruitment communication.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Initialize AI service and generate reply suggestions
        ai_service = AIService()
        suggestions = await ai_service.get_suggested_replies(db, candidate_id)
        
        return {
            "success": True,
            "candidate_id": candidate_id,
            "candidate_name": candidate.name,
            "candidate_email": candidate.email,
            "suggested_replies": suggestions,
            "count": len(suggestions),
            "generated_at": datetime.now().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to generate reply suggestions: {str(e)}")


@router.get("/conversation/{candidate_id}/analyze")
async def analyze_conversation(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Analyze conversation sentiment and engagement patterns for a candidate.
    
    Uses AI to analyze the overall sentiment, engagement level, responsiveness,
    and communication patterns of the conversation thread.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")
        
        # Initialize AI service and analyze conversation
        ai_service = AIService()
        analysis = await ai_service.analyze_conversation_sentiment(db, candidate_id)
        
        if "error" in analysis:
            raise HTTPException(status_code=400, detail=analysis["error"])
        
        return {
            "success": True,
            "candidate_id": candidate_id,
            "candidate_name": candidate.name,
            "candidate_email": candidate.email,
            "sentiment_analysis": analysis,
            "analyzed_at": datetime.now().isoformat()
        }
        
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"Failed to analyze conversation: {str(e)}")


# AI-Powered Endpoints
# the newest OpenAI model is "gpt-5" which was released August 7, 2025.
# do not change this unless explicitly requested by the user

@router.get("/ai/summarize/{candidate_id}")
async def ai_summarize_conversation(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Generate a 2-3 paragraph AI summary of all conversation activity for a candidate.
    
    Fetches all messages and system events for the candidate and uses GPT-5 
    to produce a concise summary of the conversation thread.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            return {
                "success": False,
                "error": "Candidate not found"
            }
        
        # Get all messages for this candidate
        messages_stmt = select(Message).where(
            Message.candidate_id == candidate_id
        ).order_by(Message.created_at.asc())
        messages_result = await db.execute(messages_stmt)
        messages = messages_result.scalars().all()
        
        # Get all system events for this candidate  
        from ..models.system_event import SystemEvent
        events_stmt = select(SystemEvent).where(
            SystemEvent.candidate_id == candidate_id
        ).order_by(SystemEvent.created_at.asc())
        events_result = await db.execute(events_stmt)
        events = events_result.scalars().all()
        
        if not messages and not events:
            return {
                "candidate_id": candidate_id,
                "summary": "No conversation activity found for this candidate. The conversation thread is empty."
            }
        
        # Build conversation timeline text
        timeline_text = f"Conversation with {candidate.name} ({candidate.email}):\n\n"
        
        # Combine messages and events by timestamp
        all_items = []
        
        for msg in messages:
            body_content = msg.body[:400] if msg.body else ""
            attachments_count = len(msg.attachments) if msg.attachments else 0
            all_items.append({
                'timestamp': msg.created_at,
                'type': 'email',
                'direction': msg.direction,
                'subject': msg.subject,
                'body': body_content,
                'attachments': attachments_count
            })
        
        for event in events:
            all_items.append({
                'timestamp': event.created_at,
                'type': 'system_event',
                'event_type': event.event_type,
                'description': event.description
            })
        
        # Sort by timestamp
        all_items.sort(key=lambda x: x['timestamp'])
        
        # Build text for AI analysis
        for item in all_items:
            timestamp_str = item['timestamp'].strftime("%Y-%m-%d %H:%M")
            
            if item['type'] == 'email':
                direction = "➡️ Outbound" if item['direction'] == MessageDirection.OUTBOUND else "⬅️ Inbound"
                attachments_info = f" (📎 {item['attachments']} attachments)" if item['attachments'] > 0 else ""
                timeline_text += f"[{timestamp_str}] {direction} Email: {item['subject']}\n"
                if item['body'] and len(item['body']) > 0:
                    timeline_text += f"Content: {item['body'][:300]}...\n"
                timeline_text += f"{attachments_info}\n\n"
            else:
                timeline_text += f"[{timestamp_str}] ⚡ System Event ({item['event_type']}): {item['description']}\n\n"
        
        # Call OpenAI for summarization
        from openai import AsyncOpenAI
        import os
        
        openai_client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        
        response = await openai_client.chat.completions.create(
            model="gpt-5",
            messages=[
                {
                    "role": "system",
                    "content": "You are an expert at summarizing recruitment conversations. "
                             "Create a concise 2-3 paragraph summary that covers the key events, "
                             "communication patterns, and overall progress. Focus on important "
                             "actions, responses, candidate engagement, and any notable developments. "
                             "Write in a professional, informative tone suitable for a recruiter."
                },
                {
                    "role": "user", 
                    "content": f"Please summarize this recruitment conversation timeline:\n\n{timeline_text}"
                }
            ]
        )
        
        summary = response.choices[0].message.content or "Unable to generate summary."
        
        return {
            "candidate_id": candidate_id,
            "summary": summary
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": f"Failed to generate summary: {str(e)}"
        }


@router.get("/ai/suggest-reply/{candidate_id}")
async def ai_suggest_reply(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Generate a professional AI-suggested reply based on the latest inbound messages.
    
    Fetches the most recent inbound messages from the candidate and uses GPT-5
    to generate an appropriate professional response.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            return {
                "success": False,
                "error": "Candidate not found"
            }
        
        # Get the latest inbound messages for context
        latest_messages_stmt = select(Message).where(
            and_(
                Message.candidate_id == candidate_id,
                Message.direction == MessageDirection.INBOUND
            )
        ).order_by(Message.created_at.desc()).limit(3)
        
        latest_messages_result = await db.execute(latest_messages_stmt)
        latest_messages = list(latest_messages_result.scalars().all())
        
        if not latest_messages:
            return {
                "candidate_id": candidate_id,
                "suggested_reply": "No recent inbound messages found to respond to. Consider reaching out to the candidate to restart the conversation."
            }
        
        # Get some recent conversation context (last 5 messages total)
        context_stmt = select(Message).where(
            Message.candidate_id == candidate_id
        ).order_by(Message.created_at.desc()).limit(5)
        
        context_result = await db.execute(context_stmt)
        context_messages = list(context_result.scalars().all())
        context_messages.reverse()  # Chronological order
        
        # Build context for AI
        context_text = f"Conversation with {candidate.name} ({candidate.email}):\n\n"
        
        for msg in context_messages:
            direction = "Recruiter" if msg.direction == MessageDirection.OUTBOUND else "Candidate"
            context_text += f"{direction}: {msg.subject}\n"
            body_content = getattr(msg, 'body', None)
            if body_content and len(body_content) > 0:
                context_text += f"{body_content[:300]}\n\n"
        
        # Use the latest inbound message as the primary message to respond to
        latest_message = latest_messages[0]
        
        # Call OpenAI for reply suggestion
        from openai import AsyncOpenAI
        import os
        
        openai_client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        
        response = await openai_client.chat.completions.create(
            model="gpt-5",
            messages=[
                {
                    "role": "system",
                    "content": "You are an assistant that drafts professional recruiter email replies. "
                             "Generate a single, well-crafted professional response that is helpful, "
                             "appropriate for recruitment communication, and addresses the candidate's "
                             "latest message. Keep it concise but thorough, and maintain a warm "
                             "professional tone."
                },
                {
                    "role": "user",
                    "content": f"Based on this recruitment conversation context, write a professional "
                             f"reply to the candidate's latest message:\n\n{context_text}\n\n"
                             f"Latest message to respond to:\n"
                             f"Subject: {latest_message.subject}\n"
                             f"Content: {latest_message.body or 'No content'}"
                }
            ]
        )
        
        suggested_reply = response.choices[0].message.content or "Unable to generate a suggested reply."
        
        return {
            "candidate_id": candidate_id,
            "suggested_reply": suggested_reply
        }
        
    except Exception as e:
        return {
            "success": False,
            "error": f"Failed to generate reply suggestion: {str(e)}"
        }


@router.get("/ai/analyze/{candidate_id}")
async def ai_analyze_sentiment(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Analyze sentiment and emotions in recent inbound emails from the candidate.
    
    Uses GPT-5 to analyze the candidate's recent communications and provide
    insights on sentiment, emotions, and actionable recommendations.
    """
    try:
        # Verify candidate exists
        result = await db.execute(select(Candidate).filter_by(id=candidate_id))
        candidate = result.scalars().first()
        if not candidate:
            return {
                "success": False,
                "error": "Candidate not found"
            }
        
        # Get recent inbound messages for sentiment analysis
        inbound_messages_stmt = select(Message).where(
            and_(
                Message.candidate_id == candidate_id,
                Message.direction == MessageDirection.INBOUND
            )
        ).order_by(Message.created_at.desc()).limit(5)
        
        inbound_messages_result = await db.execute(inbound_messages_stmt)
        inbound_messages = list(inbound_messages_result.scalars().all())
        
        if not inbound_messages:
            return {
                "candidate_id": candidate_id,
                "sentiment": "Neutral",
                "emotions": [],
                "insights": "No recent inbound messages available for sentiment analysis. Consider reaching out to the candidate."
            }
        
        # Build message content for analysis
        messages_text = f"Recent messages from {candidate.name} ({candidate.email}):\n\n"
        
        for msg in reversed(inbound_messages):  # Chronological order
            timestamp_str = msg.created_at.strftime("%Y-%m-%d %H:%M")
            messages_text += f"[{timestamp_str}] Subject: {msg.subject}\n"
            body_content = getattr(msg, 'body', None)
            if body_content and len(body_content) > 0:
                messages_text += f"Content: {body_content[:500]}\n\n"
        
        # Call OpenAI for sentiment analysis
        from openai import AsyncOpenAI
        import os
        import json
        
        openai_client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        
        response = await openai_client.chat.completions.create(
            model="gpt-5",
            messages=[
                {
                    "role": "system",
                    "content": "You are an expert at analyzing sentiment and emotions in recruitment "
                             "communications. Analyze the candidate's messages and provide insights. "
                             "Respond with JSON in this exact format: "
                             "{"
                             "'sentiment': 'Positive/Neutral/Negative', "
                             "'emotions': ['emotion1', 'emotion2', 'emotion3'], "
                             "'insights': 'detailed actionable insights for the recruiter'"
                             "}"
                },
                {
                    "role": "user",
                    "content": f"Analyze the sentiment and emotions in these candidate messages "
                             f"from a recruitment context:\n\n{messages_text}"
                }
            ],
            response_format={"type": "json_object"}
        )
        
        content = response.choices[0].message.content
        if not content:
            return {
                "success": False,
                "error": "Unable to analyze sentiment - no response from AI"
            }
            
        try:
            analysis_result = json.loads(content)
            
            return {
                "candidate_id": candidate_id,
                "sentiment": analysis_result.get('sentiment', 'Neutral'),
                "emotions": analysis_result.get('emotions', []),
                "insights": analysis_result.get('insights', 'No specific insights available.')
            }
            
        except json.JSONDecodeError as e:
            return {
                "success": False,
                "error": f"Invalid response format from AI: {str(e)}"
            }
        
    except Exception as e:
        return {
            "success": False,
            "error": f"Failed to analyze sentiment: {str(e)}"
        }
