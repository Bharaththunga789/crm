"""
Templates Router - Endpoints for email template management
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from typing import List

from ..database import get_db
from ..services.template_service import TemplateService
from ..schemas.email_schema import (
    EmailTemplateCreate,
    EmailTemplateUpdate,
    EmailTemplateResponse
)

router = APIRouter()


@router.get("/templates", response_model=List[EmailTemplateResponse])
async def get_templates(db: AsyncSession = Depends(get_db)):
    """Get all email templates"""
    return await TemplateService.get_all_templates(db)


@router.post("/templates", response_model=EmailTemplateResponse)
async def create_template(
    template_data: EmailTemplateCreate,
    db: AsyncSession = Depends(get_db)
):
    """Create a new email template"""
    return await TemplateService.create_template(db, template_data)


@router.put("/templates/{template_id}", response_model=EmailTemplateResponse)
async def update_template(
    template_id: int,
    template_data: EmailTemplateUpdate,
    db: AsyncSession = Depends(get_db)
):
    """Update an existing email template"""
    return await TemplateService.update_template(db, template_id, template_data)


@router.delete("/templates/{template_id}")
async def delete_template(template_id: int, db: AsyncSession = Depends(get_db)):
    """Delete an email template"""
    return await TemplateService.delete_template(db, template_id)
