"""
Conversation Service - Business logic for conversation and message management
"""
from typing import Dict, Any, List, Optional
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update, func, desc, or_
from fastapi import HTTPException
from datetime import datetime
from ..models.message import Message
from ..models.system_event import SystemEvent
from ..schemas.email_schema import (
    ConversationResponse,
    ConversationMessage,
    SystemEventCreate,
    SystemEventResponse,
    MessageSearchResponse
)


class ConversationService:
    """Service for handling conversation and message operations"""

    @staticmethod
    async def get_conversation_messages(
        db: AsyncSession,
        candidate_id: int,
        skip: int = 0,
        limit: int = 20,
        q: Optional[str] = None,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
        direction: Optional[str] = None
    ) -> ConversationResponse:
        """Get paginated conversation messages with filtering"""

        # REMOVED: .options(selectinload(Message.attachments))
        query = (
            select(Message)
            .filter_by(candidate_id=candidate_id)
            .filter(Message.is_deleted == False)
        )

        # Apply filters
        if q:
            query = query.filter(
                or_(
                    Message.subject.ilike(f"%{q}%"),
                    Message.body.ilike(f"%{q}%")
                )
            )
        if start_date:
            query = query.filter(Message.created_at >= start_date)
        if end_date:
            query = query.filter(Message.created_at <= end_date)
        if direction:
            query = query.filter(Message.direction == direction)

        query = query.order_by(Message.created_at.asc()).offset(skip).limit(limit)
        result = await db.execute(query)
        messages = result.scalars().all()  # REMOVED: .unique()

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
                    # attachments is already a JSONB list in the database
                    attachments=m.attachments if m.attachments else []
                )
                for m in messages
            ]
        )

    @staticmethod
    async def mark_conversation_read(db: AsyncSession, candidate_id: int) -> Dict[str, Any]:
        """Mark all unread messages in a conversation as read"""
        stmt = (
            update(Message)
            .where(Message.candidate_id == candidate_id)
            .where(Message.is_read == False)
            .values(is_read=True)
        )
        result = await db.execute(stmt)
        await db.commit()
        return {"message": "Conversation marked as read", "updated_count": result.rowcount}

    @staticmethod
    async def mark_message_read(db: AsyncSession, message_id: int) -> Dict[str, str]:
        """Mark a specific message as read"""
        stmt = update(Message).where(Message.id == message_id).values(is_read=True)
        await db.execute(stmt)
        await db.commit()
        return {"message": "Message marked as read"}

    @staticmethod
    async def mark_message_unread(db: AsyncSession, message_id: int) -> Dict[str, str]:
        """Mark a specific message as unread"""
        stmt = update(Message).where(Message.id == message_id).values(is_read=False)
        await db.execute(stmt)
        await db.commit()
        return {"message": "Message marked as unread"}

    @staticmethod
    async def get_unread_count(db: AsyncSession, candidate_id: int) -> Dict[str, int]:
        """Get count of unread messages for a candidate"""
        query = select(func.count(Message.id)).where(
            Message.candidate_id == candidate_id,
            Message.is_read == False,
            Message.is_deleted == False
        )
        result = await db.execute(query)
        count = result.scalar()
        return {"candidate_id": candidate_id, "unread_count": count}

    @staticmethod
    async def get_unread_summary(db: AsyncSession) -> List[Dict[str, int]]:
        """Get summary of unread messages per candidate"""
        query = (
            select(Message.candidate_id, func.count(Message.id).label("unread_count"))
            .where(Message.is_read == False, Message.is_deleted == False)
            .group_by(Message.candidate_id)
        )
        result = await db.execute(query)
        return [{"candidate_id": row[0], "unread_count": row[1]} for row in result]

    @staticmethod
    async def soft_delete_message(db: AsyncSession, message_id: int) -> Dict[str, str]:
        """Soft delete a message"""
        stmt = update(Message).where(Message.id == message_id).values(is_deleted=True)
        await db.execute(stmt)
        await db.commit()
        return {"message": "Message deleted"}

    @staticmethod
    async def archive_message(db: AsyncSession, message_id: int) -> Dict[str, str]:
        """Archive a message"""
        stmt = update(Message).where(Message.id == message_id).values(is_archived=True)
        await db.execute(stmt)
        await db.commit()
        return {"message": "Message archived"}

    @staticmethod
    async def search_messages(
        db: AsyncSession, 
        q: str, 
        limit: int = 50
    ) -> List[MessageSearchResponse]:
        """Search messages by content"""
        query = (
            select(Message)
            .where(
                or_(
                    Message.subject.ilike(f"%{q}%"),
                    Message.body.ilike(f"%{q}%")
                ),
                Message.is_deleted == False
            )
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        result = await db.execute(query)
        messages = result.scalars().all()
        
        return [
            MessageSearchResponse(
                id=m.id,
                candidate_id=m.candidate_id,
                subject=m.subject,
                body=m.body[:200],  # Truncate body for search results
                created_at=m.created_at
            )
            for m in messages
        ]

    @staticmethod
    async def create_system_event(
        db: AsyncSession, 
        event_data: SystemEventCreate
    ) -> SystemEventResponse:
        """Create a new system event"""
        event = SystemEvent(**event_data.dict())
        db.add(event)
        await db.commit()
        await db.refresh(event)
        return SystemEventResponse.from_orm(event)

    @staticmethod
    async def get_system_events(
        db: AsyncSession, 
        candidate_id: int
    ) -> List[SystemEventResponse]:
        """Get all system events for a candidate"""
        query = (
            select(SystemEvent)
            .where(SystemEvent.candidate_id == candidate_id)
            .order_by(desc(SystemEvent.created_at))
        )
        result = await db.execute(query)
        events = result.scalars().all()
        return [SystemEventResponse.from_orm(e) for e in events]
       


