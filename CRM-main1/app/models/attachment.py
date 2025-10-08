# from sqlalchemy import Column, Integer, String, ForeignKey, BigInteger
# from sqlalchemy.orm import relationship
# from ..database import Base


# class Attachment(Base):
#     __tablename__ = "attachments"

#     id = Column(Integer, primary_key=True, index=True)
#     message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"))
#     filename = Column(String, nullable=False)
#     content_type = Column(String)
#     size = Column(BigInteger)  # Size in bytes
#     graph_attachment_id = Column(String, nullable=True)  # Microsoft Graph attachment ID
#     storage_path = Column(String, nullable=True)  # Local/cloud storage path if downloaded

#     # Relationship
#     message = relationship("Message", back_populates="attachments")