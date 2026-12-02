from contextlib import asynccontextmanager
from datetime import datetime, timezone

import aiosqlite

from config import DB_PATH


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@asynccontextmanager
async def get_connection():
    db = await aiosqlite.connect(DB_PATH)
    db.row_factory = aiosqlite.Row
    try:
        yield db
    finally:
        await db.close()


async def init_db() -> None:
    async with get_connection() as db:
        await db.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                chat_id INTEGER PRIMARY KEY,
                username TEXT,
                full_name TEXT,
                language TEXT DEFAULT 'uz',
                balance INTEGER DEFAULT 0,
                free_used INTEGER DEFAULT 0,
                welcome_bonus_granted INTEGER DEFAULT 0,
                is_blocked INTEGER DEFAULT 0,
                referred_by INTEGER,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS topups (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                amount INTEGER DEFAULT 0,
                credits_granted INTEGER DEFAULT 0,
                currency TEXT DEFAULT 'SOM',
                crypto_amount REAL,
                exchange_rate_used REAL,
                receipt_file_id TEXT,
                txid TEXT,
                status TEXT DEFAULT 'pending',
                admin_msg_id INTEGER,
                reviewed_by INTEGER,
                reminder_sent INTEGER DEFAULT 0,
                created_at TEXT,
                reviewed_at TEXT
            );

            CREATE TABLE IF NOT EXISTS pending_downloads (
                admin_msg_id INTEGER PRIMARY KEY,
                chat_id INTEGER NOT NULL,
                link TEXT NOT NULL,
                platform TEXT NOT NULL,
                price INTEGER DEFAULT 0,
                was_free INTEGER DEFAULT 0,
                reminder_sent INTEGER DEFAULT 0,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS balance_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                chat_id INTEGER NOT NULL,
                change_amount INTEGER NOT NULL,
                reason TEXT NOT NULL,
                admin_id INTEGER,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value REAL NOT NULL,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS kv_config (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT
            );

            CREATE TABLE IF NOT EXISTS free_tokens (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                token TEXT NOT NULL UNIQUE,
                label TEXT,
                status TEXT DEFAULT 'active',
                exhausted_until TEXT,
                last_error TEXT,
                uses_total INTEGER DEFAULT 0,
                uses_today INTEGER DEFAULT 0,
                used_date TEXT,
                warn_exp TEXT,
                warn_stage INTEGER DEFAULT 0,
                created_at TEXT
            );

            CREATE TABLE IF NOT EXISTS subscriptions (
                chat_id INTEGER PRIMARY KEY,
                plan TEXT NOT NULL,
                expires_at TEXT NOT NULL,
                daily_limit INTEGER NOT NULL,
                used_today INTEGER DEFAULT 0,
                used_date TEXT,
                expiry_warned INTEGER DEFAULT 0,
                created_at TEXT
            );
            """
        )

        await db.commit()
        await _migrate_db(db)


async def _migrate_db(db) -> None:
    cursor = await db.execute("PRAGMA table_info(users)")
    user_cols = {row[1] for row in await cursor.fetchall()}

    if "welcome_bonus_granted" not in user_cols:
        await db.execute(
            "ALTER TABLE users ADD COLUMN welcome_bonus_granted INTEGER DEFAULT 0"
        )
        await db.execute(
            """
            UPDATE users
            SET welcome_bonus_granted = 1,
                balance = MAX(balance / 100, 0)
            WHERE welcome_bonus_granted = 0
            """
        )

    if "referred_by" not in user_cols:
        await db.execute("ALTER TABLE users ADD COLUMN referred_by INTEGER")

    cursor = await db.execute("PRAGMA table_info(topups)")
    topup_cols = {row[1] for row in await cursor.fetchall()}

    if "credits_granted" not in topup_cols:
        await db.execute(
            "ALTER TABLE topups ADD COLUMN credits_granted INTEGER DEFAULT 0"
        )

    if "telegram_charge_id" not in topup_cols:
        await db.execute("ALTER TABLE topups ADD COLUMN telegram_charge_id TEXT")

    await db.commit()
