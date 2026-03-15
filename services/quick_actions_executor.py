# services/quick_actions_executor.py
"""
Исполнитель плана от LLM.
Принимает разобранный JSON-план и выполняет цепочку API-вызовов.
Возвращает текстовый результат для отправки пользователю.

ПРАВИЛА:
- Пользователь оперирует org_serial (номер заявки), не appeal_id (технический id).
- Все поиски обращений идут через ads_get_appeal_by_serial(org_id, org_serial).
- appeal_id получается ТОЛЬКО из результата поиска по org_serial.
- org_id всегда передаётся для изоляции по организации.
"""
import logging
from typing import Callable, Awaitable

from services.quick_actions_service import (
    ads_get_appeal_by_serial,
    ads_get_appeal_by_phone,
    ads_get_appeals_list,
    ads_get_appeal_user_list,
    ads_change_appeal,
    ads_get_emergencies,
    ads_create_emergency,
    ads_get_houses,
    ads_search_house_by_address,
    ads_get_house,
    ads_get_sectors,
    ads_get_users,
    ads_get_user,
    ads_change_user,
    find_user_by_surname,
    build_appeal_link,
    format_appeal_short,
    format_house_short,
    format_user_short,
    STATUS_NAMES,
)

logger = logging.getLogger("quick_actions_executor")

# Тип функции прогресса: async (text: str) -> None
ProgressCallback = Callable[[str], Awaitable[None]]


