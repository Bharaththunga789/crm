import os
from dotenv import load_dotenv

load_dotenv()

AZURE_CLIENT_ID = os.getenv("AZURE_CLIENT_ID")
AZURE_TENANT_ID = os.getenv("AZURE_TENANT_ID")
AZURE_CLIENT_SECRET = os.getenv("AZURE_CLIENT_SECRET")
AZURE_REDIRECT_URI = os.getenv("AZURE_REDIRECT_URI")
GRAPH_API = "https://graph.microsoft.com/v1.0"

# Background inbox sync configuration
INBOX_SYNC_INTERVAL = int(os.getenv("INBOX_SYNC_INTERVAL", "60"))  # Default 60 seconds

# Use the Replit-provided DATABASE_URL directly
DATABASE_URL = os.getenv("DATABASE_URL")
if DATABASE_URL and DATABASE_URL.startswith("postgresql://"):
    # Convert to asyncpg format and handle SSL mode parameter
    DATABASE_URL = DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)
    # Remove sslmode parameter as asyncpg handles it differently
    if "sslmode=require" in DATABASE_URL:
        DATABASE_URL = DATABASE_URL.replace("?sslmode=require", "")
        DATABASE_URL = DATABASE_URL.replace("&sslmode=require", "")
