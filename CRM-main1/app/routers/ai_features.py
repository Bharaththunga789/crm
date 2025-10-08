"""
AI Features Router - Endpoints for AI-powered features
"""
from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from ..database import get_db
from ..services.ai_service import AIService
from ..services.email_service import EmailService
from ..models.candidate import Candidate

router = APIRouter()


@router.get("/ai/summarize/{candidate_id}")
async def ai_summarize_conversation(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Generate AI-powered conversation summary for a candidate"""
    try:
        ai_service = AIService()
        summary = await ai_service.get_conversation_summary(db, candidate_id)
        return {
            "success": True,
            "candidate_id": candidate_id,
            "summary": summary,
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        return {"success": False, "error": str(e), "candidate_id": candidate_id}


@router.get("/ai/suggest-reply/{candidate_id}")
async def ai_suggest_reply(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Generate AI-powered reply suggestions based on latest inbound messages"""
    try:
        ai_service = AIService()
        suggested_reply = await ai_service.get_suggested_replies(db, candidate_id)
        return {
            "success": True,
            "candidate_id": candidate_id,
            "suggested_reply": suggested_reply,
            "generated_at": datetime.now().isoformat()
        }
    except Exception as e:
        return {"success": False, "error": str(e), "candidate_id": candidate_id}


@router.post("/ai/send-reply/{candidate_id}")
async def ai_send_reply(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """
    Generate an AI reply and send it via Outlook (Graph API).
    """
    try:
        # 1. Get candidate
        candidate = await db.get(Candidate, candidate_id)
        if not candidate:
            raise HTTPException(status_code=404, detail="Candidate not found")

        # 2. Generate reply text
        ai_service = AIService()
        reply_text = await ai_service.get_suggested_replies(db, candidate_id)
        if not reply_text:
            raise HTTPException(status_code=500, detail="AI did not generate a reply")

        # 3. Send email via EmailService
        response = await EmailService.send_email(
            db=db,
            recipient_email=candidate.email,
            subject=f"Re: Conversation with {candidate.name}",
            body=reply_text
        )

        return {
            "success": True,
            "candidate_id": candidate_id,
            "recipient": candidate.email,
            "reply_text": reply_text,
            "email_response": response,
            "sent_at": datetime.now().isoformat()
        }

    except HTTPException:
        raise
    except Exception as e:
        return {"success": False, "error": str(e), "candidate_id": candidate_id}


@router.get("/ai/analyze/{candidate_id}")
async def ai_analyze_conversation(candidate_id: int, db: AsyncSession = Depends(get_db)):
    """Analyze conversation sentiment and emotions using AI"""
    try:
        ai_service = AIService()
        analysis = await ai_service.analyze_conversation_sentiment(db, candidate_id)
        return {
            "success": True,
            "candidate_id": candidate_id,
            "candidate_name": analysis.get("candidate_name"),
            "candidate_email": analysis.get("candidate_email"),
            "sentiment_analysis": analysis,
            "analyzed_at": datetime.now().isoformat()
        }
    except Exception as e:
        return {"success": False, "error": str(e), "candidate_id": candidate_id}
