import asyncpg
import asyncio

async def fix_database():
    # Update with your database credentials
    conn = await asyncpg.connect(
        host='developement-storage-q360.postgres.database.azure.com',
        database='dev',
        user='devteam',
        password='2F2&txNy5$AKZS'
    )
    
    try:
        # Add missing columns
        await conn.execute('''
            ALTER TABLE messages 
            ADD COLUMN IF NOT EXISTS updated_at TIMESTAMP WITH TIME ZONE DEFAULT NOW() NOT NULL
        ''')
        
        await conn.execute('''
            ALTER TABLE messages 
            ADD COLUMN IF NOT EXISTS is_deleted BOOLEAN DEFAULT FALSE NOT NULL
        ''')
        
        await conn.execute('''
            ALTER TABLE messages 
            ADD COLUMN IF NOT EXISTS is_read BOOLEAN DEFAULT FALSE NOT NULL
        ''')
        
        print("✅ Columns added successfully!")
        
    finally:
        await conn.close()

if __name__ == "__main__":
    asyncio.run(fix_database())