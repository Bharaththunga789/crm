from pydantic import BaseModel
from datetime import datetime
from typing import List, Optional, Literal, Union, Dict, Any



# -----------------
# Email Send Request
# -----------------
class EmailSendRequest(BaseModel):
    recipient: str
    subject: str
    body: str


# -----------------
# Attachments
# -----------------
class AttachmentMeta(BaseModel):
    id: str
    name: str
    contentType: Optional[str] = None

class SendMessageRequest(BaseModel):
    recipient: str
    subject: str
    body: str
    attachments: Optional[List[int]] = [] # List of attachment IDs(dd)


# -----------------
# Conversation (flat messages only)
# -----------------
class ConversationMessage(BaseModel):
    id: int
    direction: str
    sender: str
    receiver: str
    subject: str
    body: Optional[str]
    created_at: datetime
    attachments: Optional[List[AttachmentMeta]] = None
    is_read: Optional[bool] = False

    class Config:
        from_attributes = True   # ✅ Pydantic v2


class ConversationResponse(BaseModel):
    candidate_id: int
    messages: List[ConversationMessage]


# -----------------
# System Events
# -----------------
class SystemEventCreate(BaseModel):
    candidate_id: int
    event_type: str
    description: str


class SystemEventResponse(BaseModel):
    id: int
    candidate_id: int
    event_type: str
    description: str
    created_at: datetime

    class Config:
        from_attributes = True


# -----------------
# Timeline (flat)
# -----------------
class ConversationTimelineResponse(BaseModel):
    candidate_id: int
    timeline: List[Union[ConversationMessage, SystemEventResponse]]


# -----------------
# Timeline (grouped by date)
# -----------------
class TimelineDay(BaseModel):
    date: str
    items: List[dict]   # each dict = email or system event


class ConversationTimelineGroupedResponse(BaseModel):
    candidate_id: int
    timeline: List[TimelineDay]


# -----------------
# Dashboard
# -----------------
class CandidateDashboardItem(BaseModel):
    candidate_id: int
    name: str
    email: str
    unread_count: int
    last_message_preview: Optional[str]
    last_activity_at: Optional[datetime]

    class Config:
        from_attributes = True


class CandidateDashboardResponse(BaseModel):
    items: List[CandidateDashboardItem]


# -----------------
# Inbound Email
# -----------------
class InboundEmailRequest(BaseModel):
    sender: str
    subject: str
    body: str
    attachments: Optional[List[AttachmentMeta]] = None


# -----------------
# Email Templates
# -----------------
class EmailTemplateCreate(BaseModel):
    name: str
    subject: str
    body: str


class EmailTemplateUpdate(BaseModel):
    name: Optional[str] = None
    subject: Optional[str] = None
    body: Optional[str] = None


class EmailTemplateResponse(BaseModel):
    id: int
    name: str
    subject: str
    body: str
    created_at: datetime

    class Config:
        from_attributes = True


# -----------------
# Message Search
# -----------------
class MessageSearchResponse(BaseModel):
    id: int
    candidate_id: Optional[int]
    direction: str
    sender: str
    receiver: str
    subject: Optional[str]
    body: Optional[str]
    created_at: datetime
    is_read: bool
    is_archived: bool

    class Config:
        from_attributes = True


class MessageCreate(BaseModel): #added
    direction: str
    sender: str
    receiver: str
    subject: str
    body: str
    attachments: Optional[List[Dict]] = None