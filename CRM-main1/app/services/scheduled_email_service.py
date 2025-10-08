import logging
from datetime import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from sqlalchemy import update
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.interval import IntervalTrigger

from ..models.message import Message, MessageStatus
from ..models.user import User
from ..models.candidate import Candidate
from ..services.graph_service import send_email_via_graph
from ..services.token_service import get_valid_token

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

class ScheduledEmailService:
    @staticmethod
    async def process_scheduled_emails():
        """Check for and send scheduled emails that are due"""
        try:
            from ..database import async_session_maker
            async with async_session_maker() as db:
                now = datetime.utcnow()

                result = await db.execute(
                    select(Message).filter(
                        Message.status == MessageStatus.scheduled,
                        Message.scheduled_for <= now,
                        Message.is_deleted == False
                    )
                )
                due_messages = result.scalars().all()

                if not due_messages:
                    logger.debug("No scheduled emails due for sending")
                    return

                logger.info(f"Found {len(due_messages)} scheduled emails to send")

                for message in due_messages:
                    await ScheduledEmailService._send_scheduled_message(db, message)

                await db.commit()

        except Exception as e:
            logger.error(f"Error processing scheduled emails: {str(e)}")

    @staticmethod
    async def _send_scheduled_message(db: AsyncSession, message: Message):
        """Send a single scheduled message"""
        try:
            # Get authenticated user
            result = await db.execute(select(User).limit(1))
            user = result.scalars().first()
            if not user:
                logger.error(f"No user found to send scheduled message {message.id}")
                await ScheduledEmailService._mark_message_failed(db, message.id, "No authenticated user")
                return

            # Get candidate
            result = await db.execute(select(Candidate).filter_by(id=message.candidate_id))
            candidate = result.scalars().first()
            if not candidate:
                logger.error(f"Candidate {message.candidate_id} not found for message {message.id}")
                await ScheduledEmailService._mark_message_failed(db, message.id, "Candidate not found")
                return

            # Get valid access token
            try:
                access_token = await get_valid_token(user, db)
            except Exception as e:
                logger.error(f"Failed to get access token for message {message.id}: {str(e)}")
                await ScheduledEmailService._mark_message_failed(db, message.id, f"Authentication failed: {str(e)}")
                return

            # Prepare attachments for Graph API
            attachments_for_graph = []
            if message.attachments:
                for attachment in message.attachments:
                    attachments_for_graph.append({
                        "name": attachment.get("name", "attachment"),
                        "contentType": attachment.get("contentType", "application/octet-stream"),
                        "contentBytes": attachment.get("contentBytes", "")
                    })

            # Send email via Graph API
            try:
                graph_response = await send_email_via_graph(
                    access_token=access_token,
                    candidate_email=candidate.email,
                    subject=message.subject,
                    body=message.body,
                    attachments=attachments_for_graph
                )

                await db.execute(
                    update(Message)
                    .where(Message.id == message.id)
                    .values(
                        status=MessageStatus.sent,
                        graph_id=graph_response.get("id") if isinstance(graph_response, dict) else None
                    )
                )

                logger.info(f"✅ Sent scheduled message {message.id} to {candidate.email}")

            except Exception as e:
                logger.error(f"❌ Failed to send scheduled message {message.id}: {str(e)}")
                await ScheduledEmailService._mark_message_failed(db, message.id, str(e))

        except Exception as e:
            logger.error(f"Error processing scheduled message {message.id}: {str(e)}")
            await ScheduledEmailService._mark_message_failed(db, message.id, str(e))

    @staticmethod
    async def _mark_message_failed(db: AsyncSession, message_id: int, error_reason: str):
        """Mark a message as failed"""
        try:
            await db.execute(
                update(Message)
                .where(Message.id == message_id)
                .values(status=MessageStatus.failed)
            )
            logger.error(f"⚠️ Marked message {message_id} as failed: {error_reason}")
        except Exception as e:
            logger.error(f"Failed to mark message {message_id} as failed: {str(e)}")


# ✅ Single global scheduler (no duplicates)
scheduler = AsyncIOScheduler()

def start_scheduler():
    """Start APScheduler safely (no overlaps, no piling up)."""
    scheduler.add_job(
        ScheduledEmailService.process_scheduled_emails,
        "interval",
        minutes=1,
        max_instances=1,   # prevent overlaps
        coalesce=True,     # merge missed runs
        misfire_grace_time=30  # allow late exec
    )
    scheduler.start()
    logger.info("📅 Scheduled email service started")