async def execute_plan(plan: dict, org_id: int, user_role: str, progress: ProgressCallback) -> str:
    """
    Выполняет план действий от LLM.

    :param plan:      JSON-план от parse_user_intent
    :param org_id:    org_id авторизованного пользователя
    :param user_role: роль пользователя для проверки прав
    :param progress:  async callback для отправки промежуточных сообщений
    :return:          финальный текст ответа
    """
    action = plan.get("action", "unknown")
    params = plan.get("params", {}) or {}
    clarification = plan.get("clarification_needed")

    # ── Непонятный запрос ─────────────────────────────────────────────────────
    if action == "unknown":
        return f"🤔 {clarification or 'Не удалось распознать запрос. Уточните, что нужно сделать.'}"

    # ── Действие недоступно через бота ────────────────────────────────────────
    if action == "not_supported":
        address = params.get("address_hint", "")
        hint = f" («{address}»)" if address else ""
        return (
            f"ℹ️ Это действие{hint} недоступно через бота.\n\n"
            f"Воспользуйтесь веб-интерфейсом АДС365 для выполнения этой операции."
        )

    # ── Получить обращение ────────────────────────────────────────────────────
    if action == "get_appeal":
        await progress("🔍 Ищу обращение...")
        org_serial = params.get("org_serial")
        phone = params.get("resident_phone")

        if org_serial:
            appeal = await ads_get_appeal_by_serial(org_id, org_serial)
            if not appeal:
                return f"❌ Обращение №{org_serial} не найдено в вашей организации."
            return (
                format_appeal_short(appeal) + "\n\n"
                f"🔗 {build_appeal_link(appeal['id'])}"
            )
        elif phone:
            appeals = await ads_get_appeal_by_phone(org_id, phone)
            if not appeals:
                return f"❌ Обращений по номеру {phone} не найдено."
            lines = [format_appeal_short(a) for a in appeals[:5]]
            return "📋 Найдены обращения:\n\n" + "\n\n".join(lines)

        return "❓ Укажите номер обращения или телефон заявителя."

    # ── Список доступных исполнителей для обращения ───────────────────────────
    if action == "get_appeal_executors":
        org_serial = params.get("org_serial")
        if not org_serial:
            return "❓ Укажите номер обращения."

        await progress(f"🔍 Ищу обращение №{org_serial}...")
        appeal = await ads_get_appeal_by_serial(org_id, org_serial)
        if not appeal:
            return f"❌ Обращение №{org_serial} не найдено в вашей организации."

        house_id = (appeal.get("house") or {}).get("id") or appeal.get("house_id")
        service_id = appeal.get("service_id")

        if not house_id or not service_id:
            return "❌ Не удалось определить дом или услугу обращения."

        await progress("👥 Загружаю список доступных исполнителей...")
        candidates = await ads_get_appeal_user_list(org_id, house_id, service_id)
        if not candidates:
            return f"📭 Доступных исполнителей для обращения №{org_serial} не найдено."

        lines = [f"  • {u.get('fullName', '—')} (id: {u.get('id')})" for u in candidates]
        return (
            f"👥 Доступные исполнители для обращения №{org_serial} "
            f"({len(candidates)}):\n\n" + "\n".join(lines)
        )

    # ── Список обращений ──────────────────────────────────────────────────────
    if action == "get_appeals_list":
        await progress("📋 Загружаю список обращений...")
        status = params.get("status") or [1, 2, 5]
        appeals = await ads_get_appeals_list(org_id, status=status)
        if not appeals:
            return "📭 Обращений по заданным фильтрам не найдено."
        lines = [format_appeal_short(a) for a in appeals[:10]]
        return f"📋 Последние обращения ({len(appeals)}):\n\n" + "\n\n".join(lines)

    # ── Изменить обращение ────────────────────────────────────────────────────
    if action == "change_appeal":
        if not _can_edit_appeals(user_role):
            return "🚫 У вас нет прав на редактирование обращений."

        org_serial = params.get("org_serial")
        if not org_serial:
            return "❓ Укажите номер обращения."

        changes: dict = params.get("changes") or {}
        # user_surname может быть на верхнем уровне params или в самом плане
        user_surname = params.get("user_surname") or plan.get("user_surname")

        # Всегда ищем по org_serial + org_id — никакого прямого /v2/appeals/{id}
        await progress(f"🔍 Ищу обращение №{org_serial}...")
        appeal = await ads_get_appeal_by_serial(org_id, org_serial)
        if not appeal:
            return f"❌ Обращение №{org_serial} не найдено в вашей организации."

        # Технический id получаем из результата поиска
        appeal_id = appeal["id"]

        # Если нужно найти исполнителя по фамилии
        if user_surname and "user_execute" in changes and changes["user_execute"] is None:
            house_id = (appeal.get("house") or {}).get("id") or appeal.get("house_id")
            service_id = appeal.get("service_id")

            if not house_id or not service_id:
                return "❌ Не удалось определить дом или услугу обращения для поиска исполнителя."

            await progress(f"👥 Ищу исполнителя «{user_surname}»...")
            candidates = await ads_get_appeal_user_list(org_id, house_id, service_id)
            found_user = find_user_by_surname(candidates, user_surname)

            if not found_user:
                names = [u.get("fullName", "") for u in candidates[:10]]
                names_str = "\n".join(f"  • {n}" for n in names) or "список пуст"
                return (
                    f"❌ Пользователь с фамилией «{user_surname}» не найден среди исполнителей.\n\n"
                    f"Доступные исполнители:\n{names_str}"
                )
            changes["user_execute"] = found_user["id"]

        if not changes or all(v is None for v in changes.values()):
            return "❓ Не указаны изменения для обращения."

        await progress("✏️ Применяю изменения...")
        result = await ads_change_appeal(appeal_id, changes)
        if result:
            link = build_appeal_link(appeal_id)
            changed_fields = _describe_changes(changes)
            return (
                f"✅ Обращение №{org_serial} обновлено.\n"
                f"{changed_fields}\n\n"
                f"🔗 {link}"
            )
        return "❌ Не удалось обновить обращение. Проверьте права или попробуйте позже."

    # ── Аварии ────────────────────────────────────────────────────────────────
    if action == "get_emergencies":
        await progress("⚠️ Загружаю аварии...")
        emergencies = await ads_get_emergencies(org_id)
        if not emergencies:
            return "✅ Активных аварий нет."
        lines = [format_appeal_short(e) for e in emergencies[:10]]
        return f"⚠️ Активные аварии ({len(emergencies)}):\n\n" + "\n\n".join(lines)

    if action == "create_emergency":
        if not _can_create_emergency(user_role):
            return "🚫 У вас нет прав на создание аварий."

        house_id = params.get("house_id")
        description = (params.get("changes") or {}).get("description") or params.get("description")
        address_hint = params.get("address_hint")

        if not house_id and address_hint:
            await progress(f"🏠 Ищу дом: {address_hint}...")
            houses = await ads_search_house_by_address(org_id, address_hint)
            if not houses:
                return f"❌ Дом по адресу «{address_hint}» не найден."
            if len(houses) == 1:
                house_id = houses[0]["id"]
            else:
                opts = "\n".join(f"  • {h['address']} (id:{h['id']})" for h in houses[:5])
                return f"🏠 Найдено несколько домов, уточните адрес:\n{opts}"

        if not house_id:
            return "❓ Укажите адрес дома для аварии."
        if not description:
            return "❓ Опишите суть аварии."

        await progress("🚨 Создаю аварийное обращение...")
        result = await ads_create_emergency(org_id, house_id, description)
        if result:
            new_appeal_id = (result.get("data") or result).get("id")
            link = build_appeal_link(new_appeal_id) if new_appeal_id else ""
            return f"✅ Авария создана!\n\n🔗 {link}" if link else "✅ Авария создана!"
        return "❌ Не удалось создать аварию."

    # ── Дома ──────────────────────────────────────────────────────────────────
    if action == "get_houses":
        await progress("🏠 Загружаю список домов...")
        houses = await ads_get_houses(org_id)
        if not houses:
            return "📭 Домов в вашей организации не найдено."
        lines = [format_house_short(h) for h in houses[:20]]
        return f"🏠 Дома организации ({len(houses)}):\n\n" + "\n".join(lines)

    if action == "get_house":
        house_id = params.get("house_id")
        address_hint = params.get("address_hint")

        if not house_id and address_hint:
            await progress(f"🔍 Ищу дом: {address_hint}...")
            houses = await ads_search_house_by_address(org_id, address_hint)
            if not houses:
                return f"❌ Дом «{address_hint}» не найден."
            house_id = houses[0]["id"]

        if not house_id:
            return "❓ Укажите адрес или id дома."

        await progress("🏠 Загружаю информацию о доме...")
        house = await ads_get_house(house_id)
        if not house:
            return f"❌ Дом не найден."
        return _format_house_full(house)

    # ── Участки ───────────────────────────────────────────────────────────────
    if action == "get_sectors":
        await progress("📍 Загружаю участки...")
        sectors = await ads_get_sectors(org_id)
        if not sectors:
            return "📭 Участков не найдено."
        lines = [f"📍 {s.get('name', '—')} (id: {s.get('id')})" for s in sectors]
        return "📍 Участки организации:\n\n" + "\n".join(lines)

    # ── Пользователи ─────────────────────────────────────────────────────────
    if action == "get_users":
        await progress("👥 Загружаю пользователей...")
        surname = params.get("user_surname")
        role = params.get("role")
        users = await ads_get_users(org_id, surname=surname, role=role)
        if not users:
            return "📭 Пользователи не найдены."
        lines = [format_user_short(u) for u in users[:15]]
        return f"👥 Пользователи ({len(users)}):\n\n" + "\n".join(lines)

    if action == "get_user":
        user_id = params.get("user_id")
        surname = params.get("user_surname")

        if not user_id and surname:
            await progress(f"🔍 Ищу пользователя: {surname}...")
            users = await ads_get_users(org_id, surname=surname)
            if not users:
                return f"❌ Пользователь с фамилией «{surname}» не найден."
            user_id = users[0]["id"]

        if not user_id:
            return "❓ Укажите имя или id пользователя."

        await progress("👤 Загружаю информацию о пользователе...")
        user = await ads_get_user(user_id)
        if not user:
            return "❌ Пользователь не найден."
        return _format_user_full(user)

    if action == "change_user":
        if not _can_manage_users(user_role):
            return "🚫 У вас нет прав на изменение пользователей."

        user_id = params.get("user_id")
        surname = params.get("user_surname")
        changes = params.get("changes") or {}

        if not user_id and surname:
            await progress(f"🔍 Ищу пользователя: {surname}...")
            users = await ads_get_users(org_id, surname=surname)
            if not users:
                return f"❌ Пользователь с фамилией «{surname}» не найден."
            user_id = users[0]["id"]

        if not user_id:
            return "❓ Укажите id или фамилию пользователя."

        await progress("✏️ Обновляю пользователя...")
        result = await ads_change_user(user_id, changes)
        if result:
            return f"✅ Пользователь обновлён.\n{_describe_changes(changes)}"
        return "❌ Не удалось обновить пользователя."

    return f"🤔 Не знаю, как выполнить действие «{action}». Попробуйте переформулировать запрос."


