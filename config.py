import os


BOT_TOKEN = os.getenv("BOT_TOKEN", "").strip()

_raw_admin_ids = (
    os.getenv("ADMIN_IDS", "").strip()
    or os.getenv("ADMIN_ID", "").strip()
)

ADMIN_IDS: list[int] = []

for value in _raw_admin_ids.split(","):
    value = value.strip()

    if not value:
        continue

    try:
        ADMIN_IDS.append(int(value))
    except ValueError as error:
        raise RuntimeError(
            "ADMIN_ID или ADMIN_IDS должен содержать числовой Telegram ID."
        ) from error


TIMEZONE = os.getenv("TIMEZONE", "Europe/Moscow")
SUPPORT_USERNAME = os.getenv("SUPPORT_USERNAME", "").strip()
