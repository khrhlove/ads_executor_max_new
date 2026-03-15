import re
from create_bot import logger
from conf.connect import get_client
from typing import List, Dict, Tuple

# Роли, по которым считаем пользователя допущенным к работе в боте
_ALLOWED_ROLE_KEYS = {
    "performer",
    "manager",
    "director",
    "admin",
    "superadmin",
}

def _normalize_ads_users(raw: dict) -> List[Dict]:
    """
    Приводит ответ /v2/users к единому виду и отфильтровывает только нужные роли.
    """
    data = raw.get("data") or []
    if isinstance(data, dict):
        data = list(data.values())

    result: List[Dict] = []
    for item in data:
        role: dict = item.get("role") or {}
        # Ищем хотя бы одну подходящую роль
        if not any(key in _ALLOWED_ROLE_KEYS for key in role.keys()):
            continue
        result.append(item)
    return result

async def get_ads_users_by_phone(phone: str) -> List[Dict]:
    """
    Поиск пользователей в АДС по номеру телефона с нужными ролями.
    """
    client = await get_client()
    # Важно: используем тот же формат, что и в рабочих тестах:
    # status[]=10, expand=role,max_chat_id, полный набор fields.
    resp = await client.get(
        f"/v2/users"
        f"?status[]=10"
        f"&expand=role,max_chat_id"
        f"&fields=id,phone,org_id,fullName,name,orgs.id,orgs.ShortName,role,max_chat_id"
        f"&phone={phone}"
    )
    if resp.status_code != 200:
        logger.error(f"ADS phone search failed ({resp.status_code}) for {phone}")
        return []
    data = resp.json()
    users = _normalize_ads_users(data)
    logger.info(f"Found ADS users by phone {phone}: {len(users)}")
    return users

async def get_ads_users_by_max_chat_id(user_id: int) -> List[Dict]:
    """
    Поиск пользователей в АДС по max_chat_id с нужными ролями.
    """
    client = await get_client()
    # Формат запроса аналогичен рабочему из примера:
    # status[]=10, expand=role,max_chat_id, полный набор fields.
    resp = await client.get(
        f"/v2/users"
        f"?status[]=10"
        f"&expand=role,max_chat_id"
        f"&fields=id,phone,org_id,fullName,name,orgs.id,orgs.ShortName,role,max_chat_id"
        f"&max_chat_id={user_id}"
    )
    if resp.status_code != 200:
        logger.error(f"ADS max_chat_id search failed ({resp.status_code}) for {user_id}")
        return []
    data = resp.json()
    users = _normalize_ads_users(data)
    logger.info(f"Found ADS users by max_chat_id {user_id}: {len(users)}")
    return users

async def _bind_max_chat_id(user_max_id: int, users: List[Dict]) -> bool:
    """
    Привязывает max_chat_id ко всем переданным пользователям.
    Перезаписывает, если max_chat_id уже стоит, но не совпадает с текущим.
    
    Возвращает True, если хотя бы один PUT был выполнен успешно.
    """
    client = await get_client()
    any_updated = False
    for u in users:
        try:
            existing = u.get("max_chat_id")
            try:
                existing_int = int(existing) if existing else None
            except (ValueError, TypeError):
                existing_int = None

            if existing_int == user_max_id:
                logger.info(f"ADS user {u.get('id')} already bound to {user_max_id}, skip")
                continue

            uid = u.get("id")
            if not uid:
                continue

            resp = await client.put(
                f"/v2/users/{uid}",
                json={"max_chat_id": str(user_max_id)},
            )
            logger.info(
                f"Bind max_chat_id for ADS user {uid}: "
                f"{existing_int} → {user_max_id} | status {resp.status_code}"
            )
            # ДОБАВЬ ЭТО:
            if resp.status_code not in (200, 201, 204):
                try:
                    logger.error(f"Bind error body for ADS user {uid}: {resp.json()}")
                except Exception:
                    logger.error(f"Bind error raw for ADS user {uid}: {resp.text}")
        except Exception as e:
            logger.error(f"Error bind max_chat_id for ADS user {u.get('id')}: {e}")
    return any_updated

async def registration(event) -> Tuple[int, str, List[Dict]]:
    """
    Совершает регистрацию в АДС365:
      * ищет все записи пользователя по телефону
      * фильтрует по ролям performer/manager/director/admin/superadmin
      * привязывает max_chat_id ко всем найденным записям

    Возвращает кортеж:
      (status, user_name, users)
        status:
          0 — пользователь не найден
          1 — успешно привязан (или перепривязан) max_chat_id
          2 — уже был зарегистрирован (max_chat_id уже стоял на этом user_id)
          3 — ошибка при привязке
    """
    vcf_info = event.message.body.attachments[0].payload.vcf_info
    contact_number_match = re.search(r"\d{6,11}", vcf_info)
    if not contact_number_match:
        logger.error(f"VCF without phone: {vcf_info}")
        return 0, "", []

    contact_number = contact_number_match.group(0)

    try:
        users = await get_ads_users_by_phone(contact_number)
        if not users:
            return 0, "", []

        user_max_id = event.message.sender.user_id
        user_name = users[0].get("fullName", "")

        # Проверяем, все ли записи уже привязаны именно к этому user_id
        already_linked = all(
            str(u.get("max_chat_id")) == str(user_max_id) for u in users
        )

        any_updated = await _bind_max_chat_id(user_max_id, users)

        if already_linked:
            # max_chat_id был корректен у всех записей ещё до вызова
            return 2, user_name, users

        if not any_updated:
            # PUT вызывались, но все завершились с ошибкой
            logger.error(f"All bind attempts failed for {user_max_id}")
            return 3, user_name, users

        return 1, user_name, users

    except Exception as e:
        logger.error(f"Unexpected error for number {contact_number}: {e}")
        return 0, "", []

async def get_permission(user_id) -> bool:
    client = await get_client()
    response = await client.get(
        f"/v2/users?max_chat_id={user_id}&expand=permissions,role"
    )
    if response.status_code != 200:
        return False
    get_user = response.json()
    data = get_user.get("data", [])
    if isinstance(data, dict):
        data = list(data.values())
    if data:
        user = data[0].get("id", None)
        if user:
            return True
    return False

async def get_user_info(user_id) -> dict:
    client = await get_client()
    find_user = (await client.get(f"/v2/users?max_chat_id={user_id}")).json()
    data = find_user.get("data", [])
    if isinstance(data, dict):
        data = list(data.values())
    return data[0] if data else {}

async def get_another_user(user_id) -> dict:
    """Получение данных о пользователе используя id из АДС365."""
    from create_bot import logger

    try:
        client = await get_client()
        find_user = await client.get(f"/v2/users/{user_id}")
        if find_user.status_code == 200:
            find_user = find_user.json()
            return find_user["data"]
        else:
            return {"fullName": "Пользователь не найден"}
    except Exception as e:
        logger.error(f"Error when collecting info about another user {e}")
        return {"fullName": "Пользователь не найден"}
