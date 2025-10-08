"""
Dashboard Router - Endpoints for dashboard and health operations
"""
from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from datetime import datetime

from ..database import get_db
from ..services.dashboard_service import DashboardService

router = APIRouter()


@router.get("/health")
async def health_check():
    """Simple health check endpoint"""
    return {
        "status": "healthy", 
        "service": "CRM Email API", 
        "timestamp": datetime.now().isoformat()
    }


@router.get("/dashboard")
async def get_dashboard(db: AsyncSession = Depends(get_db)):
    """Get dashboard data with candidate overview"""
    return await DashboardService.get_dashboard_data(db)


@router.get("/debug-dashboard")
async def debug_dashboard(db: AsyncSession = Depends(get_db)):
    """Debug endpoint for testing candidate data"""
    return await DashboardService.debug_dashboard(db)