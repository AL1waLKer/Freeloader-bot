import asyncio

from config import (
    DOWNORA_PAID_PLATFORMS,
    FREE_DOWNLOADS_PER_USER,
    STAR_PACKS,
    STAR_PER_DOWNLOAD,
    SUB_PLANS,
    WELCOME_STARS,
)
from database.db import get_connection, init_db
from database.subscriptions import activate_sub, consume_download, get_active_sub, refund_slot
from database.topups import get_total_stars_income, record_purchase
from database import free_tokens
from database.users import (
    claim_free_download,
    create_user,
    get_user,
    refund_free_download,
    update_balance,
)
from handlers.downloads import parse_platform_url
from i18n import t


async def _wipe(chat_id: int) -> None:
    async with get_connection() as db:
        for tbl in ("users", "balance_logs", "subscriptions", "topups"):
            await db.execute(f"DELETE FROM {tbl} WHERE chat_id = ?", (chat_id,))
        await db.commit()


async def run_tests():
    await init_db()

    assert t("balance_info", "uz", balance=15, welcome_credits=WELCOME_STARS).startswith("⭐")

    r = parse_platform_url("https://elements.envato.com/item/test")
    assert r[1] == "Envato Elements" and r[2] == "envato-element"
    r2 = parse_platform_url("https://www.magnific.com/photo/test")
    assert r2[1] == "Magnific" and r2[2] == "freepik"

    uid = 999123
    await _wipe(uid)
    await create_user(uid, "t", "Tester", "uz")
    u = await get_user(uid)
    assert u["balance"] == WELCOME_STARS

    # pack purchase
    pay, credited = STAR_PACKS[2]
    nb = await update_balance(uid, credited, reason="topup_stars")
    await record_purchase(uid, pay, credited, "chg_1", kind="pack")
    assert nb == WELCOME_STARS + credited
    assert await get_total_stars_income() >= pay

    # subscription: activate day7, consume within limit
    name, price, days, limit = SUB_PLANS["day7"]
    await activate_sub(uid, "day7", days, limit)
    sub = await get_active_sub(uid)
    assert sub and sub["daily_limit"] == limit
    for i in range(limit):
        allowed, s = await consume_download(uid)
        assert allowed, f"download {i} should be allowed"
    allowed, s = await consume_download(uid)
    assert not allowed and s is not None, "over limit -> blocked"
    await refund_slot(uid)
    allowed, s = await consume_download(uid)
    assert allowed, "after refund one slot free again"

    assert STAR_PER_DOWNLOAD == 10

    # bir martalik bepul yuklab olish: faqat FREE_DOWNLOADS_PER_USER marta
    for _ in range(FREE_DOWNLOADS_PER_USER):
        assert await claim_free_download(uid, FREE_DOWNLOADS_PER_USER)
    assert not await claim_free_download(uid, FREE_DOWNLOADS_PER_USER), "free used up"
    await refund_free_download(uid)
    assert await claim_free_download(uid, FREE_DOWNLOADS_PER_USER), "free returned after refund"

    # pullik API platforma nomlari
    assert DOWNORA_PAID_PLATFORMS["envato-element"] == "envato-elements"
    assert DOWNORA_PAID_PLATFORMS["freepik"] == "freepik"

    # bepul akkauntlar puli: limit tugagani ro'yxatdan chiqadi, reset qaytaradi
    import base64, json, time as _t
    def _jwt(email):
        body = base64.urlsafe_b64encode(
            json.dumps({"email": email, "exp": int(_t.time()) + 86400}).encode()
        ).decode().rstrip("=")
        return f"eyJhbGciOiJIUzI1NiJ9.{body}.sig_{email}_xxxxxxxxxxxxxxxx"
    t1, _ = await free_tokens.add(_jwt("a@test"))
    t2, _ = await free_tokens.add(_jwt("b@test"))
    ids = [r["id"] for r in await free_tokens.available()]
    assert t1 in ids and t2 in ids
    await free_tokens.mark_exhausted(t1, "INSUFFICIENT_BALANCE")
    await free_tokens.mark_dead(t2, "AUTH_EXPIRED")
    ids = [r["id"] for r in await free_tokens.available()]
    assert t1 not in ids and t2 not in ids
    await free_tokens.reset_exhausted()
    ids = [r["id"] for r in await free_tokens.available()]
    assert t1 in ids and t2 not in ids
    await free_tokens.remove(t1)
    await free_tokens.remove(t2)

    await _wipe(uid)
    print("All Stars-model tests passed.")


if __name__ == "__main__":
    asyncio.run(run_tests())
