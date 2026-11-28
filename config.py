import os


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

ADMIN_ID_TEXT = os.getenv("ADMIN_ID", "").strip()

if not ADMIN_ID_TEXT:
    raise RuntimeError("Не задана переменная ADMIN_ID")

ADMIN_IDS = [int(ADMIN_ID_TEXT)]

TIMEZONE = os.getenv(
    "TIMEZONE",
    "Europe/Moscow",
).strip()

SUPPORT_USERNAME = os.getenv(
    "SUPPORT_USERNAME",
    "",
).strip()
