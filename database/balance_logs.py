from database.db import get_connection


async def get_recent_logs(chat_id: int, limit: int = 10) -> list[dict]:
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT * FROM balance_logs
            WHERE chat_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (chat_id, limit),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]
