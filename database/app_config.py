"""Runtime sozlamalar uchun matnli (string) kalit-qiymat ombori — kv_config jadvali.

`settings` jadvali faqat sonlar (kurslar) uchun; bu esa token, karta,
hamyon manzili kabi matnlar uchun. Admin bot buyruqlari orqali yangilanadi,
qayta deploy shart emas.
"""

from database.db import get_connection, utc_now


async def get_value(key: str) -> str | None:
    async with get_connection() as db:
        cursor = await db.execute(
            "SELECT value FROM kv_config WHERE key = ?", (key,)
        )
        row = await cursor.fetchone()
        return row["value"] if row else None


async def set_value(key: str, value: str) -> None:
    async with get_connection() as db:
        await db.execute(
            """
            INSERT INTO kv_config (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value, updated_at = excluded.updated_at
            """,
            (key, value, utc_now()),
        )
        await db.commit()


async def delete_value(key: str) -> None:
    async with get_connection() as db:
        await db.execute("DELETE FROM kv_config WHERE key = ?", (key,))
        await db.commit()


async def all_values() -> dict[str, str]:
    async with get_connection() as db:
        cursor = await db.execute("SELECT key, value FROM kv_config")
        return {row["key"]: row["value"] for row in await cursor.fetchall()}
