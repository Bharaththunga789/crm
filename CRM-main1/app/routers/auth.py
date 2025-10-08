from fastapi import APIRouter, Depends
from fastapi.responses import RedirectResponse
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.future import select
import requests, datetime

from ..config import AZURE_CLIENT_ID, AZURE_CLIENT_SECRET, AZURE_TENANT_ID, AZURE_REDIRECT_URI
from ..database import get_db
from ..models.user import User

router = APIRouter()

AUTH_URL = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}/oauth2/v2.0/authorize"
TOKEN_URL = f"https://login.microsoftonline.com/{AZURE_TENANT_ID}/oauth2/v2.0/token"
SCOPES = "offline_access Mail.ReadWrite Mail.Send"

@router.get("/login")
def login():
    url = (f"{AUTH_URL}?client_id={AZURE_CLIENT_ID}"
           f"&response_type=code&redirect_uri={AZURE_REDIRECT_URI}"
           f"&response_mode=query&scope={SCOPES}")
    return RedirectResponse(url)

@router.get("/callback")
async def callback(code: str, db: AsyncSession = Depends(get_db)):
    token_data = {
        "client_id": AZURE_CLIENT_ID,
        "client_secret": AZURE_CLIENT_SECRET,
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": AZURE_REDIRECT_URI,
        "scope": SCOPES,
    }
    response = requests.post(TOKEN_URL, data=token_data)
    token_json = response.json()

    access_token = token_json.get("access_token")
    refresh_token = token_json.get("refresh_token")
    expires_in = token_json.get("expires_in", 3600)
    token_expires_at = datetime.datetime.utcnow() + datetime.timedelta(seconds=expires_in)

    # Fetch user info from Microsoft Graph
    graph_headers = {"Authorization": f"Bearer {access_token}"}
    graph_response = requests.get("https://graph.microsoft.com/v1.0/me", headers=graph_headers)
    graph_json = graph_response.json()
    email = graph_json.get("mail") or graph_json.get("userPrincipalName")
    azure_oid = graph_json.get("id")
    name = graph_json.get("displayName", "Unknown")

    # Upsert user: update tokens if user exists, else create new
    result = await db.execute(
        select(User).where(User.email == email)
    )
    user = result.scalars().first()
    if user:
        user.name = name
        user.azure_oid = azure_oid
        user.access_token = access_token
        user.refresh_token = refresh_token
        user.token_expires_at = token_expires_at
    else:
        user = User(
            name=name,
            email=email,
            azure_oid=azure_oid,
            access_token=access_token,
            refresh_token=refresh_token,
            token_expires_at=token_expires_at
        )
        db.add(user)
    await db.commit()
    return {"message": "Tokens stored successfully", "email": email}
