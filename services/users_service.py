# ==== services/users_service.py ====
from conf.connect import get_client
from logs.log_collector import get_logger

logger = get_logger("users_service")

# Статусы пользователей согласно документации ADS API
USER_STATUSES = {
    0:  "🚫 Заблокирован",
    1:  "⏳ Не активирован",
    10: "✅ Активирован",
    11: "🗑 Удален",
    12: "❓ Не задан",
    13: "🔕 Уволен",
}

# Только «рабочие» статусы, доступные для смены через бот
CHANGEABLE_STATUSES = {
    0:  "🚫 Заблокирован",
    1:  "⏳ Не активирован",
    10: "✅ Активирован",
    13: "🔕 Уволен",
}


async def search_users(query: str, org_id: int | None = None) -> list[dict]:
    """
    Поиск пользователей по ФИО / фамилии / email / телефону.
    Возвращает список объектов user (до 20 шт.).
    """
    client = await get_client()
    params = f"?fullName={query}&expand=role,status&per-page=20"
    if org_id:
        params += f"&org_id[]={org_id}"
    try:
        resp = await client.get(f"/v2/users{params}")
        data = resp.json()
        items = data.get("data", [])
        if isinstance(items, dict):
            items = list(items.values())
        return items
    except Exception as e:
        logger.error(f"search_users error: {e}")
        return []


async def get_user_by_id(user_id: int) -> dict | None:
    """Получить одного пользователя по id."""
    client = await get_client()
    try:
        resp = await client.get(f"/v2/users/{user_id}?expand=role,status,state")
        data = resp.json()
        return data.get("data") or None
    except Exception as e:
        logger.error(f"get_user_by_id({user_id}) error: {e}")
        return None


async def update_user_status(user_id: int, new_status: int) -> bool:
    """
    Обновить статус пользователя.
    Возвращает True при успехе.
    """
    client = await get_client()
    try:
        resp = await client.put(f"/v2/users/{user_id}", json={"status": new_status})
        result = resp.json()
        # ADS обычно возвращает обновлённый объект в data
        return "data" in result or resp.status_code in (200, 201)
    except Exception as e:
        logger.error(f"update_user_status({user_id}, {new_status}) error: {e}")
        return False