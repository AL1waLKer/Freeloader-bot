from database.db import get_connection, utc_now


async def create_pending_download(
    admin_msg_id: int,
    chat_id: int,
    link: str,
    platform: str,
    price: int,
    was_free: bool,
) -> None:
    async with get_connection() as db:
        await db.execute(
            """
            INSERT INTO pending_downloads (
                admin_msg_id, chat_id, link, platform, price, was_free, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                admin_msg_id,
                chat_id,
                link,
                platform,
                price,
                1 if was_free else 0,
                utc_now(),
            ),
        )
        await db.commit()


async def get_pending_by_admin_msg(admin_msg_id: int) -> dict | None:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT * FROM pending_downloads WHERE admin_msg_id = ?",
            (admin_msg_id,),
        )
        row = await cursor.fetchone()
        return dict(row) if row else None


async def delete_pending(admin_msg_id: int) -> None:
    async with get_connection() as db:
        await db.execute(
            "DELETE FROM pending_downloads WHERE admin_msg_id = ?",
            (admin_msg_id,),
        )
        await db.commit()


async def get_pending_downloads_for_sla(minutes: int) -> list[dict]:
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT * FROM pending_downloads
            WHERE reminder_sent = 0
              AND datetime(created_at) <= datetime('now', ?)
            """,
            (f"-{minutes} minutes",),
        )
        rows = await cursor.fetchall()
        return [dict(row) for row in rows]


async def mark_download_reminder_sent(admin_msg_id: int) -> None:
    async with get_connection() as db:
        await db.execute(
            "UPDATE pending_downloads SET reminder_sent = 1 WHERE admin_msg_id = ?",
            (admin_msg_id,),
        )
        await db.commit()


async def clear_all_pending() -> int:
    async with get_connection() as db:
        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM pending_downloads")
        row = await cursor.fetchone()
        count = row["cnt"] if row else 0
        await db.execute("DELETE FROM pending_downloads")
        await db.commit()
        return count


async def count_pending_downloads() -> int:
    async with get_connection() as db:
        cursor = await db.execute("SELECT COUNT(*) AS cnt FROM pending_downloads")
        row = await cursor.fetchone()
        return row["cnt"] if row else 0


async def avg_pending_download_age_minutes() -> float:
    async with get_connection() as db:
        cursor = await db.execute(
            """
            SELECT AVG(
                (julianday('now') - julianday(created_at)) * 24 * 60
            ) AS avg_age
            FROM pending_downloads
            """
        )
        row = await cursor.fetchone()
        return round(row["avg_age"] or 0, 1)
