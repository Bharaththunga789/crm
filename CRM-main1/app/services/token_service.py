import httpx
import datetime
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Optional

from app.config import AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID
from app.models.user import User

TOKEN_URL = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}/oauth2/v2.0/token"


async def get_valid_token(user: User, db: AsyncSession) -> str:
    """
    Ensure the user has a valid access token.
    Refresh if expired using refresh_token.
    """
    if not user:
        raise Exception("User not found")
    
    access_token: Optional[str] = user.access_token
    refresh_token: Optional[str] = user.refresh_token
    token_expires_at: Optional[datetime.datetime] = user.token_expires_at
    
    if not access_token or not refresh_token:
        raise Exception("User not authenticated - missing access or refresh token")
    
    now = datetime.datetime.utcnow()
    
    # ✅ If token is still valid, return it
    if token_expires_at and token_expires_at > now + datetime.timedelta(seconds=60):
        return access_token

    # ✅ Otherwise, refresh the token
    data = {
        "client_id": AZURE_CLIENT_ID,
        "client_secret": AZURE_CLIENT_SECRET,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "scope": "offline_access Mail.ReadWrite Mail.Send"
    }
    
    try:
        async with httpx.AsyncClient() as client:
            response = await client.post(TOKEN_URL, data=data, timeout=30.0)
            response.raise_for_status()
            token_json = response.json()
        
        if "access_token" not in token_json:
            raise Exception(f"Token refresh failed: {token_json.get('error_description', 'Unknown error')}")

        # ✅ Update tokens in DB
        user.access_token = token_json["access_token"]
        user.refresh_token = token_json.get("refresh_token", refresh_token)  # Microsoft may not always send a new refresh_token
        user.token_expires_at = now + datetime.timedelta(seconds=token_json.get("expires_in", 3600))

        db.add(user)
        await db.commit()
        await db.refresh(user)  # ✅ ensure updated values are available immediately

        return user.access_token
        
    except httpx.RequestError as e:
        raise Exception(f"Token refresh request failed: {str(e)}")
    except Exception as e:
        raise Exception(f"Token refresh failed: {str(e)}")
