import asyncio
from datetime import datetime

from app.database import async_session_maker, engine, Base
from app.models.candidate import Candidate
from app.models.message import Message, MessageDirection
from app.models.system_event import SystemEvent
from app.models.template import EmailTemplate
from app.models.user import User

async def seed():
    async with async_session_maker() as session:
        # Drop and recreate tables (optional – only for fresh dev start)
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

        # Add recruiter (User)
        recruiter = User(email="recruiter@example.com", name="Test Recruiter")
        session.add(recruiter)
        await session.flush()

        # Add Candidates
        candidate1 = Candidate(name="Alice Johnson", email="alice@example.com")
        candidate2 = Candidate(name="Bob Smith", email="bob@example.com")
        session.add_all([candidate1, candidate2])
        await session.flush()

        # Add Messages
        msg1 = Message(
            candidate_id=candidate1.id,
            sender=recruiter.email,
            receiver=candidate1.email,
            subject="Welcome!",
            body="Hi Alice, thanks for applying.",
            direction=MessageDirection.OUTBOUND,
            created_at=datetime.utcnow(),
        )
        msg2 = Message(
            candidate_id=candidate1.id,
            sender=candidate1.email,
            receiver=recruiter.email,
            subject="Re: Welcome!",
            body="Thanks! Excited to move forward.",
            direction=MessageDirection.INBOUND,
            created_at=datetime.utcnow(),
        )
        session.add_all([msg1, msg2])

        # Add a Template
        template = EmailTemplate(
            subject="Interview Scheduled",
            body="We'd like to invite you for an interview on Monday at 10 AM."
        )
        session.add(template)

        # Add a System Event
        event = SystemEvent(
            candidate_id=candidate1.id,
            event_type="status_change",
            description="Candidate moved to Interview stage",
            created_at=datetime.utcnow(),
        )
        session.add(event)

        await session.commit()
        print("✅ Database seeded with sample data.")

if __name__ == "__main__":
    asyncio.run(seed())
