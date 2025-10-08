from sqlalchemy import Column, Integer, String, DateTime, ForeignKey
from datetime import datetime
from app.database import Base

class SystemEvent(Base):
    __tablename__ = "system_events"

    id = Column(Integer, primary_key=True, index=True)
    candidate_id = Column(Integer, ForeignKey("candidates.id"), nullable=False)
    event_type = Column(String, nullable=False)       # e.g. "interview", "status_update"
    description = Column(String, nullable=False)
    created_at = Column(DateTime, default=datetime.utcnow)
