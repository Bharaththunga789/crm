"""
Email Sending Router - Endpoints for sending emails
"""
from fastapi import APIRouter, Depends, Form, File, UploadFile, HTTPException, Request
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List, Optional
import json

from ..database import get_db
from ..services.email_service import EmailService
from ..services.template_service import TemplateService


router = APIRouter()


@router.post("/send")
async def send_email(
    request: Request,
    db: AsyncSession = Depends(get_db),
    # Optional parameters for JSON requests
    recipient: Optional[str] = Form(None),
    subject: Optional[str] = Form(None),
    body: Optional[str] = Form(None),
    attachments: List[UploadFile] = File(default=[])
):
    """Send email via Microsoft Graph API with comprehensive support for JSON and FormData
    Supports both JSON (application/json) and multipart FormData (multipart/form-data)."""
    
    # Determine request type and extract data
    if request.headers.get("content-type", "").startswith("application/json"):
        try:
            # Handle JSON request
            request_body = await request.body()
            json_data = json.loads(request_body.decode('utf-8'))
            recipient_email = json_data.get("recipient")
            email_subject = json_data.get("subject")
            email_body = json_data.get("body")
            json_attachments = json_data.get("attachments", [])
            
            if not recipient_email or not email_subject or not email_body:
                raise HTTPException(status_code=400, detail="Missing required fields: recipient, subject, body")
        except Exception as e:
            raise HTTPException(status_code=400, detail="Invalid JSON request")
        
        # For JSON requests, use provided attachments metadata
        return await EmailService.send_email(
            db=db,
            recipient_email=recipient_email,
            subject=email_subject,
            body=email_body,
            graph_attachments=json_attachments
        )
    else:
        # Handle FormData request
        if not recipient or not subject or not body:
            raise HTTPException(status_code=400, detail="Missing required fields: recipient, subject, body")
        
        return await EmailService.send_email(
            db=db,
            recipient_email=recipient,
            subject=subject,
            body=body,
            attachments=attachments
        )


@router.post("/send-with-attachments")
async def send_with_attachments(
    recipient: str = Form(...),
    subject: str = Form(...),
    body: str = Form(...),
    attachments: List[UploadFile] = File(default=[]),
    db: AsyncSession = Depends(get_db)
):
    """Send email with file attachments via Microsoft Graph API"""
    return await EmailService.send_email(
        db=db,
        recipient_email=recipient,
        subject=subject,
        body=body,
        attachments=attachments
    )


@router.post("/send-from-template")
async def send_from_template(
    candidate_id: int, 
    template_id: int, 
    db: AsyncSession = Depends(get_db)
):
    """Send email from template via Microsoft Graph API"""
    
    # Get authenticated user
    user = await EmailService.get_authenticated_user(db)
    
    # Get valid access token
    from ..services.token_service import get_valid_token
    try:
        access_token = await get_valid_token(user, db)
    except Exception as e:
        raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

    # Get candidate
    from ..models.candidate import Candidate
    candidate = await db.get(Candidate, candidate_id)
    if not candidate:
        raise HTTPException(status_code=404, detail="Candidate not found")

    # Get template
    template = await TemplateService.get_template_by_id(db, template_id)

    # Send email using the email service
    return await EmailService.send_email(
        db=db,
        recipient_email=candidate.email,
        subject=template.subject,
        body=template.body,
        attachments=None
    )