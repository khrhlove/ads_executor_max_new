# services/quick_actions_service.py
"""
Сервисный слой для ⚡ Быстрых действий.
Все запросы к ADS API инкапсулированы здесь.
Хэндлеры вызывают только функции этого модуля.

ПРАВИЛА:
- Поиск обращений — ВСЕГДА через org_serial + org_id (изоляция организации).
- Никакого прямого /v2/appeals/{id} в бизнес-логике — только после поиска по org_serial.
- ads_get_appeal_by_id используется ТОЛЬКО внутри этого модуля как вспомогательная.
"""
import logging
from typing import Optional

from conf.connect import get_client

logger = logging.getLogger("quick_actions_service")

ADS_APPEAL_URL = "https://lk.ads365.ru/appeals/{appeal_id}"


# ─── ОБРАЩЕНИЯ ────────────────────────────────────────────────────────────────

async def ads_get_appeal_by_serial(org_id: int, org_serial: int, status: list[int] = None) -> Optional[dict]:
    """
    Найти обращение по его номеру в организации (org_serial).

    ВАЖНО: всегда передаётся org_id — изоляция по организации обязательна.
    Фильтр статуса НЕ применяется по умолчанию — заявка может быть в любом статусе.
    """
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "org_serial": org_serial,
        "expand": "users,house,sector,status,user_execute,user_inwork",
        "per-page": 1,
    }
    if status:
        params["status[]"] = status
    # Без status по умолчанию: ищем в любом статусе
    resp = await client.get("/v2/appeals", params=params)
    data = resp.json().get("data", [])
    return data[0] if data else None


async def ads_get_appeal_by_phone(org_id: int, phone: str, status: list[int] = None) -> list[dict]:
    """Найти обращения по номеру телефона заявителя."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "resident_phone": phone,
        "expand": "users,house,status,user_execute",
        "per-page": 10,
    }
    if status:
        params["status[]"] = status
    resp = await client.get("/v2/appeals", params=params)
    return resp.json().get("data", [])


async def ads_get_appeals_list(org_id: int, status: list[int] = None, per_page: int = 10) -> list[dict]:
    """Получить список обращений организации."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "expand": "house,status,user_execute",
        "per-page": per_page,
        "page": 1,
    }
    if status:
        params["status[]"] = status
    else:
        params["status[]"] = [1, 2, 5]
    resp = await client.get("/v2/appeals", params=params)
    return resp.json().get("data", [])


async def ads_get_appeal_user_list(org_id: int, house_id: int, service_id: int) -> list[dict]:
    """Список пользователей, доступных как исполнители для данного обращения."""
    client = await get_client()
    params = {
        "fields": "id,fullName",
        "for_appeal": 1,
        "org_id[]": org_id,
        "in_house_id": house_id,
        "in_service_id": service_id,
        "per-page": 50,
        "page": 1,
    }
    resp = await client.get("/v2/users", params=params)
    return resp.json().get("data", [])


async def ads_change_appeal(appeal_id: int, changes: dict) -> Optional[dict]:
    """Обновить поля обращения по его техническому id. Возвращает обновлённый объект или None."""
    client = await get_client()
    body = {k: v for k, v in changes.items() if v is not None}
    if not body:
        return None
    resp = await client.put(f"/v2/appeals/{appeal_id}", json=body)
    if resp.status_code == 200:
        return resp.json()
    logger.error("change_appeal %s → %s: %s", appeal_id, resp.status_code, resp.text)
    return None


def build_appeal_link(appeal_id: int) -> str:
    return ADS_APPEAL_URL.format(appeal_id=appeal_id)

async def get_performers(org_id: int, sector_id: int | None = None) -> list[dict]:
    client = await get_client()
    params = {
        "is_performer": 1,
        "status": 10,
        "org_id": org_id,
        "fields": "id,fullName,phone",
        "per-page": 50,
    }
    if sector_id:
        params["sector_id"] = sector_id
    response = await client.get("/v2/users", params=params)
    response.raise_for_status()
    data = response.json()
    return data.get("data", data) if isinstance(data, dict) else data

# ─── АВАРИИ ───────────────────────────────────────────────────────────────────

async def ads_get_emergencies(org_id: int, per_page: int = 15) -> list[dict]:
    """Актуальные аварии (статус 1, 2)."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "emergency": 1,
        "status[]": [1, 2],
        "expand": "house,status,user_execute",
        "per-page": per_page,
    }
    resp = await client.get("/v2/appeals", params=params)
    return resp.json().get("data", [])


async def ads_create_emergency(
    org_id: int,
    house_id: int,
    description: str,
    service_id: Optional[int] = None,
) -> Optional[dict]:
    """Создать аварийное обращение."""
    client = await get_client()
    body = {
        "org_id": org_id,
        "house_id": house_id,
        "description": description,
        "emergency": 1,
        "type": 2,  # Общедомовая
    }
    if service_id:
        body["service_id"] = service_id
    resp = await client.post("/v2/appeals", json=body)
    if resp.status_code in (200, 201):
        return resp.json()
    logger.error("create_emergency → %s: %s", resp.status_code, resp.text)
    return None


# ─── ДОМА ─────────────────────────────────────────────────────────────────────

async def ads_get_houses(org_id: int, per_page: int = 20) -> list[dict]:
    """Список активных домов организации."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "status": 1,
        "fields": "id,address,floorCount,type",
        "per-page": per_page,
    }
    resp = await client.get("/v2/houses", params=params)
    return resp.json().get("data", [])


