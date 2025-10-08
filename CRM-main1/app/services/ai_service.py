import json
import os
from typing import List, Dict, Any
from openai import AsyncOpenAI
from sqlalchemy.ext.asyncio import AsyncSession
from app.models.message import Message, MessageDirection
from app.models.candidate import Candidate
from app.models.system_event import SystemEvent
from sqlalchemy import select, and_, or_
from datetime import datetime

class AIService:
    def __init__(self):
        # Using GPT-4 model for reliable AI features
        self.client = AsyncOpenAI(api_key=os.environ.get("OPENAI_API_KEY"))
        self.model = "gpt-4o-mini"  # More cost-effective and reliable than gpt-4
    
    async def get_conversation_summary(self, db: AsyncSession, candidate_id: int) -> str:
        """
        Generate AI summary of all conversation activity for a candidate.
        
        Args:
            db: Database session
            candidate_id: ID of the candidate to summarize
            
        Returns:
            AI-generated summary string
        """
        try:
            # Get candidate info
            candidate_stmt = select(Candidate).where(Candidate.id == candidate_id)
            candidate_result = await db.execute(candidate_stmt)
            candidate = candidate_result.scalar_one_or_none()
            
            if not candidate:
                return "Candidate not found."
            
            # Get all messages for this candidate
            messages_stmt = select(Message).where(
                Message.candidate_id == candidate_id
            ).order_by(Message.created_at.asc())
            messages_result = await db.execute(messages_stmt)
            messages = messages_result.scalars().all()
            
            # Get all system events for this candidate  
            events_stmt = select(SystemEvent).where(
                SystemEvent.candidate_id == candidate_id
            ).order_by(SystemEvent.created_at.asc())
            events_result = await db.execute(events_stmt)
            events = events_result.scalars().all()
            
            # Build conversation timeline text
            timeline_text = f"Conversation with {candidate.name} ({candidate.email}):\n\n"
            
            # Combine messages and events by timestamp
            all_items = []
            
            for msg in messages:
                body_content = msg.body[:500] if msg.body else ""
                attachments_count = len(msg.attachments) if msg.attachments else 0
                all_items.append({
                    'timestamp': msg.created_at,
                    'type': 'email',
                    'direction': msg.direction,
                    'subject': msg.subject,
                    'body': body_content,
                    'attachments': attachments_count
                })
            
            for event in events:
                all_items.append({
                    'timestamp': event.created_at,
                    'type': 'system_event',
                    'event_type': event.event_type,
                    'description': event.description
                })
            
            # Sort by timestamp
            all_items.sort(key=lambda x: x['timestamp'])
            
            # Build text for AI analysis
            for item in all_items:
                timestamp_str = item['timestamp'].strftime("%Y-%m-%d %H:%M")
                
                if item['type'] == 'email':
                    direction = "➡️ Outbound" if item['direction'] == MessageDirection.OUTBOUND else "⬅️ Inbound"
                    attachments_info = f" (📎 {item['attachments']} attachments)" if item['attachments'] > 0 else ""
                    timeline_text += f"[{timestamp_str}] {direction} Email: {item['subject']}\n"
                    if item['body'] and len(item['body']) > 0:
                        timeline_text += f"Content: {item['body'][:300]}...\n"
                    timeline_text += f"{attachments_info}\n\n"
                else:
                    timeline_text += f"[{timestamp_str}] ⚡ System Event ({item['event_type']}): {item['description']}\n\n"
            
            if not all_items:
                return "No conversation activity found for this candidate."
            
            # Call OpenAI for summarization
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert recruiter assistant. Summarize the following conversation in a clean way:\n"
                        "- Use bullet points (•)\n"
                        "- Capture key recruiter and candidate actions (interest, skills, interview scheduling)\n"
                        "- End with an 'Overall Status' line that describes where things stand\n"
                        "- Be concise, professional, and recruiter-friendly\n"
                    },
                    {
                        "role": "user", 
                        "content": f"Please summarize this recruitment conversation timeline:\n\n{timeline_text}"
                    }
                ]
            )
            
            return response.choices[0].message.content or "Unable to generate summary."
            
        except Exception as e:
            return f"Error generating summary: {str(e)}"
    
    async def get_suggested_replies(self, db: AsyncSession, candidate_id: int) -> List[Dict[str, str]]:

        try:
            # Get candidate info
            candidate_stmt = select(Candidate).where(Candidate.id == candidate_id)
            candidate_result = await db.execute(candidate_stmt)
            candidate = candidate_result.scalar_one_or_none()
            
            if not candidate:
                return [{"subject": "Error", "body": "Candidate not found."}]
            
            # Get the latest inbound message  
            latest_msg_stmt = select(Message).where(
                and_(
                    Message.candidate_id == candidate_id,
                    Message.direction == MessageDirection.INBOUND
                )
            ).order_by(Message.created_at.desc()).limit(1)
            
            latest_msg_result = await db.execute(latest_msg_stmt)
            latest_message = latest_msg_result.scalar_one_or_none()
            
            if not latest_message:
                # ✅ Default AI suggestion even if no inbound exists
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are an assistant that drafts professional recruiter outreach emails. "
                                "Generate 2-3 initial outreach email options. Each option must have a 'subject' and 'body'. "
                                "Respond only in JSON format: "
                                "{'replies': [{'subject': '...', 'body': '...'}, ...]}"
                            )
                        },
                        {
                            "role": "user",
                            "content": f"Generate recruiter outreach emails for candidate {candidate.name} ({candidate.email})."
                        }
                    ],
                    response_format={"type": "json_object"}
                )
            else:
                # Get recent conversation context (last 5 messages)
                context_stmt = select(Message).where(
                    Message.candidate_id == candidate_id
                ).order_by(Message.created_at.desc()).limit(5)
                
                context_result = await db.execute(context_stmt)
                context_messages = list(context_result.scalars().all())
                context_messages.reverse()  # Chronological order
                
                # Build context for AI
                context_text = f"Conversation with {candidate.name} ({candidate.email}):\n\n"
                for msg in context_messages:
                    direction = "Recruiter" if msg.direction == MessageDirection.OUTBOUND else "Candidate"
                    context_text += f"{direction}: {msg.subject}\n"
                    if msg.body:
                        context_text += f"{msg.body[:400]}\n\n"
                
                response = await self.client.chat.completions.create(
                    model=self.model,
                    messages=[
                        {
                            "role": "system",
                            "content": (
                                "You are an assistant that drafts professional recruiter email replies. "
                                "Generate 2-3 different reply options in JSON format. "
                                "Each reply must have two fields: 'subject' and 'body'. "
                                "Example: "
                                "{'replies': [ "
                                "{'subject': '...', 'body': '...'}, "
                                "{'subject': '...', 'body': '...'} "
                                "] }"
                            )
                        },
                        {
                            "role": "user",
                            "content": f"Based on this conversation, suggest professional replies:\n\n{context_text}\n\n"
                                    f"Latest message:\nSubject: {latest_message.subject}\nContent: {latest_message.body or 'No content'}"
                        }
                    ],
                    response_format={"type": "json_object"}
                )

            content = response.choices[0].message.content
            if not content:
                return [{"subject": "Error", "body": "Unable to generate reply suggestions."}]
            
            result = json.loads(content)
            return result.get('replies', [{"subject": "Error", "body": "AI did not return replies."}])
            
        except Exception as e:
            return [{"subject": "Error", "body": f"AI error: {str(e)}"}]

    
    async def analyze_conversation_sentiment(self, db: AsyncSession, candidate_id: int) -> Dict[str, Any]:
        """
        Analyze the sentiment and communication patterns of a candidate conversation.
        
        Args:
            db: Database session
            candidate_id: ID of the candidate to analyze
            
        Returns:
            Dictionary with sentiment analysis results
        """
        try:
            # Get candidate info
            candidate_stmt = select(Candidate).where(Candidate.id == candidate_id)
            candidate_result = await db.execute(candidate_stmt)
            candidate = candidate_result.scalar_one_or_none()
            
            if not candidate:
                return {"error": "Candidate not found."}
            
            # Get all messages for this candidate
            messages_stmt = select(Message).where(
                Message.candidate_id == candidate_id
            ).order_by(Message.created_at.asc())
            messages_result = await db.execute(messages_stmt)
            messages = messages_result.scalars().all()
            
            if not messages:
                return {"error": "No messages found for sentiment analysis."}
            
            # Build conversation text for analysis
            conversation_text = f"Conversation with {candidate.name} ({candidate.email}):\n\n"
            
            inbound_count = 0
            outbound_count = 0
            
            for msg in messages:
                direction = "Candidate" if msg.direction == MessageDirection.INBOUND else "Recruiter"
                if msg.direction == MessageDirection.INBOUND:
                    inbound_count += 1
                else:
                    outbound_count += 1
                    
                conversation_text += f"{direction}: {msg.subject}\n"
                body_content = getattr(msg, 'body', None)
                if body_content and len(body_content) > 0:
                    conversation_text += f"{body_content[:400]}\n\n"
            
            # Call OpenAI for sentiment analysis
            response = await self.client.chat.completions.create(
                model=self.model,
                messages=[
                    {
                        "role": "system",
                        "content": "You are an expert at analyzing recruitment conversation sentiment and engagement. "
                                 "Analyze the overall sentiment, engagement level, and communication patterns. "
                                 "Respond with JSON in this exact format: "
                                 "{"
                                 "'overall_sentiment': 'positive/neutral/negative', "
                                 "'engagement_level': 'high/medium/low', "
                                 "'candidate_responsiveness': 'very_responsive/responsive/slow/unresponsive', "
                                 "'interest_level': 'very_interested/interested/neutral/disinterested', "
                                 "'tone_analysis': 'professional/casual/formal/enthusiastic/etc', "
                                 "'key_insights': ['insight1', 'insight2', 'insight3'], "
                                 "'recommendation': 'next action recommendation'"
                                 "}"
                    },
                    {
                        "role": "user",
                        "content": f"Analyze the sentiment and engagement patterns in this recruitment conversation:\n\n{conversation_text}"
                    }
                ],
                response_format={"type": "json_object"}
            )
            
            content = response.choices[0].message.content
            if not content:
                return {"error": "Unable to analyze sentiment."}
                
            try:
                analysis_result = json.loads(content)
                
                # Validate required fields
                required_fields = ['overall_sentiment', 'engagement_level', 'candidate_responsiveness', 'interest_level']
                for field in required_fields:
                    if field not in analysis_result:
                        return {"error": f"Missing required field in AI response: {field}"}
                        
            except json.JSONDecodeError as e:
                return {"error": f"Invalid JSON response from AI: {str(e)}"}
            
            # Add conversation statistics
            analysis_result["conversation_stats"] = {
                "total_messages": len(messages),
                "inbound_messages": inbound_count,
                "outbound_messages": outbound_count,
                "response_ratio": round(inbound_count / outbound_count, 2) if outbound_count > 0 else 0
            }
            
            return analysis_result
            
        except Exception as e:
            return {"error": f"Error analyzing conversation sentiment: {str(e)}"}