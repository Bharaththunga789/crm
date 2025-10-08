from enum import Enum
from sqlalchemy import Boolean, Column, Integer, String, DateTime, ForeignKey, Text, Enum as SQLEnum
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import relationship
from datetime import datetime
from ..database import Base


class MessageDirection(str, Enum):
    INBOUND = "inbound"
    OUTBOUND = "outbound"


class MessageStatus(str, Enum):
    draft = "draft"
    sent = "sent"
    failed = "failed"
    scheduled = "scheduled"


class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id"))
    sender = Column(String)
    receiver = Column(String)
    subject = Column(String)
    body = Column(Text)  # Changed to Text to match your DB
    direction = Column(SQLEnum(MessageDirection))
    status = Column(SQLEnum(MessageStatus))
    graph_id = Column(String, nullable=True)
    attachments = Column(JSONB, default=list)  # This is the JSON column from DB
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    is_read = Column(Boolean, default=False, nullable=False)
    is_deleted = Column(Boolean, default=False, nullable=False)
    is_archived = Column(Boolean, default=False, nullable=False)  # Added
    scheduled_for = Column(DateTime, nullable=True)  # Added

    # Relationships
    candidate = relationship("Candidate", back_populates="messages")

    # attachments = relationship("Attachment", back_populates="message", cascade="all, delete-orphan")