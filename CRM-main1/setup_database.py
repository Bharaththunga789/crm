import asyncio
import asyncpg

async def setup_database():
    """
    Add missing columns and create attachments table in PostgreSQL
    """
    # Update these with your actual database credentials
    DB_CONFIG = {
        'host': 'developement-storage-q360.postgres.database.azure.com',
        'database': 'dev',
        'user': 'devteam',
        'password': '2F2&txNy5$AKZS'
    }
    
    conn = await asyncpg.connect(**DB_CONFIG)
    
    try:
        print("Starting database setup...")
        
        # Add missing column to messages table
        print("Adding is_deleted column to messages table...")
        await conn.execute('''
            ALTER TABLE messages 
            ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL
        ''')
        print("✓ is_deleted column added")
        
        # Create attachments table
        print("Creating attachments table...")
        await conn.execute('''
            CREATE TABLE IF NOT EXISTS attachments (
                id SERIAL PRIMARY KEY,
                message_id INTEGER NOT NULL REFERENCES messages(id) ON DELETE CASCADE,
                filename VARCHAR NOT NULL,
                content_type VARCHAR,
                size BIGINT,
                graph_attachment_id VARCHAR,
                storage_path VARCHAR
            )
        ''')
        print("✓ attachments table created")
        
        # Create index for faster lookups
        print("Creating index on attachments...")
        await conn.execute('''
            CREATE INDEX IF NOT EXISTS idx_attachments_message_id 
            ON attachments(message_id)
        ''')
        print("✓ Index created")
        
        print("\n✅ Database setup completed successfully!")
        
    except Exception as e:
        print(f"\n❌ Error during setup: {e}")
        raise
    finally:
        await conn.close()
        print("Database connection closed")


if __name__ == "__main__":
    print("=" * 50)
    print("Database Setup Script")
    print("=" * 50)
    asyncio.run(setup_database())