# ─── Права ────────────────────────────────────────────────────────────────────

def _can_edit_appeals(role: str) -> bool:
    return role in ("superadmin", "admin", "director", "manager", "supermanager", "performer")


def _can_create_emergency(role: str) -> bool:
    return role in ("superadmin", "admin", "director", "manager", "supermanager")


def _can_manage_users(role: str) -> bool:
    return role in ("superadmin", "admin", "director")


# ─── Форматирование ───────────────────────────────────────────────────────────

def _describe_changes(changes: dict) -> str:
    mapping = {
        "user_execute": "Исполнитель",
        "status": "Статус",
        "master": "Мастер",
        "description": "Описание",
        "priority": "Приоритет",
        "planned_visit_date": "Дата визита",
        "planned_visit_from_time": "Время (с)",
        "planned_visit_to_time": "Время (до)",
    }
    status_names = {1: "Новое", 2: "В работе", 3: "Завершено", 4: "Отменено", 5: "Не назначено"}
    lines = []
    for key, val in changes.items():
        if val is not None:
            label = mapping.get(key, key)
            if key == "status" and isinstance(val, int):
                val = status_names.get(val, str(val))
            lines.append(f"  • {label}: {val}")
    return "\n".join(lines) if lines else ""


def _format_house_full(house: dict) -> str:
    # ADS возвращает дом либо напрямую, либо в {"data": {...}}
    if "data" in house and isinstance(house["data"], dict):
        house = house["data"]
    sector = house.get("sector") or {}
    return (
        f"🏠 {house.get('address', '—')}\n"
        f"  id: {house.get('id')}\n"
        f"  Участок: {sector.get('name', '—')}\n"
        f"  Этажей: {house.get('floorCount', '—')}\n"
        f"  Год постройки: {house.get('usedYear', '—')}\n"
        f"  Общая площадь: {house.get('totalSquare', '—')} м²"
    )


def _format_user_full(user: dict) -> str:
    # ADS возвращает пользователя либо напрямую, либо в {"data": {...}}
    if "data" in user and isinstance(user["data"], dict):
        user = user["data"]
    state_map = {
        0: "—", 1: "на работе", 2: "в отпуске", 3: "в командировке",
        4: "на больничном", 5: "в декрете", 6: "в отгуле", 7: "в прогуле",
    }
    state = state_map.get(user.get("state"), "—")
    return (
        f"👤 {user.get('fullName', '—')}\n"
        f"  Должность: {user.get('position_name') or '—'}\n"
        f"  Телефон: {user.get('phone') or '—'}\n"
        f"  Email: {user.get('email') or '—'}\n"
        f"  Состояние: {state}"
    )