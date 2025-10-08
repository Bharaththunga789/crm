from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import sessionmaker, declarative_base, configure_mappers
from app.config import DATABASE_URL

# 👇 Base for all models to inherit
Base = declarative_base()

# Engine with proper connection pooling and timeout settings
engine = create_async_engine(
    DATABASE_URL,
    echo=False,  # Disable SQL logging in production for better performance
    future=True,
    pool_size=10,  # Number of connections to keep open
    max_overflow=20,  # Additional connections allowed beyond pool_size
    pool_timeout=30,  # Seconds to wait for connection from pool
    pool_recycle=3600,  # Recycle connections after 1 hour
    pool_pre_ping=True,  # Validate connections before use
    connect_args={
        "server_settings": {
            "application_name": "CRM_Communication_Module",
        },
        "command_timeout": 60,  # 60 second query timeout
    }
)

# Session
async_session_maker = sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False
)

# Dependency
async def get_db():
    async with async_session_maker() as session:
        yield session

configure_mappers()  # Ensure all mappers are configured