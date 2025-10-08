from fastapi import APIRouter, Depends, Query
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession
from ..models.candidate import Candidate
from sqlalchemy import func, desc
from sqlalchemy.future import select
from sqlalchemy import text
from ..database import get_db
from ..models.user import User
from ..models.message import Message, MessageDirection
from ..models.candidate import Candidate
from ..models.template import EmailTemplate
from ..services.token_service import get_valid_token
from fastapi import Request
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse
from ..services.graph_service import (
    send_email,
    send_email_with_attachment,
    list_emails,
    list_attachments,
)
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
)
from datetime import datetime
from typing import Optional, List
router = APIRouter()


# -----------------
# Helper: Resolve Candidate by Email
# -----------------
async def get_candidate_id_by_email(db: AsyncSession, email: str):
    result = await db.execute(select(Candidate).filter_by(email=email))
    candidate = result.scalars().first()
    return candidate.id if candidate else None


# -----------------
# Send Email (simple)
# -----------------
@router.post("/send")
async def send(req: EmailSendRequest, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).limit(1))  # For now: first recruiter
    user = result.scalars().first()
    if not user:
        return {"error": "No recruiter logged in"}

    access_token = await get_valid_token(user, db)
    resp = send_email(access_token, req.recipient, req.subject, req.body)

    candidate_id = await get_candidate_id_by_email(db, req.recipient)

    new_msg = Message(
        candidate_id=candidate_id,
        sender=user.email,
        receiver=req.recipient,
        subject=req.subject,
        body=req.body,
        graph_id=resp.get("id", ""),
        direction=MessageDirection.OUTBOUND,
    )
    db.add(new_msg)
    await db.commit()

    return {"status": "sent", "graph_response": resp}


# -----------------
# Send From Template
# -----------------
@router.post("/send-from-template")
async def send_from_template(candidate_id: int, template_id: int, db: AsyncSession = Depends(get_db)):
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    if not user:
        return {"error": "No recruiter logged in"}

    access_token = await get_valid_token(user, db)

    candidate = await db.get(Candidate, candidate_id)
    if not candidate:
        return {"error": "Candidate not found"}

    template = await db.get(EmailTemplate, template_id)
    if not template:
        return {"error": "Template not found"}

    resp = send_email(access_token, candidate.email, template.subject, template.body)

    new_msg = Message(
        candidate_id=candidate.id,
        sender=user.email,
        receiver=candidate.email,
        subject=template.subject,
        body=template.body,
        graph_id=resp.get("id", ""),
        direction=MessageDirection.OUTBOUND,
    )
    db.add(new_msg)
    await db.commit()

    return {"status": "sent from template", "graph_response": resp}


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
    limit: int = Query(20, description="Number of messages to return"),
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
from fastapi.responses import JSONResponse

@router.get("/attachment/{message_id}/{attachment_id}")
async def download_attachment(message_id: str, attachment_id: str, db: AsyncSession = Depends(get_db)):
    # get recruiter
    result = await db.execute(select(User).limit(1))
    user = result.scalars().first()
    if not user:
        return {"error": "No recruiter logged in"}

    access_token = await get_valid_token(user, db)

    # fetch attachment metadata
    meta_url = f"https://graph.microsoft.com/v1.0/me/messages/{message_id}/attachments/{attachment_id}"
    headers = {"Authorization": f"Bearer {access_token}"}
    meta_resp = requests.get(meta_url, headers=headers).json()

    # fetch actual content
    content_url = f"https://graph.microsoft.com/v1.0/me/messages/{message_id}/attachments/{attachment_id}/$value"
    content_resp = requests.get(content_url, headers=headers)

    if content_resp.status_code != 200:
        return {"error": "Failed to fetch attachment"}

    # convert to base64
    content_base64 = base64.b64encode(content_resp.content).decode("utf-8")

    return JSONResponse({
        "filename": meta_resp.get("name", attachment_id),
        "contentType": meta_resp.get("contentType", "application/octet-stream"),
        "contentBase64": content_base64
    })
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
        select(Message).filter_by(candidate_id=candidate_id, is_read=False)
    )
    unread_messages = result.scalars().all()
    return {"candidate_id": candidate_id, "unread_count": len(unread_messages)}
from sqlalchemy import func

@router.get("/conversations/unread-summary")
async def get_unread_summary(db: AsyncSession = Depends(get_db)):
    result = await db.execute(
        select(Message.candidate_id, func.count(Message.id))
        .filter(Message.is_read == False)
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

    # Fetch system events
    result_events = await db.execute(
        select(SystemEvent)
        .filter_by(candidate_id=candidate_id)
        .order_by(SystemEvent.created_at.asc())
    )
    events = result_events.scalars().all()

    # Normalize into a single timeline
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
    query_emails = select(Message).filter_by(candidate_id=candidate_id)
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



templates = Jinja2Templates(directory="app/templates")

@router.get("/dashboard")
async def get_dashboard(db: AsyncSession = Depends(get_db)):
    # 1. Unread counts
    unread_result = await db.execute(
        select(Message.candidate_id, func.count(Message.id))
        .filter(Message.is_read == False)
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
            select(Message)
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
