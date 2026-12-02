import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env")

BOT_TOKEN = os.getenv("BOT_TOKEN", "")
ADMIN_IDS = [
    int(x.strip())
    for x in os.getenv("ADMIN_IDS", "").split(",")
    if x.strip().isdigit()
]

# ===== Stars (⭐) iqtisodi — bot faqat Telegram Stars bilan ishlaydi =====
# Yangi foydalanuvchiga bir marta beriladigan bonus (⭐)
WELCOME_STARS = int(os.getenv("WELCOME_STARS", "15"))
# Har qanday yuklab olish narxi (⭐) — Freepik ham, Envato ham bir xil
STAR_PER_DOWNLOAD = int(os.getenv("STAR_PER_DOWNLOAD", "10"))
# Har bir foydalanuvchiga bir martalik bepul yuklab olishlar soni.
# Bepul yuklab olish adminning bepul Downora akkauntlari (sessiya tokenlari) orqali bajariladi.
FREE_DOWNLOADS_PER_USER = int(os.getenv("FREE_DOWNLOADS_PER_USER", "1"))

# Referal: do'st qo'shilganda taklif qilganga beriladigan ⭐
REFERRAL_JOIN_BONUS = int(os.getenv("REFERRAL_JOIN_BONUS", "5"))
# Do'st ⭐ sotib olsa — taklif qilganga sotib olingan miqdorning shu foizi (10 = 10%)
REFERRAL_PURCHASE_PERCENT = int(os.getenv("REFERRAL_PURCHASE_PERCENT", "10"))

DEFAULT_LANGUAGE = os.getenv("DEFAULT_LANGUAGE", "uz")
ADMIN_USERNAME = os.getenv("ADMIN_USERNAME", "admin").lstrip("@")

# To'ldirish paketlari: (to'lov ⭐, balansga tushadigan ⭐)
STAR_PACKS: list[tuple[int, int]] = [
    (50, 50),
    (100, 100),
    (250, 275),   # +10%
    (500, 575),   # +15%
    (1000, 1200),  # +20%
]

# Tarif planlar (obuna): key -> (nom, narx ⭐, kun, kunlik limit)
SUB_PLANS: dict[str, tuple[str, int, int, int]] = {
    "day1": ("1 kunlik", 60, 1, 8),
    "day7": ("7 kunlik", 340, 7, 8),
    "day30": ("30 kunlik", 1150, 30, 6),
}

DB_PATH = BASE_DIR / "bot.db"
LOG_PATH = BASE_DIR / "bot.log"

SUPPORTED_DOMAINS_RAW = os.getenv(
    "SUPPORTED_DOMAINS",
    "elements.envato.com,magnific.com,magnific.ai,freepik.com,freepik.es",
)

PLATFORM_NAMES: dict[str, str] = {
    "elements.envato.com": "Envato Elements",
    "magnific.com": "Magnific",
    "magnific.ai": "Magnific",
    "freepik.com": "Magnific",
    "freepik.es": "Magnific",
}

# Domen -> downora.app API "slug" (https://api.downora.app/api/v1/download/{slug}).
# To'liq ro'yxat: GET https://api.downora.app/api/v1/prices
DOWNORA_SLUGS: dict[str, str] = {
    "elements.envato.com": "envato-element",
    "magnific.com": "freepik",
    "magnific.ai": "freepik",
    "freepik.com": "freepik",
    "freepik.es": "freepik",
}

# downora.app pullik API (/v1/download) "platform" qiymatlari: slug -> platform
DOWNORA_PAID_PLATFORMS: dict[str, str] = {
    "freepik": "freepik",
    "envato-element": "envato-elements",
}

# --- Downora avtomatik yuklab olish ---
# Ikki xil manba:
#   1) DOWNORA_API_KEY — rasmiy pullik API (X-API-Key, POST {DOWNORA_BASE_URL}/v1/download).
#      Har doim USD balansdan yechiladi. Faqat pul to'lagan foydalanuvchilar
#      (⭐ balans yoki obuna) uchun ishlatiladi.
#   2) Bepul akkauntlar puli — admin /addtoken bilan qo'shadigan sayt sessiya tokenlari
#      (api-v2.downora.app). Har birida kunlik bepul limit bor; limiti qolgan akkaunt
#      tanlanadi. Faqat bir martalik bepul yuklab olish uchun ishlatiladi.
#      DOWNORA_SESSION_TOKEN (eski sozlama) birinchi ishga tushishda pulga ko'chiriladi.
DOWNORA_API_KEY = os.getenv("DOWNORA_API_KEY", "")
DOWNORA_BASE_URL = os.getenv("DOWNORA_BASE_URL", "https://api.downora.app").rstrip("/")
DOWNORA_SESSION_TOKEN = os.getenv("DOWNORA_SESSION_TOKEN", "").strip()
DOWNORA_WEB_BASE_URL = os.getenv(
    "DOWNORA_WEB_BASE_URL", "https://api-v2.downora.app"
).rstrip("/")
# 1 bo'lsa: link tushganda avtomatik yuklab, foydalanuvchiga yuboriladi.
# 0 bo'lsa: eski usul (admin qo'lda yuboradi). Kalit/token borligini downora.has_credentials() tekshiradi.
DOWNORA_AUTO = os.getenv("DOWNORA_AUTO", "1") == "1"
# downora sinxron ishlaydi, ba'zi platformalar ~5 daqiqagacha. Hujjatда >=310s tavsiya qilinadi.
DOWNORA_TIMEOUT = int(os.getenv("DOWNORA_TIMEOUT", "320"))
# Telegram Bot API sendDocument limiti 50 MB. Undan katta bo'lsa faqat havola yuboramiz.
TELEGRAM_UPLOAD_LIMIT_MB = int(os.getenv("TELEGRAM_UPLOAD_LIMIT_MB", "48"))


def build_platforms() -> dict[str, dict]:
    platforms = {}
    for domain in SUPPORTED_DOMAINS_RAW.split(","):
        domain = domain.strip().lower()
        if not domain:
            continue
        platforms[domain] = {
            "name": PLATFORM_NAMES.get(domain, domain),
            "slug": DOWNORA_SLUGS.get(domain),
        }
    return platforms


PLATFORMS = build_platforms()

DOWNLOAD_COOLDOWN_SECONDS = 10
SLA_DOWNLOAD_MINUTES = 15
SLA_CHECK_INTERVAL_MINUTES = 4


def is_admin(user_id: int) -> bool:
    return user_id in ADMIN_IDS
