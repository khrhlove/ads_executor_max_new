from typing import Optional
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_file_encoding="utf-8", extra="ignore"
    )

    # Все поля опциональные — .env может содержать любые другие переменные
    ads_token: Optional[str] = None
    f2_token: Optional[str] = None
    token: Optional[str] = None        # токен MAX-бота
    bot_token: Optional[str] = None    # альтернативное имя токена
    admins: Optional[str] = "0"
    api_f2_url: Optional[str] = ""
    api_url: Optional[str] = ""
    site_url: Optional[str] = ""
    support_number: Optional[str] = ""
    adm_chat: Optional[int] = 0
    redis_host: Optional[str] = "localhost"
    redis_port: Optional[int] = 6379
    debug_http: Optional[bool] = False  # Логировать каждый HTTP-запрос (header+body+response)
    openrouter_api_key: Optional[str] = ""   # ← ДОБАВИТЬ
    openrouter_url: Optional[str] = "https://openrouter.ai/api/v1/chat/completions"  # ← ДОБАВИТЬ
    google_api_key: Optional[str] = ""


settings = Settings()

# Токен бота: пробуем token, потом bot_token
_raw_token = settings.token or settings.bot_token or ""

ads_token = settings.ads_token or ""
f2_token = settings.f2_token or ""
token = _raw_token
admins = settings.admins or "0"
api_f2_url = settings.api_f2_url or ""
api_url = settings.api_url or ""
site_url = settings.site_url or ""
support_number = settings.support_number or ""
adm_chat = settings.adm_chat or 0
redis_host = settings.redis_host or "localhost"
redis_port = settings.redis_port or 6379
debug_http = settings.debug_http or False
openrouter_api_key = settings.openrouter_api_key or ""
openrouter_url: str = settings.openrouter_url or "https://openrouter.ai/api/v1/chat/completions"
google_api_key = settings.google_api_key or ""

# Статусы — константы, не из .env
appeal_statuses = {
    1: "Новое",
    2: "В работе",
    3: "Выполнено",
    4: "Отменено",
}
bot_alert_statuses = {
    "new": "новых",
    "inwork": "в работе",
    "finished": "выполненных",
    "canceled": "отмененных",
}
ads_statuses = {
    "new": 1,
    "inwork": 2,
    "finished": 3,
    "canceled": 4,
}

