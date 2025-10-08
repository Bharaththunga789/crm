"""
Dashboard Service - Business logic for dashboard operations
"""
from typing import List, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import func, desc, text
from datetime import datetime

from ..models.candidate import Candidate
from ..models.message import Message, MessageDirection
from ..models.system_event import SystemEvent
from ..schemas.email_schema import CandidateDashboardItem


class DashboardService:
    """Service for handling dashboard operations"""
    
    @staticmethod
    async def get_dashboard_data(db: AsyncSession) -> Dict[str, List[CandidateDashboardItem]]:
        """Get aggregated dashboard data for all candidates"""
        
        # 1. Get unread counts per candidate
        unread_result = await db.execute(
            select(Message.candidate_id, func.count(Message.id))
            .filter(Message.is_read == False)
            .filter(Message.is_deleted == False)
            .group_by(Message.candidate_id)
        )
        unread_map = {cid: count for cid, count in unread_result.all()}

        # 2. Get last activity per candidate (latest email or system event)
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

        # 3. Get all candidates
        candidates = (await db.execute(select(Candidate))).scalars().all()

        # 4. Build dashboard items
        items = []
        for c in candidates:
            # Get last message preview
            last_msg = await db.execute(
                select(Message).filter(Message.is_deleted == False)
                .filter_by(candidate_id=c.id)
                .order_by(desc(Message.created_at))
                .limit(1)
            )
            last_message = last_msg.scalars().first()

            # Get last system event
            last_event = await db.execute(
                select(SystemEvent)
                .filter_by(candidate_id=c.id)
                .order_by(desc(SystemEvent.created_at))
                .limit(1)
            )
            last_event = last_event.scalars().first()

            # Determine preview and last activity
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

        return {"items": items}
    
    @staticmethod
    async def debug_dashboard(db: AsyncSession) -> Dict[str, Any]:
        """Debug endpoint to check candidate data"""
        result = await db.execute(select(Candidate))
        candidates = result.scalars().all()
        return {
            "candidate_count": len(candidates),
            "candidates": [
                {"id": c.id, "name": c.name, "email": c.email} 
                for c in candidates
            ]
        }