from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from fastapi import UploadFile, HTTPException
import base64
import re #added 06/10
from sqlalchemy import or_ # added 06/10
from datetime import datetime

from app.utils.email_cleaner import clean_email_body
from ..models.user import User
from ..models.candidate import Candidate
from ..models.message import Message, MessageDirection, MessageStatus  # Import from models directly
from ..services.token_service import get_valid_token
from ..services.graph_service import send_email_via_graph
from ..services.attachment_service import AttachmentService


class EmailService:
    """Service for handling email operations"""

    @staticmethod
    # async def get_candidate_id_by_email(db: AsyncSession, email: str) -> Optional[int]:
    #     """Get candidate ID by email address"""
    #     result = await db.execute(select(Candidate).filter_by(email=email))
    #     candidate = result.scalars().first()
    #     return candidate.id if candidate else None
    async def get_candidate_id_by_email(db: AsyncSession, email: str) -> Optional[int]:
        """
        Robust candidate lookup by email.
        Tries:
          1) exact match (case-sensitive)
          2) case-insensitive match using ilike
          3) extract bare email via regex and match ilike
        Returns candidate.id or None if not found.
        """
        if not email:
            return None

        # Normalize whitespace
        email_str = email.strip()

        # 1) Exact match
        result = await db.execute(select(Candidate).filter_by(email=email_str))
        candidate = result.scalars().first()
        if candidate:
            return candidate.id

        # 2) Case-insensitive match (ilike)
        result = await db.execute(select(Candidate).filter(Candidate.email.ilike(email_str)))
        candidate = result.scalars().first()
        if candidate:
            return candidate.id

        # 3) Try to extract a plain email address from formats such as: 'Name <email@domain>'
        m = re.search(r'[\w\.-]+@[\w\.-]+\.\w+', email_str)
        if m:
            bare = m.group(0)
            result = await db.execute(select(Candidate).filter(Candidate.email.ilike(bare)))
            candidate = result.scalars().first()
            if candidate:
                return candidate.id

        # Not found
        return None

    @staticmethod
    async def get_authenticated_user(db: AsyncSession) -> User:
        """
        Get the most recently authenticated user
        Must have a valid access token
        """
        result = await db.execute(
            select(User)
            .where(User.access_token.isnot(None))
            .order_by(User.token_expires_at.desc())
        )
        user = result.scalars().first()

        if not user:
            raise HTTPException(status_code=401, detail="No authenticated recruiter found")

        return user

    @staticmethod
    async def prepare_attachments_for_graph(
        attachment_metadata: List[Dict[str, Any]], 
        message_id: int
    ) -> List[Dict[str, Any]]:
        """Prepare attachments for Microsoft Graph API (base64 encoded)"""
        graph_attachments = []
        for meta in attachment_metadata:
            file_path = AttachmentService.get_attachment_path(message_id, meta["id"])
            if file_path and file_path.exists():
                with open(file_path, "rb") as f:
                    file_content = f.read()
                    graph_attachments.append({
                        "name": meta["name"],
                        "contentBytes": base64.b64encode(file_content).decode("utf-8"),
                        "contentType": meta["content_type"],
                    })
        return graph_attachments

    @staticmethod
    async def send_email(
        db: AsyncSession,
        recipient_email: str,
        subject: str,
        body: str,
        attachments: Optional[List[UploadFile]] = None,
        graph_attachments: Optional[List[Dict[str, Any]]] = None,
    ) -> Dict[str, Any]:
        """
        Core email sending logic
        """
        # Get authenticated user
        user = await EmailService.get_authenticated_user(db)

        # Get valid access token
        try:
            access_token = await get_valid_token(user, db)
        except Exception as e:
            raise HTTPException(status_code=401, detail=f"Authentication failed: {str(e)}")

        # Get candidate
        candidate_id = await EmailService.get_candidate_id_by_email(db, recipient_email)
        if candidate_id is None: # added 06/10
            from fastapi import HTTPException # added 06/10
            raise HTTPException(status_code=404, detail=f"Candidate not found for email: {recipient_email}") # added 06/10


        # Create local DB record (start as draft)
        new_msg = Message(
            candidate_id=candidate_id,
            sender=user.email,
            receiver=recipient_email,
            subject=subject,
            body=clean_email_body(body, direction="outbound"),  # ✅ Cleaned body
            direction=MessageDirection.OUTBOUND,
            status=MessageStatus.draft,
        )
        db.add(new_msg)
        await db.flush()  # Assign ID

        # Handle attachments
        attachment_metadata = []
        if attachments and any(f.filename for f in attachments):
            try:
                attachment_metadata = await AttachmentService.save_multiple_attachments(
                    attachments, new_msg.id
                )
            except HTTPException as e:
                await db.rollback()
                raise e

        if attachment_metadata:
            new_msg.attachments = attachment_metadata

        if graph_attachments is None and attachment_metadata:
            graph_attachments = await EmailService.prepare_attachments_for_graph(
                attachment_metadata, new_msg.id
            )

        # Send email via Graph
        graph_response = send_email_via_graph(
            access_token=access_token,
            candidate_email=recipient_email,
            subject=subject,
            body=body,  # Graph still gets raw body (keeps HTML formatting intact)
            attachments=graph_attachments or [],
        )

        # Update status
        if graph_response.get("success"):
            new_msg.status = MessageStatus.sent
            new_msg.graph_id = f"sent_{datetime.now().isoformat()}"
        else:
            new_msg.status = MessageStatus.failed
            new_msg.graph_id = f"failed_{datetime.now().isoformat()}"

        await db.commit()

        return {
            "success": graph_response.get("success", False),
            "status": "sent" if graph_response.get("success") else "failed",
            "recipient": recipient_email,
            "subject": subject,
            "message_id": new_msg.id,
            "attachments_count": len(attachment_metadata),
            "graph_response": graph_response,
        }
