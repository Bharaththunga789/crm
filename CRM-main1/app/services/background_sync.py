import asyncio
import logging
from datetime import datetime, timezone, timedelta
from typing import Optional, Dict, Any
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from ..models.user import User
from ..models.message import Message
from ..database import get_db
from ..services.token_service import get_valid_token
from ..services.graph_service import fetch_emails_from_graph, mark_email_as_read
from ..config import INBOX_SYNC_INTERVAL
from app.utils.email_cleaner import clean_email_body

# Background sync state tracking
class InboxSyncState:
    def __init__(self):
        self.last_sync: Optional[datetime] = None
        self.fetched_last: int = 0
        self.last_error: Optional[str] = None
        self.is_running: bool = False
        self.total_runs: int = 0
        self.successful_runs: int = 0
        self.consecutive_failures: int = 0
        self.is_disabled: bool = False
        self.disabled_until: Optional[datetime] = None
from datetime import datetime, timezone

def ensure_utc(dt: datetime) -> datetime:
    """Normalize any datetime to UTC and make it timezone-aware"""
    if dt is None:
        return datetime.now(timezone.utc)
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)

# Global state instance
sync_state = InboxSyncState()

logger = logging.getLogger(__name__)

async def perform_inbox_sync() -> Dict[str, Any]:
    """
    Perform inbox synchronization with Microsoft Graph API
    """
    if sync_state.is_running:
        logger.warning("Inbox sync already running, skipping this cycle")
        return {"skipped": True, "reason": "Already running"}
    
    sync_state.is_running = True
    sync_start = datetime.now(timezone.utc)

    try:
        from ..database import engine
        async with AsyncSession(engine) as db:
            # Get recruiter user
            result = await db.execute(select(User).limit(1))
            user = result.scalars().first()
            if not user:
                raise Exception("No recruiter user found for sync")

            # Get valid token
            try:
                access_token = await get_valid_token(user, db)
            except Exception as e:
                raise Exception(f"Authentication failed: {str(e)}")

            # Fetch emails from Graph
            graph_response = fetch_emails_from_graph(access_token, limit=50)
            if not graph_response.get("success"):
                raise Exception(f"Graph API failed: {graph_response.get('error')}")

            emails = graph_response.get("emails", [])
            saved_count = 0
            failed_mark_read = []

            for email_data in emails:
                try:
                    graph_id = email_data.get("graph_id", "")
                    existing_check = await db.execute(
                        select(Message).filter(Message.graph_id == graph_id)
                    )
                    if existing_check.scalars().first():
                        continue

                    # --- Candidate lookup ---
                    from ..models.candidate import Candidate
                    sender_email = email_data.get("sender", "").lower()
                    receiver_email = email_data.get("receiver", "").lower()

                    candidate_result = await db.execute(
                        select(Candidate).filter(
                            (Candidate.email.ilike(sender_email)) |
                            (Candidate.email.ilike(receiver_email))
                        )
                    )
                    candidate = candidate_result.scalars().first()

                    if not candidate:
                        logger.info(f"⏭️ Skipping non-candidate email: {sender_email} -> {receiver_email}")
                        continue

                    candidate_id = candidate.id

                    # --- Determine direction ---
                    from ..models.message import MessageDirection
                    if sender_email == user.email.lower():
                        msg_direction = MessageDirection.OUTBOUND
                        graph_timestamp = email_data.get("sent_at")
                    else:
                        msg_direction = MessageDirection.INBOUND
                        graph_timestamp = email_data.get("received_at")

                    # Fallback if Graph didn’t provide timestamp
                    if not graph_timestamp:
                        graph_timestamp = datetime.now(timezone.utc).isoformat()

                    # --- Clean body ---
                    raw_body = email_data.get("body", "")
                    cleaned_body = clean_email_body(raw_body, direction="inbound")

                    # --- Create message ---
                
                    new_message = Message(
                        candidate_id=candidate_id,
                        sender=email_data.get("sender", ""),
                        receiver=email_data.get("receiver", ""),
                        subject=email_data.get("subject", ""),
                        body=cleaned_body,
                        graph_id=graph_id,
                        direction=msg_direction,
                        is_read=False,
                        attachments=email_data.get("attachments", []),
                        created_at=ensure_utc(email_data.get("received_at"))  # ✅ normalize timestamp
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
                    logger.error(f"Error processing email {email_data.get('graph_id')}: {str(e)}")
                    continue

            sync_state.last_sync = sync_start
            sync_state.fetched_last = saved_count
            sync_state.last_error = None
            sync_state.total_runs += 1
            sync_state.successful_runs += 1
            sync_state.consecutive_failures = 0

            logger.info(f"✅ Sync complete: {saved_count} new candidate messages saved")
            return {"success": True, "saved": saved_count, "fetched": len(emails)}

    except Exception as e:
        sync_state.last_error = str(e)
        sync_state.total_runs += 1
        sync_state.consecutive_failures += 1
        logger.error(f"❌ Inbox sync failed: {str(e)}")
        return {"success": False, "error": str(e)}

    finally:
        sync_state.is_running = False


async def background_sync_loop():
    """Main background sync loop that runs continuously"""
    logger.info(f"Starting background inbox sync with {INBOX_SYNC_INTERVAL}s interval")
    
    while True:
        try:
            if sync_state.is_disabled and sync_state.disabled_until:
                if datetime.now(timezone.utc) < sync_state.disabled_until:
                    await asyncio.sleep(INBOX_SYNC_INTERVAL)
                    continue
                else:
                    sync_state.is_disabled = False
                    sync_state.disabled_until = None
                    logger.info("Re-enabling background sync after cooldown period")
            
            result = await perform_inbox_sync()
            
            if result.get("success"):
                logger.info(f"Sync cycle completed: saved {result.get('saved', 0)} emails")
            elif not result.get("skipped"):
                logger.error(f"Sync cycle failed: {result.get('error', 'Unknown error')}")
                
        except Exception as e:
            logger.error(f"Unexpected error in sync loop: {str(e)}")
            sync_state.last_error = str(e)
        
        await asyncio.sleep(INBOX_SYNC_INTERVAL)

def get_sync_status() -> Dict[str, Any]:
    """Get current sync status for health check endpoint"""
    return {
        "last_sync": sync_state.last_sync.isoformat() if sync_state.last_sync else None,
        "fetched_last": sync_state.fetched_last,
        "last_error": sync_state.last_error,
        "is_running": sync_state.is_running,
        "sync_interval_seconds": INBOX_SYNC_INTERVAL,
        "total_runs": sync_state.total_runs,
        "successful_runs": sync_state.successful_runs,
        "consecutive_failures": sync_state.consecutive_failures,
        "is_disabled": sync_state.is_disabled,
        "disabled_until": sync_state.disabled_until.isoformat() if sync_state.disabled_until else None
    }
