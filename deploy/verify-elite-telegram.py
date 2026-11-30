import requests

from app.config import get_settings

settings = get_settings()
response = requests.get(
    f"https://api.telegram.org/bot{settings.telegram_bot_token}/getWebhookInfo",
    timeout=20,
)
response.raise_for_status()
payload = response.json()
result = payload.get("result", {})
print({
    "ok": payload.get("ok"),
    "url": result.get("url"),
    "pending_update_count": result.get("pending_update_count"),
    "last_error_message": result.get("last_error_message"),
})
