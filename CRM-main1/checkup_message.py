
# for database connection testing
# import asyncio
# import asyncpg

# async def check_messages():
#     conn = await asyncpg.connect(
#         host='developement-storage-q360.postgres.database.azure.com',
#         database='dev',
#         user='devteam',
#         password='2F2&txNy5$AKZS'
#     )
    
#     result = await conn.fetch('''
#         SELECT id, candidate_id, subject, direction, status, is_deleted, created_at 
#         FROM messages 
#         WHERE candidate_id = 2
#         ORDER BY created_at DESC 
#         LIMIT 10
#     ''')
    
#     print("\nRecent messages:")
#     for row in result:
#         print(f"ID: {row['id']}, Date: {row['created_at']}, Direction: {row['direction']}, "
#               f"Deleted: {row['is_deleted']}, Subject: {row['subject']}")
    
#     await conn.close()

# asyncio.run(check_messages())


# Quick verification script
import asyncio
import asyncpg

async def check():
    conn = await asyncpg.connect(
        host='developement-storage-q360.postgres.database.azure.com',
        database='dev',
        user='devteam',
        password='2F2&txNy5$AKZS'       # Change this
    )
    
    result = await conn.fetch('''
        SELECT id, subject, created_at, is_deleted, is_archived 
        FROM messages 
        WHERE candidate_id = 2 
        AND created_at > '2025-09-30'
        ORDER BY created_at DESC
    ''')
    
    print("\nNew Messages (after Sep 30):")
    for row in result:
        print(f"ID: {row['id']}")
        print(f"  Subject: {row['subject']}")
        print(f"  Created: {row['created_at']}")
        print(f"  is_deleted: {row['is_deleted']}")
        print(f"  is_archived: {row['is_archived']}")
        print("---")
    
    await conn.close()

asyncio.run(check())