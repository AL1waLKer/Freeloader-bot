from config import ADMIN_USERNAME


def payment_contact_context() -> dict:
    """help_text / boshqa matnlar uchun umumiy o'rinbosarlar."""
    return {"admin_contact": ADMIN_USERNAME}
