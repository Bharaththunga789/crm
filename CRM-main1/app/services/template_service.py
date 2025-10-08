"""
Template Service - Business logic for email template operations
"""
from typing import List
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
from fastapi import HTTPException

from ..models.template import EmailTemplate
from ..schemas.email_schema import (
    EmailTemplateCreate,
    EmailTemplateUpdate,
    EmailTemplateResponse
)


class TemplateService:
    """Service for handling email template operations"""
    
    @staticmethod
    async def get_all_templates(db: AsyncSession) -> List[EmailTemplateResponse]:
        """Get all email templates"""
        result = await db.execute(select(EmailTemplate))
        templates = result.scalars().all()
        
        return [
            EmailTemplateResponse(
                id=template.id,
                name=template.name,
                subject=template.subject,
                body=template.body,
                created_at=template.created_at
            )
            for template in templates
        ]
    
    @staticmethod
    async def create_template(
        db: AsyncSession, 
        template_data: EmailTemplateCreate
    ) -> EmailTemplateResponse:
        """Create a new email template"""
        template = EmailTemplate(
            name=template_data.name,
            subject=template_data.subject,
            body=template_data.body
        )
        db.add(template)
        await db.commit()
        await db.refresh(template)
        
        return EmailTemplateResponse(
            id=template.id,
            name=template.name,
            subject=template.subject,
            body=template.body,
            created_at=template.created_at
        )
    
    @staticmethod
    async def update_template(
        db: AsyncSession,
        template_id: int,
        template_data: EmailTemplateUpdate
    ) -> EmailTemplateResponse:
        """Update an existing email template"""
        template = await db.get(EmailTemplate, template_id)
        if not template:
            raise HTTPException(status_code=404, detail="Template not found")
        
        # Update fields that were provided
        if template_data.name is not None:
            template.name = template_data.name
        if template_data.subject is not None:
            template.subject = template_data.subject
        if template_data.body is not None:
            template.body = template_data.body
        
        await db.commit()
        await db.refresh(template)
        
        return EmailTemplateResponse(
            id=template.id,
            name=template.name,
            subject=template.subject,
            body=template.body,
            created_at=template.created_at
        )
    
    @staticmethod
    async def delete_template(db: AsyncSession, template_id: int) -> dict:
        """Delete an email template"""
        template = await db.get(EmailTemplate, template_id)
        if not template:
            raise HTTPException(status_code=404, detail="Template not found")
        
        await db.delete(template)
        await db.commit()
        
        return {"status": "deleted", "template_id": template_id}
    
    @staticmethod
    async def get_template_by_id(db: AsyncSession, template_id: int) -> EmailTemplate:
        """Get a template by ID"""
        template = await db.get(EmailTemplate, template_id)
        if not template:
            raise HTTPException(status_code=404, detail="Email template not found")
        return template