async def ads_search_house_by_address(org_id: int, address_hint: str) -> list[dict]:
    """Поиск дома по фрагменту адреса."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "status": 1,
        "address": address_hint,
        "fields": "id,address,sector_id",
        "per-page": 10,
    }
    resp = await client.get("/v2/houses", params=params)
    return resp.json().get("data", [])


async def ads_get_house(house_id: int) -> Optional[dict]:
    """Полная информация о доме."""
    client = await get_client()
    resp = await client.get(
        f"/v2/houses/{house_id}",
        params={"expand": "sector,premises,status"},
    )
    if resp.status_code == 200:
        return resp.json()
    return None

async def create_house(org_id: int, address: str) -> dict:
    client = await get_client()
    payload = {"org_id": org_id, "address": address}
    response = await client.post("/v2/houses", json=payload)
    response.raise_for_status()
    return response.json()

async def assign_house_to_sector(house_id: int, sector_id: int) -> dict:
    client = await get_client()
    response = await client.put(f"/v2/houses/{house_id}", json={"sector_id": sector_id})
    response.raise_for_status()
    return response.json()

# ─── УЧАСТКИ ──────────────────────────────────────────────────────────────────

async def ads_get_sectors(org_id: int) -> list[dict]:
    """Список участков организации."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "fields": "id,name,status",
    }
    resp = await client.get("/v2/sectors", params=params)
    return resp.json().get("data", [])


# ─── ПОЛЬЗОВАТЕЛИ ─────────────────────────────────────────────────────────────

async def ads_get_users(
    org_id: int,
    surname: Optional[str] = None,
    role: Optional[str] = None,
    per_page: int = 20,
) -> list[dict]:
    """Список пользователей организации с опциональными фильтрами."""
    client = await get_client()
    params = {
        "org_id[]": org_id,
        "fields": "id,fullName,phone,position_name,role,status",
        "per-page": per_page,
        "status[]": [10],  # только активированные
    }
    if surname:
        params["surname"] = surname
    if role:
        params["role[]"] = role
    resp = await client.get("/v2/users", params=params)
    return resp.json().get("data", [])


async def ads_get_user(user_id: int) -> Optional[dict]:
    """Полная информация о пользователе."""
    client = await get_client()
    resp = await client.get(
        f"/v2/users/{user_id}",
        params={"expand": "position,status,state,sectors,services"},
    )
    if resp.status_code == 200:
        return resp.json()
    return None


async def ads_change_user(user_id: int, changes: dict) -> Optional[dict]:
    """Обновить поля пользователя."""
    client = await get_client()
    body = {k: v for k, v in changes.items() if v is not None}
    if not body:
        return None
    resp = await client.put(f"/v2/users/{user_id}", json=body)
    if resp.status_code == 200:
        return resp.json()
    logger.error("change_user %s → %s: %s", user_id, resp.status_code, resp.text)
    return None


# ─── ВСПОМОГАТЕЛЬНЫЕ ──────────────────────────────────────────────────────────

def find_user_by_surname(users: list[dict], surname: str) -> Optional[dict]:
    """Найти пользователя по фамилии (регистронезависимо)."""
    surname_lower = surname.lower()
    for u in users:
        if surname_lower in u.get("fullName", "").lower():
            return u
    return None


STATUS_NAMES = {1: "Новое", 2: "В работе", 3: "Завершено", 4: "Отменено", 5: "Не назначено"}
PRIORITY_NAMES = {1: "Критический", 2: "Высокий", 3: "Средний", 4: "Низкий"}


def format_appeal_short(appeal: dict) -> str:
    """Краткое текстовое представление обращения."""
    status_id = appeal.get("status")
    if isinstance(status_id, dict):
        status_name = status_id.get("name", "—")
    else:
        status_name = STATUS_NAMES.get(status_id, str(status_id))

    house = appeal.get("house") or {}
    address = house.get("address") or appeal.get("address") or "адрес не указан"
    executor = appeal.get("user_execute") or {}
    exec_name = executor.get("fullName") if isinstance(executor, dict) else str(executor or "—")

    return (
        f"📋 №{appeal.get('org_serial')} | {status_name}\n"
        f"🏠 {address}\n"
        f"👤 Исполнитель: {exec_name or '—'}\n"
        f"📝 {(appeal.get('description') or '')[:80]}"
    )


def format_house_short(house: dict) -> str:
    return f"🏠 {house.get('address', '—')} (id: {house.get('id')})"


def format_user_short(user: dict) -> str:
    role = user.get("role") or {}
    role_name = role.get("name", "—") if isinstance(role, dict) else str(role)
    return f"👤 {user.get('fullName', '—')} | {user.get('position_name') or role_name}"