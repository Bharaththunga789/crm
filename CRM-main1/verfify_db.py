# Quick verification script
import asyncio
import asyncpg

async def check_columns():
    conn = await asyncpg.connect(
        host='developement-storage-q360.postgres.database.azure.com',
        database='dev',
        user='devteam',
        password='2F2&txNy5$AKZS'
    )
    
    result = await conn.fetch("""
        SELECT column_name, data_type 
        FROM information_schema.columns 
        WHERE table_name = 'messages'
        ORDER BY ordinal_position
    """)
    
    print("Columns in messages table:")
    for row in result:
        print(f"  - {row['column_name']}: {row['data_type']}")
    
    await conn.close()

asyncio.run(check_columns())